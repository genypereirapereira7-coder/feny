from datetime import date
from decimal import Decimal

from django.test import TestCase

from apps.core.choices import PaymentMethod, ProjectType
from apps.customers.models import Customer, CustomerKind
from apps.dashboard import services
from apps.finance.models import RecurringSubscription, SubscriptionStatus, Charge, ChargeStatus, ChargeType
from apps.projects.models import Project, ProjectStatus
from apps.quotations.models import Quotation, QuotationStatus
from apps.users.models import Role, User


class DashboardServicesTestCase(TestCase):
    def setUp(self):
        self.vendedor = User.objects.create_user(username="v1", password="senha-forte-123", role=Role.SALES)
        self.gerente = User.objects.create_user(username="g1", password="senha-forte-123", role=Role.MANAGER)
        self.dev = User.objects.create_user(username="dev1", password="senha-forte-123", role=Role.DEVELOPER)

        self.cliente = Customer.objects.create(
            kind=CustomerKind.INDIVIDUAL, legal_name="Fulano", document="11144477735",
            preferred_payment_method=PaymentMethod.BOLETO, created_by=self.vendedor,
        )


class FinanceSummaryTests(DashboardServicesTestCase):
    def test_a_receber_soma_pending_e_processing(self):
        Charge.objects.create(
            customer=self.cliente, charge_type=ChargeType.SCOPE_CHANGE, amount=Decimal("500.00"),
            due_date=date.today(), payment_method=PaymentMethod.BOLETO, status=ChargeStatus.PENDING,
        )
        Charge.objects.create(
            customer=self.cliente, charge_type=ChargeType.SCOPE_CHANGE, amount=Decimal("300.00"),
            due_date=date.today(), payment_method=PaymentMethod.BOLETO, status=ChargeStatus.PROCESSING,
        )
        Charge.objects.create(
            customer=self.cliente, charge_type=ChargeType.SCOPE_CHANGE, amount=Decimal("999.00"),
            due_date=date.today(), payment_method=PaymentMethod.BOLETO, status=ChargeStatus.CANCELLED,
        )

        resultado = services.finance_summary()
        self.assertEqual(resultado["receivable_pending"], "800.00")

    def test_vencida_e_pending_com_due_date_no_passado(self):
        Charge.objects.create(
            customer=self.cliente, charge_type=ChargeType.SCOPE_CHANGE, amount=Decimal("500.00"),
            due_date=date(2020, 1, 1), payment_method=PaymentMethod.BOLETO, status=ChargeStatus.PENDING,
        )
        # Pendente mas ainda não venceu — não deve contar como vencida.
        Charge.objects.create(
            customer=self.cliente, charge_type=ChargeType.SCOPE_CHANGE, amount=Decimal("100.00"),
            due_date=date(2099, 1, 1), payment_method=PaymentMethod.BOLETO, status=ChargeStatus.PENDING,
        )

        resultado = services.finance_summary()
        self.assertEqual(resultado["overdue_total"], "500.00")
        self.assertEqual(resultado["overdue_count"], 1)

    def test_mensalidade_soma_so_assinaturas_ativas(self):
        """O que sustenta o mês é a soma das recorrências ativas — pausada ou
        cancelada não entra."""
        RecurringSubscription.objects.create(
            customer=self.cliente, service_description="", amount=Decimal("250.00"),
            start_date=date.today(), next_billing_date=date.today(),
        )
        pausada = RecurringSubscription.objects.create(
            customer=self.cliente, service_description="", amount=Decimal("999.00"),
            start_date=date.today(), next_billing_date=date.today(),
        )
        pausada.status = SubscriptionStatus.PAUSED
        pausada.save(update_fields=["status"])

        resultado = services.finance_summary()
        self.assertEqual(Decimal(resultado["monthly_recurring"]), Decimal("250.00"))

    def test_sem_dados_devolve_zero_nao_none(self):
        resultado = services.finance_summary()
        self.assertEqual(resultado["receivable_pending"], "0.00")
        self.assertEqual(resultado["overdue_total"], "0.00")
        self.assertEqual(Decimal(resultado["monthly_recurring"]), Decimal("0"))


class SalesAndDeveloperSummaryTests(DashboardServicesTestCase):
    def test_developer_summary_e_escopado_ao_proprio_responsavel(self):
        outro_dev = User.objects.create_user(username="dev2", password="senha-forte-123", role=Role.DEVELOPER)
        orcamento = Quotation.objects.create(
            customer=self.cliente, sales_rep=self.vendedor, service_type=ProjectType.WEBSITE,
            description="x", amount="1000.00", status=QuotationStatus.APPROVED, decided_by=self.gerente,
        )
        Project.objects.create(
            customer=self.cliente, quotation=orcamento, name="x", project_type=ProjectType.WEBSITE,
            responsible=self.dev, amount="1000.00", status=ProjectStatus.APPROVED,
        )

        resultado_dev = services.developer_summary(self.dev)
        resultado_outro = services.developer_summary(outro_dev)
        self.assertEqual(resultado_dev["projects_by_status"][ProjectStatus.APPROVED], 1)
        self.assertEqual(resultado_outro["projects_by_status"][ProjectStatus.APPROVED], 0)


