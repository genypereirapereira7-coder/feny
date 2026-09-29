from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase

from apps.audit.models import AuditLog
from apps.core.choices import PaymentMethod, ProjectType
from apps.core.exceptions import DomainError
from apps.customers.models import Customer, CustomerKind
from apps.finance import services
from apps.finance.models import (
    Charge,
    ChargeStatus,
    ChargeType,
    Commission,
    Expense,
    Payment,
    RecurringSubscription,
    Revenue,
    SubscriptionStatus,
)
from apps.notifications.models import Notification, NotificationChannel, NotificationStatus
from apps.projects.models import Project, ProjectStatus
from apps.quotations.models import Quotation, QuotationStatus
from apps.users.models import Role, User


class FinanceServicesTestCase(TestCase):
    def setUp(self):
        self.vendedor = User.objects.create_user(username="v1", password="senha-forte-123", role=Role.SALES)
        self.gerente = User.objects.create_user(username="g1", password="senha-forte-123", role=Role.MANAGER)
        self.financeiro = User.objects.create_user(username="f1", password="senha-forte-123", role=Role.FINANCE)
        self.dev = User.objects.create_user(username="dev1", password="senha-forte-123", role=Role.DEVELOPER)

        self.cliente = Customer.objects.create(
            kind=CustomerKind.INDIVIDUAL, legal_name="Fulano", document="11144477735",
            preferred_payment_method=PaymentMethod.BOLETO, created_by=self.vendedor,
            phone="11999999999",
        )
        self.orcamento = Quotation.objects.create(
            customer=self.cliente, sales_rep=self.vendedor, service_type=ProjectType.WEBSITE,
            description="Site institucional", amount="10000.00",
            status=QuotationStatus.APPROVED, decided_by=self.gerente,
        )

    def _criar_projeto(self, **overrides) -> Project:
        dados = dict(
            customer=self.cliente, quotation=self.orcamento, name="Site institucional",
            project_type=ProjectType.WEBSITE, responsible=self.dev, amount=Decimal("10000.00"),
            status=ProjectStatus.APPROVED,
        )
        dados.update(overrides)
        return Project.objects.create(**dados)


class CreateInitialChargeTests(FinanceServicesTestCase):
    def test_cria_cobranca_de_30_por_cento_e_avanca_projeto(self):
        projeto = self._criar_projeto()

        cobranca = services.create_initial_charge(projeto, self.financeiro)

        self.assertEqual(cobranca.charge_type, ChargeType.INITIAL)
        self.assertEqual(cobranca.amount, Decimal("3000.00"))
        self.assertEqual(cobranca.percentage, Decimal("30.00"))
        self.assertEqual(cobranca.status, ChargeStatus.PENDING)
        self.assertEqual(cobranca.payment_method, self.cliente.preferred_payment_method)

        projeto.refresh_from_db()
        self.assertEqual(projeto.status, ProjectStatus.AWAITING_INITIAL_PAYMENT)

    def test_nao_cria_cobranca_inicial_duas_vezes(self):
        projeto = self._criar_projeto()
        services.create_initial_charge(projeto, self.financeiro)

        with self.assertRaises(DomainError):
            services.create_initial_charge(projeto, self.financeiro)

    def test_nao_cria_de_projeto_fora_de_ordem(self):
        projeto = self._criar_projeto(status=ProjectStatus.IN_DEVELOPMENT)
        with self.assertRaises(DomainError):
            services.create_initial_charge(projeto, self.financeiro)


class CreateFinalChargeTests(FinanceServicesTestCase):
    def test_cria_cobranca_final_por_subtracao_do_ja_cobrado(self):
        projeto = self._criar_projeto(status=ProjectStatus.ACCEPTED)
        Charge.objects.create(
            project=projeto, customer=self.cliente, charge_type=ChargeType.INITIAL,
            percentage=Decimal("30.00"), amount=Decimal("3000.00"), due_date="2026-01-01",
            payment_method=PaymentMethod.BOLETO, status=ChargeStatus.PAID,
        )

        cobranca = services.create_final_charge(projeto, self.financeiro)

        self.assertEqual(cobranca.charge_type, ChargeType.FINAL)
        self.assertEqual(cobranca.amount, Decimal("7000.00"))

        projeto.refresh_from_db()
        self.assertEqual(projeto.status, ProjectStatus.AWAITING_FINAL_PAYMENT)

    def test_ignora_cobranca_cancelada_no_calculo(self):
        """Uma `Charge` cancelada não conta como "já cobrado" — senão o saldo
        final ficaria errado pra menos."""
        projeto = self._criar_projeto(status=ProjectStatus.ACCEPTED)
        Charge.objects.create(
            project=projeto, customer=self.cliente, charge_type=ChargeType.INITIAL,
            percentage=Decimal("30.00"), amount=Decimal("3000.00"), due_date="2026-01-01",
            payment_method=PaymentMethod.BOLETO, status=ChargeStatus.CANCELLED,
        )

        cobranca = services.create_final_charge(projeto, self.financeiro)
        self.assertEqual(cobranca.amount, Decimal("10000.00"))

    def test_nao_cria_de_projeto_fora_de_ordem(self):
        projeto = self._criar_projeto(status=ProjectStatus.IN_DEVELOPMENT)
        with self.assertRaises(DomainError):
            services.create_final_charge(projeto, self.financeiro)


class SendProjectChargeTests(FinanceServicesTestCase):
    """O botão da tela do projeto — cria (se preciso) e envia a cobrança."""

    def test_cria_e_envia_cobranca_do_sinal(self):
        projeto = self._criar_projeto()

        with patch("apps.finance.services.send_charge_whatsapp") as mock_enviar:
            charge, erro = services.send_project_charge(projeto, self.financeiro, charge_type=ChargeType.INITIAL)

        self.assertIsNone(erro)
        self.assertEqual(charge.charge_type, ChargeType.INITIAL)
        self.assertEqual(charge.amount, Decimal("3000.00"))
        mock_enviar.assert_called_once_with(charge)

        projeto.refresh_from_db()
        self.assertEqual(projeto.status, ProjectStatus.AWAITING_INITIAL_PAYMENT)

    def test_reenvia_cobranca_existente_sem_duplicar(self):
        projeto = self._criar_projeto()
        services.create_initial_charge(projeto, self.financeiro)

        with patch("apps.finance.services.send_charge_whatsapp") as mock_enviar:
            charge, erro = services.send_project_charge(projeto, self.financeiro, charge_type=ChargeType.INITIAL)

        self.assertIsNone(erro)
        self.assertEqual(Charge.objects.filter(project=projeto, charge_type=ChargeType.INITIAL).count(), 1)
        mock_enviar.assert_called_once_with(charge)

    def test_cria_e_envia_cobranca_do_saldo(self):
        projeto = self._criar_projeto(status=ProjectStatus.ACCEPTED)
        Charge.objects.create(
            project=projeto, customer=self.cliente, charge_type=ChargeType.INITIAL,
            percentage=Decimal("30.00"), amount=Decimal("3000.00"), due_date="2026-01-01",
            payment_method=PaymentMethod.BOLETO, status=ChargeStatus.PENDING,
        )

        with patch("apps.finance.services.send_charge_whatsapp") as mock_enviar:
            charge, erro = services.send_project_charge(projeto, self.financeiro, charge_type=ChargeType.FINAL)

        self.assertIsNone(erro)
        self.assertEqual(charge.charge_type, ChargeType.FINAL)
        self.assertEqual(charge.amount, Decimal("7000.00"))
        mock_enviar.assert_called_once_with(charge)


class ConfirmPaymentTests(FinanceServicesTestCase):
    def _cobranca_inicial_pendente(self) -> Charge:
        projeto = self._criar_projeto()
        return services.create_initial_charge(projeto, self.financeiro)

    def test_confirma_pagamento_gera_payment_revenue_e_comissao(self):
        cobranca = self._cobranca_inicial_pendente()

        services.confirm_payment(
            cobranca, self.financeiro, external_id="mp-123", amount=Decimal("3000.00"),
            method="PIX",
        )

        cobranca.refresh_from_db()
        self.assertEqual(cobranca.status, ChargeStatus.PAID)
        self.assertIsNotNone(cobranca.paid_at)

        pagamento = Payment.objects.get(external_id="mp-123")
        self.assertEqual(pagamento.amount, Decimal("3000.00"))

        receita = Revenue.objects.get(payment=pagamento)
        self.assertEqual(receita.amount, Decimal("3000.00"))

        comissao = Commission.objects.get(payment=pagamento)
        self.assertEqual(comissao.sales_rep, self.vendedor)
        self.assertEqual(comissao.percentage, Decimal("10.00"))
        self.assertEqual(comissao.amount, Decimal("300.00"))
        self.assertEqual(comissao.status, Commission.Status.PENDING)

        cobranca.project.refresh_from_db()
        self.assertEqual(cobranca.project.status, ProjectStatus.INITIAL_PAYMENT_CONFIRMED)

    def test_segunda_notificacao_do_mesmo_external_id_e_ignorada(self):
        """Idempotência (§8.3): reprocessar o mesmo `external_id` não gera um
        segundo `Payment` nem uma segunda `Commission`."""
        cobranca = self._cobranca_inicial_pendente()
        services.confirm_payment(cobranca, self.financeiro, external_id="mp-123", amount=Decimal("3000.00"), method="PIX")

        services.confirm_payment(cobranca, self.financeiro, external_id="mp-123", amount=Decimal("3000.00"), method="PIX")

        self.assertEqual(Payment.objects.filter(external_id="mp-123").count(), 1)
        self.assertEqual(Commission.objects.count(), 1)

    def test_nao_confirma_cobranca_ja_paga(self):
        cobranca = self._cobranca_inicial_pendente()
        cobranca.status = ChargeStatus.CANCELLED
        cobranca.save(update_fields=["status"])

        with self.assertRaises(DomainError):
            services.confirm_payment(cobranca, self.financeiro, external_id="mp-999", amount=Decimal("3000.00"), method="PIX")

    def test_confirmacao_grava_auditoria(self):
        cobranca = self._cobranca_inicial_pendente()
        services.confirm_payment(cobranca, self.financeiro, external_id="mp-123", amount=Decimal("3000.00"), method="PIX")

        self.assertTrue(AuditLog.objects.filter(action="payment.confirmed").exists())
        self.assertTrue(AuditLog.objects.filter(action="commission.generated").exists())

    def test_confirmacao_cria_notification_whatsapp_pendente(self):
        cobranca = self._cobranca_inicial_pendente()
        services.confirm_payment(cobranca, self.financeiro, external_id="mp-123", amount=Decimal("3000.00"), method="PIX")

        notification = Notification.objects.get(template="payment.received")
        self.assertEqual(notification.channel, NotificationChannel.WHATSAPP)
        self.assertEqual(notification.recipient, self.cliente.phone)
        self.assertEqual(notification.status, NotificationStatus.PENDING)
        # Formato brasileiro, que é como o cliente lê no WhatsApp.
        self.assertEqual(notification.context["payment_amount"], "R$ 3.000,00")
        self.assertIn("/comprovante/", notification.context["receipt_url"])

    @patch("apps.whatsapp.service.send")
    def test_confirmacao_envia_comprovante_imediatamente(self, mock_send):
        """O comprovante sai na hora da confirmação, não na próxima rodada do cron."""
        cobranca = self._cobranca_inicial_pendente()

        with self.captureOnCommitCallbacks(execute=True):
            services.confirm_payment(
                cobranca, self.financeiro, external_id="mp-123",
                amount=Decimal("3000.00"), method="PIX",
            )

        notification = Notification.objects.get(template="payment.received")
        self.assertEqual(notification.status, NotificationStatus.SENT)
        mock_send.assert_called_once_with(notification)

    def test_sem_telefone_cadastrado_nao_cria_notification(self):
        self.cliente.phone = ""
        self.cliente.save(update_fields=["phone"])
        cobranca = self._cobranca_inicial_pendente()

        services.confirm_payment(cobranca, self.financeiro, external_id="mp-123", amount=Decimal("3000.00"), method="PIX")

        self.assertFalse(Notification.objects.exists())