class BuildSummaryRoleDispatchTests(DashboardServicesTestCase):
    def test_admin_e_gerente_veem_tudo(self):
        resultado = services.build_summary(self.gerente)
        self.assertNotIn("quotations", resultado)
        self.assertIn("projects", resultado)
        self.assertIn("finance", resultado)
        self.assertIn("customers", resultado)

    def test_financeiro_ve_so_finance_e_customers(self):
        financeiro = User.objects.create_user(username="f1", password="senha-forte-123", role=Role.FINANCE)
        resultado = services.build_summary(financeiro)
        self.assertEqual(set(resultado), {"finance", "customers"})

    def test_vendedor_ve_projetos_e_clientes(self):
        resultado = services.build_summary(self.vendedor)
        self.assertEqual(set(resultado), {"projects", "customers"})

    def test_developer_ve_so_projects_by_status(self):
        resultado = services.build_summary(self.dev)
        self.assertEqual(set(resultado), {"projects_by_status"})

    def test_support_ve_so_projects_sem_finance(self):
        suporte = User.objects.create_user(username="s1", password="senha-forte-123", role=Role.SUPPORT)
        resultado = services.build_summary(suporte)
        self.assertEqual(set(resultado), {"projects"})


class SobrouNoMesTests(DashboardServicesTestCase):
    """"Sobrou" é entrou menos saiu no mês. Sem o lado da despesa, o painel
    chamaria faturamento de resultado — e boa parte desse dinheiro já tem
    dono antes de chegar (hospedagem, domínio, taxa do Mercado Pago)."""

    def setUp(self):
        super().setUp()
        from django.utils import timezone

        self.agora = timezone.now()
        # Data LOCAL, não a de UTC. `finance_summary` compara vencimento com
        # `timezone.localdate()`, e entre 21h e meia-noite em São Paulo o UTC
        # já virou o dia — a despesa nascia "amanhã" e sumia do "a pagar".
        # O teste passava o dia inteiro e quebrava só à noite.
        self.hoje = timezone.localdate()

    def _receita(self, valor):
        from apps.finance.models import Payment, Revenue, RevenueSource

        cobranca = Charge.objects.create(
            customer=self.cliente, charge_type=ChargeType.RECURRING, amount=Decimal(valor),
            due_date=self.hoje, payment_method=PaymentMethod.PIX,
            status=ChargeStatus.PAID, paid_at=self.agora,
        )
        pagamento = Payment.objects.create(
            charge=cobranca, amount=Decimal(valor), external_id=f"r-{cobranca.id}",
            method="pix", paid_at=self.agora, raw_payload={},
        )
        Revenue.objects.create(source=RevenueSource.OTHER, payment=pagamento,
                               amount=Decimal(valor), received_at=self.agora)

    def _despesa(self, valor, *, paga=True):
        from apps.finance.models import Expense

        return Expense.objects.create(
            category="Infra", description="Hospedagem", amount=Decimal(valor),
            due_date=self.hoje, created_by=self.gerente,
            status=Expense.Status.PAID if paga else Expense.Status.PENDING,
            paid_at=self.agora if paga else None,
        )

    def test_sobrou_e_o_que_entrou_menos_o_que_saiu(self):
        self._receita("1000.00")
        self._despesa("300.00")

        resumo = services.finance_summary()

        self.assertEqual(Decimal(resumo["month_in"]), Decimal("1000.00"))
        self.assertEqual(Decimal(resumo["month_out"]), Decimal("300.00"))
        self.assertEqual(Decimal(resumo["month_left"]), Decimal("700.00"))

    def test_despesa_ainda_nao_paga_nao_entra_no_saiu(self):
        """Ela é compromisso, não saída — aparece em "a pagar"."""
        self._receita("1000.00")
        self._despesa("300.00", paga=False)

        resumo = services.finance_summary()

        self.assertEqual(Decimal(resumo["month_out"]), Decimal("0.00"))
        self.assertEqual(Decimal(resumo["month_left"]), Decimal("1000.00"))
        self.assertEqual(Decimal(resumo["payable_pending"]), Decimal("300.00"))

    def test_mes_no_vermelho_aparece_negativo(self):
        """Mês em que saiu mais do que entrou precisa mostrar isso, não zero."""
        self._receita("200.00")
        self._despesa("500.00")

        self.assertEqual(Decimal(services.finance_summary()["month_left"]), Decimal("-300.00"))

    def test_mes_sem_movimento_nao_quebra(self):
        resumo = services.finance_summary()

        self.assertEqual(Decimal(resumo["month_in"]), Decimal("0"))
        self.assertEqual(Decimal(resumo["month_left"]), Decimal("0"))