class IssueChargeTests(FinanceServicesTestCase):
    @patch("apps.finance.services.mercadopago_adapter.create_charge_preference")
    def test_emite_cobranca_grava_external_id_e_link(self, mock_create_preference):
        mock_create_preference.return_value = {"external_id": "pref-1", "payment_link": "https://pay/1"}
        projeto = self._criar_projeto()
        cobranca = services.create_initial_charge(projeto, self.financeiro)

        emitida = services.issue_charge(cobranca, self.financeiro)

        self.assertEqual(emitida.external_id, "pref-1")
        self.assertEqual(emitida.payment_link, "https://pay/1")
        mock_create_preference.assert_called_once_with(cobranca)

        notification = Notification.objects.get(template="cobranca.detalhada")
        self.assertEqual(notification.recipient, self.cliente.phone)
        # O contexto agora leva a mensagem pronta (a mesma do botão "Enviar
        # cobrança"), e não campos soltos — então o que importa é o link
        # estar DENTRO do texto que o cliente recebe.
        self.assertIn("https://pay/1", notification.context["texto"])

    @patch("apps.finance.services.mercadopago_adapter.create_charge_preference")
    def test_nao_emite_duas_vezes(self, mock_create_preference):
        mock_create_preference.return_value = {"external_id": "pref-1", "payment_link": "https://pay/1"}
        projeto = self._criar_projeto()
        cobranca = services.create_initial_charge(projeto, self.financeiro)
        services.issue_charge(cobranca, self.financeiro)

        with self.assertRaises(DomainError):
            services.issue_charge(cobranca, self.financeiro)

    def test_erro_do_mercado_pago_vira_domainerror(self):
        """Sem `MERCADOPAGO_ACCESS_TOKEN` configurado (like num ambiente de
        dev sem credencial real), o erro chega como `DomainError` — 400
        arrumado, não uma 500 vazando de dentro de `client.py`."""
        projeto = self._criar_projeto()
        cobranca = services.create_initial_charge(projeto, self.financeiro)

        with self.assertRaises(DomainError):
            services.issue_charge(cobranca, self.financeiro)


class CancelChargeTests(FinanceServicesTestCase):
    def test_cancela_cobranca_pendente(self):
        projeto = self._criar_projeto()
        cobranca = services.create_initial_charge(projeto, self.financeiro)

        services.cancel_charge(cobranca, self.financeiro)
        cobranca.refresh_from_db()
        self.assertEqual(cobranca.status, ChargeStatus.CANCELLED)

    def test_nao_cancela_cobranca_paga(self):
        projeto = self._criar_projeto()
        cobranca = services.create_initial_charge(projeto, self.financeiro)
        services.confirm_payment(cobranca, self.financeiro, external_id="mp-1", amount=Decimal("3000.00"), method="PIX")

        with self.assertRaises(DomainError):
            services.cancel_charge(cobranca, self.financeiro)


class ExpenseAndCommissionServiceTests(FinanceServicesTestCase):
    def test_paga_despesa_pendente(self):
        despesa = Expense.objects.create(
            category="infra", description="Servidor", amount=Decimal("150.00"),
            due_date="2026-09-10", created_by=self.financeiro,
        )
        services.pay_expense(despesa, self.financeiro)
        despesa.refresh_from_db()
        self.assertEqual(despesa.status, Expense.Status.PAID)
        self.assertIsNotNone(despesa.paid_at)

    def test_nao_paga_despesa_ja_cancelada(self):
        despesa = Expense.objects.create(
            category="infra", description="Servidor", amount=Decimal("150.00"),
            due_date="2026-09-10", created_by=self.financeiro, status=Expense.Status.CANCELLED,
        )
        with self.assertRaises(DomainError):
            services.pay_expense(despesa, self.financeiro)

    def test_paga_comissao_pendente(self):
        projeto = self._criar_projeto()
        cobranca = services.create_initial_charge(projeto, self.financeiro)
        services.confirm_payment(cobranca, self.financeiro, external_id="mp-1", amount=Decimal("3000.00"), method="PIX")
        comissao = Commission.objects.get(project=projeto)

        services.pay_commission(comissao, self.financeiro)
        comissao.refresh_from_db()
        self.assertEqual(comissao.status, Commission.Status.PAID)
        self.assertIsNotNone(comissao.paid_at)


class SomarUmMesTests(TestCase):
    def test_meio_do_mes(self):
        self.assertEqual(services._somar_um_mes(date(2026, 3, 15)), date(2026, 4, 15))

    def test_vira_o_ano(self):
        self.assertEqual(services._somar_um_mes(date(2026, 12, 10)), date(2027, 1, 10))

    def test_dia_31_em_mes_mais_curto_nao_estoura(self):
        self.assertEqual(services._somar_um_mes(date(2026, 1, 31)), date(2026, 2, 28))


class CreateSubscriptionTests(FinanceServicesTestCase):
    def test_cria_assinatura_com_next_billing_igual_ao_start(self):
        subscription = services.create_subscription(
            self.cliente, self.financeiro, service_description="Hospedagem mensal",
            amount=Decimal("150.00"), start_date=date(2026, 9, 10),
        )
        self.assertEqual(subscription.status, SubscriptionStatus.ACTIVE)
        self.assertEqual(subscription.next_billing_date, date(2026, 9, 10))

    def test_criacao_grava_auditoria(self):
        services.create_subscription(
            self.cliente, self.financeiro, service_description="Hospedagem mensal",
            amount=Decimal("150.00"), start_date=date(2026, 9, 10),
        )
        self.assertTrue(AuditLog.objects.filter(action="subscription.created").exists())


class SubscriptionTransitionTests(FinanceServicesTestCase):
    def _criar(self, **overrides) -> RecurringSubscription:
        dados = dict(
            customer=self.cliente, service_description="Hospedagem mensal",
            amount=Decimal("150.00"), start_date=date(2026, 9, 10), next_billing_date=date(2026, 9, 10),
        )
        dados.update(overrides)
        return RecurringSubscription.objects.create(**dados)

    def test_pausa_assinatura_ativa(self):
        subscription = self._criar()
        services.pause_subscription(subscription, self.financeiro)
        subscription.refresh_from_db()
        self.assertEqual(subscription.status, SubscriptionStatus.PAUSED)

    def test_nao_pausa_assinatura_ja_pausada(self):
        subscription = self._criar(status=SubscriptionStatus.PAUSED)
        with self.assertRaises(DomainError):
            services.pause_subscription(subscription, self.financeiro)

    def test_retoma_assinatura_pausada(self):
        subscription = self._criar(status=SubscriptionStatus.PAUSED)
        services.resume_subscription(subscription, self.financeiro)
        subscription.refresh_from_db()
        self.assertEqual(subscription.status, SubscriptionStatus.ACTIVE)

    def test_nao_retoma_assinatura_ativa(self):
        subscription = self._criar()
        with self.assertRaises(DomainError):
            services.resume_subscription(subscription, self.financeiro)

    def test_cancela_assinatura(self):
        subscription = self._criar()
        services.cancel_subscription(subscription, self.financeiro)
        subscription.refresh_from_db()
        self.assertEqual(subscription.status, SubscriptionStatus.CANCELLED)

    def test_nao_cancela_assinatura_ja_cancelada(self):
        subscription = self._criar(status=SubscriptionStatus.CANCELLED)
        with self.assertRaises(DomainError):
            services.cancel_subscription(subscription, self.financeiro)


class GenerateRecurringChargesTests(FinanceServicesTestCase):
    def _criar(self, **overrides) -> RecurringSubscription:
        dados = dict(
            customer=self.cliente, service_description="Hospedagem mensal",
            amount=Decimal("150.00"), start_date=date(2026, 9, 1), next_billing_date=date(2026, 9, 1),
        )
        dados.update(overrides)
        return RecurringSubscription.objects.create(**dados)

    def test_gera_cobranca_para_assinatura_vencida_e_avanca_ciclo(self):
        subscription = self._criar()

        resultado = services.generate_recurring_charges(reference_date=date(2026, 9, 1))

        self.assertEqual(resultado["geradas"], 1)
        cobranca = Charge.objects.get(recurring_subscription=subscription)
        self.assertEqual(cobranca.charge_type, ChargeType.RECURRING)
        self.assertEqual(cobranca.amount, Decimal("150.00"))
        self.assertEqual(cobranca.customer, self.cliente)

        subscription.refresh_from_db()
        self.assertEqual(subscription.next_billing_date, date(2026, 10, 1))

    def test_nao_gera_para_assinatura_ainda_nao_vencida(self):
        self._criar(next_billing_date=date(2026, 10, 1))
        resultado = services.generate_recurring_charges(reference_date=date(2026, 9, 1))
        self.assertEqual(resultado["geradas"], 0)

    def test_nao_gera_para_assinatura_pausada(self):
        self._criar(status=SubscriptionStatus.PAUSED)
        resultado = services.generate_recurring_charges(reference_date=date(2026, 9, 1))
        self.assertEqual(resultado["geradas"], 0)

    def test_falha_de_emissao_nao_impede_geracao_da_cobranca(self):
        """Sem `MERCADOPAGO_ACCESS_TOKEN` configurado no ambiente de teste,
        `issue_charge` recusa — mas a cobrança em si já existe e é válida."""
        self._criar()
        resultado = services.generate_recurring_charges(reference_date=date(2026, 9, 1))
        self.assertEqual(resultado["geradas"], 1)
        self.assertEqual(resultado["falhas_emissao"], 1)
        self.assertTrue(Charge.objects.filter(charge_type=ChargeType.RECURRING).exists())

    def test_gera_uma_cobranca_por_assinatura_vencida(self):
        self._criar(service_description="Hospedagem")
        self._criar(service_description="Manutenção", next_billing_date=date(2026, 8, 15))

        resultado = services.generate_recurring_charges(reference_date=date(2026, 9, 1))
        self.assertEqual(resultado["geradas"], 2)


class ReconciliarPagamentosTests(FinanceServicesTestCase):
    """A rede de segurança do webhook. Se estes testes quebrarem, volta a
    existir a possibilidade de cobrar de novo um cliente que já pagou."""

    def _cobranca_pendente(self) -> Charge:
        projeto = self._criar_projeto()
        return services.create_initial_charge(projeto, self.financeiro)

    def _pagamento_mp(self, cobranca, **overrides) -> dict:
        dados = {
            "id": 179446336237,
            "status": "approved",
            "transaction_amount": float(cobranca.amount),
            "payment_method_id": "pix",
            "date_approved": "2026-09-23T10:00:00.000-04:00",
            "external_reference": str(cobranca.id),
        }
        dados.update(overrides)
        return dados

    @patch("apps.mercadopago.client.search_payments")
    def test_confirma_cobranca_paga_que_o_webhook_nao_avisou(self, buscar):
        cobranca = self._cobranca_pendente()
        buscar.return_value = [self._pagamento_mp(cobranca)]

        resultado = services.reconciliar_pagamentos()

        cobranca.refresh_from_db()
        self.assertEqual(cobranca.status, ChargeStatus.PAID)
        self.assertEqual(resultado["confirmadas"], 1)
        self.assertTrue(Payment.objects.filter(charge=cobranca, external_id="179446336237").exists())

    @patch("apps.mercadopago.client.search_payments")
    def test_nao_confirma_pagamento_que_nao_foi_aprovado(self, buscar):
        cobranca = self._cobranca_pendente()
        buscar.return_value = [self._pagamento_mp(cobranca, status="pending")]

        resultado = services.reconciliar_pagamentos()

        cobranca.refresh_from_db()
        self.assertEqual(cobranca.status, ChargeStatus.PENDING)
        self.assertEqual(resultado["confirmadas"], 0)

    @patch("apps.mercadopago.client.search_payments")
    def test_cobranca_sem_pagamento_nenhum_continua_pendente(self, buscar):
        cobranca = self._cobranca_pendente()
        buscar.return_value = []

        services.reconciliar_pagamentos()

        cobranca.refresh_from_db()
        self.assertEqual(cobranca.status, ChargeStatus.PENDING)

    @patch("apps.mercadopago.client.search_payments")
    def test_rodar_duas_vezes_nao_duplica_pagamento(self, buscar):
        cobranca = self._cobranca_pendente()
        buscar.return_value = [self._pagamento_mp(cobranca)]

        services.reconciliar_pagamentos()
        services.reconciliar_pagamentos()

        self.assertEqual(Payment.objects.filter(charge=cobranca).count(), 1)

    @patch("apps.mercadopago.client.search_payments")
    def test_mercado_pago_fora_do_ar_nao_derruba_a_conferencia(self, buscar):
        from apps.mercadopago.exceptions import MercadoPagoError

        cobranca = self._cobranca_pendente()
        buscar.side_effect = MercadoPagoError("timeout")

        resultado = services.reconciliar_pagamentos()

        cobranca.refresh_from_db()
        self.assertEqual(cobranca.status, ChargeStatus.PENDING)
        self.assertEqual(resultado["confirmadas"], 0)


class DespesasFixasTests(FinanceServicesTestCase):
    """A despesa fixa é lançada por robô, todo dia, sem ninguém olhando.
    Errar aqui não dá erro na tela — dá lucro errado no fim do ano."""

    def _fixa(self, **ajustes):
        from apps.finance.models import RecurringExpense

        dados = dict(
            category="Infraestrutura", description="Hospedagem Railway",
            amount=Decimal("120.00"), due_day=10, created_by=self.financeiro,
        )
        dados.update(ajustes)
        return RecurringExpense.objects.create(**dados)

    def test_lanca_a_despesa_quando_o_dia_chega(self):
        self._fixa(due_day=10)

        resultado = services.generate_recurring_expenses(hoje=date(2026, 9, 10))

        self.assertEqual(resultado["geradas"], 1)
        despesa = Expense.objects.get()
        self.assertEqual(despesa.amount, Decimal("120.00"))
        self.assertEqual(despesa.due_date, date(2026, 9, 10))
        self.assertEqual(despesa.status, Expense.Status.PENDING)

    def test_nao_lanca_antes_do_dia(self):
        self._fixa(due_day=20)

        services.generate_recurring_expenses(hoje=date(2026, 9, 10))

        self.assertEqual(Expense.objects.count(), 0)

    def test_rodar_duas_vezes_no_mesmo_dia_nao_duplica(self):
        """O cron pode rodar duas vezes — redeploy, nova tentativa. O segundo
        lançamento estragaria o lucro do mês sem ninguém perceber."""
        self._fixa(due_day=10)

        services.generate_recurring_expenses(hoje=date(2026, 9, 10))
        services.generate_recurring_expenses(hoje=date(2026, 9, 15))

        self.assertEqual(Expense.objects.count(), 1)

    def test_lanca_de_novo_no_mes_seguinte(self):
        self._fixa(due_day=10)

        services.generate_recurring_expenses(hoje=date(2026, 9, 10))
        services.generate_recurring_expenses(hoje=date(2026, 10, 10))

        self.assertEqual(Expense.objects.count(), 2)

    def test_despesa_pausada_nao_lanca(self):
        from apps.finance.models import RecurringExpense

        self._fixa(due_day=1, status=RecurringExpense.Status.PAUSED)

        services.generate_recurring_expenses(hoje=date(2026, 9, 10))

        self.assertEqual(Expense.objects.count(), 0)

    def test_despesa_que_ja_acabou_nao_lanca(self):
        self._fixa(due_day=1, ends_on=date(2026, 8, 31))

        services.generate_recurring_expenses(hoje=date(2026, 9, 10))

        self.assertEqual(Expense.objects.count(), 0)

    def test_mudar_o_valor_nao_reescreve_o_que_ja_foi_lancado(self):
        """É por isso que o molde é separado do lançamento: a hospedagem
        aumentar em outubro não pode mudar o que foi pago em setembro."""
        fixa = self._fixa(due_day=10)
        services.generate_recurring_expenses(hoje=date(2026, 9, 10))

        fixa.amount = Decimal("150.00")
        fixa.save(update_fields=["amount"])
        services.generate_recurring_expenses(hoje=date(2026, 10, 10))

        valores = sorted(str(e.amount) for e in Expense.objects.all())
        self.assertEqual(valores, ["120.00", "150.00"])

    def test_apagar_o_molde_nao_apaga_o_historico(self):
        """O histórico é o que vale pro imposto de renda."""
        fixa = self._fixa(due_day=10)
        services.generate_recurring_expenses(hoje=date(2026, 9, 10))

        fixa.delete()

        self.assertEqual(Expense.objects.count(), 1)
        self.assertIsNone(Expense.objects.get().recurring)


class ComprovanteTests(FinanceServicesTestCase):
    """O comprovante é o que o cliente guarda. Errar o número ou repetir o link
    entre clientes é o tipo de erro que só aparece quando alguém reclama."""

    def _pagar(self, valor="1000.00"):
        projeto = self._criar_projeto()
        cobranca = services.create_initial_charge(projeto, self.financeiro)
        services.confirm_payment(
            cobranca, self.financeiro, external_id=f"mp-{valor}-{cobranca.id}",
            amount=Decimal(valor), method="pix",
        )
        return Payment.objects.get(charge=cobranca)

    def test_pagamento_nasce_com_numero_e_link(self):
        pagamento = self._pagar()

        self.assertTrue(pagamento.receipt_number)
        self.assertTrue(pagamento.receipt_token)
        self.assertIn("-", pagamento.receipt_number)

    def _pagar_avulsa(self, valor, ref):
        """Cobrança ligada só ao cliente — é como o fluxo 30/70 funciona."""
        cobranca = Charge.objects.create(
            customer=self.cliente, charge_type=ChargeType.RECURRING, amount=Decimal(valor),
            due_date=date.today(), payment_method=PaymentMethod.PIX,
        )
        services.confirm_payment(
            cobranca, self.financeiro, external_id=ref, amount=Decimal(valor), method="pix",
        )
        return Payment.objects.get(charge=cobranca)

    def test_numero_e_sequencial_por_ano(self):
        primeiro = self._pagar_avulsa("100.00", "mp-a")
        segundo = self._pagar_avulsa("200.00", "mp-b")

        n1 = int(primeiro.receipt_number.split("-")[1])
        n2 = int(segundo.receipt_number.split("-")[1])
        self.assertEqual(n2, n1 + 1)

    def test_cada_pagamento_tem_link_proprio(self):
        """Dois comprovantes não podem cair no mesmo link."""
        primeiro = self._pagar_avulsa("100.00", "mp-c")
        segundo = self._pagar_avulsa("200.00", "mp-d")

        self.assertNotEqual(primeiro.receipt_token, segundo.receipt_token)
        self.assertGreaterEqual(len(primeiro.receipt_token), 40)

    def test_aviso_de_pagamento_leva_o_comprovante(self):
        from apps.notifications.models import Notification

        pagamento = self._pagar()

        aviso = Notification.objects.filter(template="payment.received").latest("created_at")
        self.assertEqual(aviso.context["receipt_number"], pagamento.receipt_number)
        self.assertIn(pagamento.receipt_token, aviso.context["receipt_url"])

    def test_valor_no_aviso_sai_no_formato_brasileiro(self):
        from apps.notifications.models import Notification

        self._pagar(valor="1234.50")

        aviso = Notification.objects.filter(template="payment.received").latest("created_at")
        self.assertEqual(aviso.context["payment_amount"], "R$ 1.234,50")

    def test_reenviar_sem_telefone_e_erro_de_dominio_nao_500(self):
        pagamento = self._pagar()
        self.cliente.phone = ""
        self.cliente.save(update_fields=["phone"])

        with self.assertRaises(DomainError):
            services.reenviar_comprovante(pagamento)


class PaginaDoComprovanteTests(FinanceServicesTestCase):
    def _pagamento(self):
        projeto = self._criar_projeto()
        cobranca = services.create_initial_charge(projeto, self.financeiro)
        services.confirm_payment(
            cobranca, self.financeiro, external_id="mp-pagina", amount=Decimal("3000.00"), method="pix",
        )
        return Payment.objects.get(charge=cobranca)

    def test_link_certo_abre_o_comprovante(self):
        pagamento = self._pagamento()

        resposta = self.client.get(f"/comprovante/{pagamento.receipt_token}/")

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, pagamento.receipt_number)
        self.assertContains(resposta, "R$ 3.000,00")
        self.assertContains(resposta, "Fulano")

    def test_link_errado_da_404(self):
        self.assertEqual(self.client.get("/comprovante/nao-existe/").status_code, 404)

    def test_comprovante_nao_pode_ser_indexado_por_busca(self):
        pagamento = self._pagamento()
        self.assertContains(self.client.get(f"/comprovante/{pagamento.receipt_token}/"), "noindex")

    def test_mostra_quem_emitiu(self):
        """Enquanto a Feny for pessoa física, é o CPF que consta."""
        pagamento = self._pagamento()

        resposta = self.client.get(f"/comprovante/{pagamento.receipt_token}/")

        self.assertContains(resposta, "Feny")
        self.assertContains(resposta, "059.548.972-98")


class LembretesTests(FinanceServicesTestCase):
    """A régua de cobrança é a única parte do sistema que fala com o cliente
    sem ninguém olhando. Cada teste aqui é uma mensagem que não pode sair."""

    def setUp(self):
        super().setUp()
        self.cliente.phone = "69992264398"
        self.cliente.save(update_fields=["phone"])
        self.assinatura = services.create_subscription(
            self.cliente, self.financeiro, service_description="Manutenção",
            amount=Decimal("250.00"), start_date=date(2026, 9, 10),
        )

    def _mensalidade(self, vencimento, **ajustes):
        dados = dict(
            customer=self.cliente, recurring_subscription=self.assinatura,
            charge_type=ChargeType.RECURRING, amount=Decimal("250.00"),
            due_date=vencimento, payment_method=PaymentMethod.PIX,
            status=ChargeStatus.PENDING, payment_link="https://mp.com/x",
        )
        dados.update(ajustes)
        return Charge.objects.create(**dados)

    def _avisos(self):
        from apps.notifications.models import Notification

        # Ordem explícita: o modelo lista da mais nova pra mais velha, e o
        # que importa aqui é a sequência em que o cliente recebeu.
        return list(
            Notification.objects.filter(template__startswith="lembrete.")
            .order_by("created_at")
            .values_list("template", flat=True)
        )

    # --- a régua ---

    def test_manda_tres_dias_antes(self):
        self._mensalidade(date(2026, 9, 20))

        services.enviar_lembretes(hoje=date(2026, 9, 17))

        self.assertEqual(self._avisos(), ["lembrete.antes"])

    def test_manda_no_dia_do_vencimento(self):
        self._mensalidade(date(2026, 9, 20))

        services.enviar_lembretes(hoje=date(2026, 9, 20))

        self.assertEqual(self._avisos(), ["lembrete.no_dia"])

    def test_manda_nos_tres_marcos_de_atraso(self):
        cobranca = self._mensalidade(date(2026, 9, 1))

        for dia in (4, 8, 16):
            services.enviar_lembretes(hoje=date(2026, 9, dia))

        self.assertEqual(self._avisos(), ["lembrete.atraso_3", "lembrete.atraso_7", "lembrete.atraso_15"])
        self.assertEqual(cobranca.reminders.count(), 3)

    def test_para_depois_de_quinze_dias(self):
        """Robô cobrando pra sempre estraga relação. Daqui em diante é caso
        pra pessoa, não pra sistema."""
        self._mensalidade(date(2026, 9, 1))

        for dia in range(17, 31):
            services.enviar_lembretes(hoje=date(2026, 9, dia))

        self.assertEqual(self._avisos(), [])

    def test_dia_fora_da_regua_nao_manda_nada(self):
        self._mensalidade(date(2026, 9, 20))

        services.enviar_lembretes(hoje=date(2026, 9, 18))

        self.assertEqual(self._avisos(), [])

    # --- o que NÃO pode acontecer ---

    def test_rodar_duas_vezes_no_dia_nao_cobra_duas_vezes(self):
        """O cron pode rodar de novo num redeploy. Receber a mesma cobrança
        em duplicata é pior do que não receber nenhuma."""
        self._mensalidade(date(2026, 9, 20))

        services.enviar_lembretes(hoje=date(2026, 9, 20))
        services.enviar_lembretes(hoje=date(2026, 9, 20))

        self.assertEqual(self._avisos(), ["lembrete.no_dia"])

    def test_cobranca_ja_paga_nao_recebe_lembrete(self):
        self._mensalidade(date(2026, 9, 1), status=ChargeStatus.PAID)

        services.enviar_lembretes(hoje=date(2026, 9, 4))

        self.assertEqual(self._avisos(), [])

    def test_cliente_com_lembretes_pausados_nao_recebe(self):
        self.cliente.reminders_paused = True
        self.cliente.save(update_fields=["reminders_paused"])
        self._mensalidade(date(2026, 9, 1))

        services.enviar_lembretes(hoje=date(2026, 9, 4))

        self.assertEqual(self._avisos(), [])

    def test_cobranca_fixa_de_30_70_nao_entra_na_regua(self):
        """Decisão do Geny: cliente Fixo é venda nova e conversa aberta,
        cobrada pessoalmente."""
        Charge.objects.create(
            customer=self.cliente, charge_type=ChargeType.INITIAL, amount=Decimal("600.00"),
            due_date=date(2026, 9, 1), payment_method=PaymentMethod.PIX, percentage=Decimal("30.00"),
        )

        services.enviar_lembretes(hoje=date(2026, 9, 4))

        self.assertEqual(self._avisos(), [])

    def test_cobranca_cancelada_nao_recebe_lembrete(self):
        self._mensalidade(date(2026, 9, 1), status=ChargeStatus.CANCELLED)

        services.enviar_lembretes(hoje=date(2026, 9, 4))

        self.assertEqual(self._avisos(), [])

    # --- modo de teste ---

    def test_modo_teste_mostra_a_mensagem_sem_mandar_nada(self):
        self._mensalidade(date(2026, 9, 20))

        resultado = services.enviar_lembretes(hoje=date(2026, 9, 20), modo_teste=True)

        self.assertEqual(resultado["enviados"], 0)
        self.assertEqual(self._avisos(), [])
        self.assertEqual(len(resultado["previstos"]), 1)
        previsto = resultado["previstos"][0]
        self.assertIn("R$ 250,00", previsto["mensagem"])
        self.assertIn("Fulano", previsto["mensagem"])

    def test_modo_teste_nao_gasta_o_lembrete(self):
        """Depois de olhar no teste, o lembrete de verdade ainda precisa sair."""
        self._mensalidade(date(2026, 9, 20))

        services.enviar_lembretes(hoje=date(2026, 9, 20), modo_teste=True)
        services.enviar_lembretes(hoje=date(2026, 9, 20))

        self.assertEqual(self._avisos(), ["lembrete.no_dia"])

    # --- o conteúdo ---

    def test_a_mensagem_leva_valor_data_e_link(self):
        self._mensalidade(date(2026, 9, 20))

        resultado = services.enviar_lembretes(hoje=date(2026, 9, 17), modo_teste=True)

        texto = resultado["previstos"][0]["mensagem"]
        self.assertIn("R$ 250,00", texto)
        self.assertIn("20/09", texto)
        self.assertIn("https://mp.com/x", texto)

    def test_a_de_quinze_dias_cita_a_clausula_do_contrato(self):
        self._mensalidade(date(2026, 9, 1))

        resultado = services.enviar_lembretes(hoje=date(2026, 9, 16), modo_teste=True)

        self.assertIn("Cláusula 7ª", resultado["previstos"][0]["mensagem"])


class CobrancaNasceAntesDoVencimentoTests(FinanceServicesTestCase):
    """A cobrança recorrente passou a ser criada com antecedência — senão o
    lembrete de "3 dias antes" não teria a que se agarrar."""

    def test_cobranca_e_criada_antes_mas_vence_na_data_do_ciclo(self):
        assinatura = services.create_subscription(
            self.cliente, self.financeiro, service_description="Manutenção",
            amount=Decimal("250.00"), start_date=date(2026, 9, 20),
        )

        services.generate_recurring_charges(reference_date=date(2026, 9, 16))

        cobranca = Charge.objects.get(recurring_subscription=assinatura)
        self.assertEqual(cobranca.due_date, date(2026, 9, 20))

    def test_nao_cria_cobranca_cedo_demais(self):
        services.create_subscription(
            self.cliente, self.financeiro, service_description="Manutenção",
            amount=Decimal("250.00"), start_date=date(2026, 9, 20),
        )

        services.generate_recurring_charges(reference_date=date(2026, 9, 10))

        self.assertEqual(Charge.objects.filter(charge_type=ChargeType.RECURRING).count(), 0)


class FormatacaoDoValorNaMensagemTests(FinanceServicesTestCase):
    """Valor de milhar sem separador, numa cobrança, é onde o cliente lê
    errado — "R$ 1350,00" passa fácil por mil e trezentos ou treze mil."""

    def test_valor_de_milhar_sai_com_separador(self):
        projeto = self._criar_projeto(amount=Decimal("4500.00"))
        cobranca = services.create_initial_charge(projeto, self.financeiro)

        texto = services.montar_mensagem_da_cobranca(cobranca)

        self.assertIn("R$ 1.350,00", texto)
        self.assertNotIn("R$ 1350,00", texto)

    def test_valor_sem_milhar_continua_certo(self):
        projeto = self._criar_projeto(amount=Decimal("800.00"))
        cobranca = services.create_initial_charge(projeto, self.financeiro)

        self.assertIn("R$ 240,00", services.montar_mensagem_da_cobranca(cobranca))
