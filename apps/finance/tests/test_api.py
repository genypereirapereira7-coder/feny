from decimal import Decimal
from unittest.mock import patch

from rest_framework import status
from rest_framework.test import APITestCase

from apps.core.choices import PaymentMethod
from apps.customers.models import Customer, CustomerKind
from apps.finance.models import Charge, ChargeStatus, ChargeType, Commission, Expense
from apps.users.models import Role, User


class FinanceApiTestCase(APITestCase):
    def setUp(self):
        self.vendedor = User.objects.create_user(username="v1", password="senha-forte-123", role=Role.SALES)
        self.gerente = User.objects.create_user(username="g1", password="senha-forte-123", role=Role.MANAGER)
        self.financeiro = User.objects.create_user(username="f1", password="senha-forte-123", role=Role.FINANCE)
        self.dev = User.objects.create_user(username="dev1", password="senha-forte-123", role=Role.DEVELOPER)

        self.cliente = Customer.objects.create(
            kind=CustomerKind.INDIVIDUAL, legal_name="Fulano", document="11144477735",
            preferred_payment_method=PaymentMethod.BOLETO, created_by=self.vendedor,
        )

    def _cobranca_inicial(self) -> Charge:
        """Cobra o sinal (30%) do cliente FIXO, direto no cadastro."""
        return Charge.objects.create(
            customer=self.cliente, charge_type=ChargeType.INITIAL, percentage=Decimal("30.00"),
            amount=Decimal("3000.00"), due_date="2026-09-10", payment_method=PaymentMethod.BOLETO,
            status=ChargeStatus.PENDING,
        )


class ChargePermissionTests(FinanceApiTestCase):
    def test_financeiro_lista_cobrancas(self):
        self.client.force_authenticate(self.financeiro)
        self._cobranca_inicial()
        resposta = self.client.get("/api/v1/finance/charges/")
        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resposta.data["results"]), 1)

    def test_vendedor_nao_acessa_finance(self):
        self.client.force_authenticate(self.vendedor)
        resposta = self.client.get("/api/v1/finance/charges/")
        self.assertEqual(resposta.status_code, status.HTTP_403_FORBIDDEN)

    def test_dev_nao_acessa_finance(self):
        self.client.force_authenticate(self.dev)
        resposta = self.client.get("/api/v1/finance/charges/")
        self.assertEqual(resposta.status_code, status.HTTP_403_FORBIDDEN)

    def test_filtra_por_cliente(self):
        self.client.force_authenticate(self.financeiro)
        self._cobranca_inicial()

        resposta = self.client.get(f"/api/v1/finance/charges/?customer={self.cliente.id}")
        self.assertEqual(len(resposta.data["results"]), 1)

        resposta_vazia = self.client.get("/api/v1/finance/charges/?customer=00000000-0000-0000-0000-000000000000")
        self.assertEqual(len(resposta_vazia.data["results"]), 0)

    def test_gerente_so_ve_nao_cria(self):
        self.client.force_authenticate(self.gerente)
        resposta_leitura = self.client.get("/api/v1/finance/charges/")
        self.assertEqual(resposta_leitura.status_code, status.HTTP_200_OK)

        cobranca = self._cobranca_inicial()
        resposta_escrita = self.client.post(
            f"/api/v1/finance/charges/{cobranca.id}/confirm-payment/",
            {"external_id": "mp-abc", "amount": "3000.00", "method": "PIX"},
        )
        self.assertEqual(resposta_escrita.status_code, status.HTTP_403_FORBIDDEN)

    def test_confirma_pagamento_e_cancela_via_api(self):
        self.client.force_authenticate(self.financeiro)
        cobranca = self._cobranca_inicial()

        resposta = self.client.post(
            f"/api/v1/finance/charges/{cobranca.id}/confirm-payment/",
            {"external_id": "mp-abc", "amount": "3000.00", "method": "PIX"},
        )
        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.assertEqual(resposta.data["status"], ChargeStatus.PAID)

        outra_cobranca_pendente = Charge.objects.create(
            customer=self.cliente, charge_type=ChargeType.SCOPE_CHANGE,
            amount=Decimal("500.00"), due_date="2026-10-01", payment_method=PaymentMethod.BOLETO,
        )
        resposta_cancela = self.client.post(f"/api/v1/finance/charges/{outra_cobranca_pendente.id}/cancel/")
        self.assertEqual(resposta_cancela.status_code, status.HTTP_200_OK)
        self.assertEqual(resposta_cancela.data["status"], ChargeStatus.CANCELLED)


class PaymentAndRevenueApiTests(FinanceApiTestCase):
    """Frontend §31/§32 (histórico de pagamento na cobrança) e §38 (Receitas)."""

    def test_filtra_pagamento_por_cobranca(self):
        self.client.force_authenticate(self.financeiro)
        cobranca = self._cobranca_inicial()
        self.client.post(
            f"/api/v1/finance/charges/{cobranca.id}/confirm-payment/",
            {"external_id": "mp-abc", "amount": "3000.00", "method": "PIX"},
        )

        resposta = self.client.get(f"/api/v1/finance/payments/?charge={cobranca.id}")
        self.assertEqual(len(resposta.data["results"]), 1)

        resposta_vazia = self.client.get("/api/v1/finance/payments/?charge=00000000-0000-0000-0000-000000000000")
        self.assertEqual(len(resposta_vazia.data["results"]), 0)

    def test_pagamento_confirmado_gera_receita_visivel_na_api(self):
        self.client.force_authenticate(self.financeiro)
        cobranca = self._cobranca_inicial()
        self.client.post(
            f"/api/v1/finance/charges/{cobranca.id}/confirm-payment/",
            {"external_id": "mp-abc", "amount": "3000.00", "method": "PIX"},
        )

        resposta = self.client.get("/api/v1/finance/revenues/")
        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resposta.data["results"]), 1)
        self.assertEqual(resposta.data["results"][0]["amount"], "3000.00")
        self.assertEqual(resposta.data["results"][0]["source"], "OTHER")

    def test_vendedor_nao_ve_receitas(self):
        self.client.force_authenticate(self.vendedor)
        resposta = self.client.get("/api/v1/finance/revenues/")
        self.assertEqual(resposta.status_code, status.HTTP_403_FORBIDDEN)

    def test_gerente_ve_receitas(self):
        self.client.force_authenticate(self.gerente)
        resposta = self.client.get("/api/v1/finance/revenues/")
        self.assertEqual(resposta.status_code, status.HTTP_200_OK)


class IssueChargeApiTests(FinanceApiTestCase):
    @patch("apps.finance.services.mercadopago_adapter.create_charge_preference")
    def test_financeiro_emite_cobranca_no_mercado_pago(self, mock_create_preference):
        mock_create_preference.return_value = {"external_id": "pref-1", "payment_link": "https://pay/1"}
        self.client.force_authenticate(self.financeiro)
        cobranca = self._cobranca_inicial()

        resposta = self.client.post(f"/api/v1/finance/charges/{cobranca.id}/issue/")

        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.assertEqual(resposta.data["external_id"], "pref-1")
        self.assertEqual(resposta.data["payment_link"], "https://pay/1")

    def test_sem_mercado_pago_configurado_devolve_400_nao_500(self):
        self.client.force_authenticate(self.financeiro)
        cobranca = self._cobranca_inicial()

        resposta = self.client.post(f"/api/v1/finance/charges/{cobranca.id}/issue/")
        self.assertEqual(resposta.status_code, status.HTTP_400_BAD_REQUEST)


class ExpenseApiTests(FinanceApiTestCase):
    def test_financeiro_cria_e_paga_despesa(self):
        self.client.force_authenticate(self.financeiro)
        criada = self.client.post(
            "/api/v1/finance/expenses/",
            {"category": "infra", "description": "Servidor", "amount": "150.00", "due_date": "2026-09-10"},
        ).data
        self.assertEqual(criada["status"], Expense.Status.PENDING)

        paga = self.client.post(f"/api/v1/finance/expenses/{criada['id']}/pay/")
        self.assertEqual(paga.status_code, status.HTTP_200_OK)
        self.assertEqual(paga.data["status"], Expense.Status.PAID)

    def test_vendedor_nao_cria_despesa(self):
        self.client.force_authenticate(self.vendedor)
        resposta = self.client.post(
            "/api/v1/finance/expenses/",
            {"category": "infra", "description": "x", "amount": "10.00", "due_date": "2026-09-10"},
        )
        self.assertEqual(resposta.status_code, status.HTTP_403_FORBIDDEN)


class CommissionApiTests(FinanceApiTestCase):
    def _gerar_comissao(self) -> dict:
        self.client.force_authenticate(self.financeiro)
        cobranca = self._cobranca_inicial()
        self.client.post(
            f"/api/v1/finance/charges/{cobranca.id}/confirm-payment/",
            {"external_id": "mp-abc", "amount": "3000.00", "method": "PIX"},
        )
        return Commission.objects.get(payment__charge=cobranca)

    def test_vendedor_ve_so_a_propria_comissao(self):
        comissao = self._gerar_comissao()
        outro_vendedor = User.objects.create_user(username="v2", password="senha-forte-123", role=Role.SALES)

        self.client.force_authenticate(self.vendedor)
        resposta = self.client.get("/api/v1/finance/commissions/")
        self.assertEqual(len(resposta.data["results"]), 1)
        self.assertEqual(resposta.data["results"][0]["id"], str(comissao.id))

        self.client.force_authenticate(outro_vendedor)
        resposta_outro = self.client.get("/api/v1/finance/commissions/")
        self.assertEqual(len(resposta_outro.data["results"]), 0)

    def test_vendedor_nao_marca_a_propria_comissao_como_paga(self):
        comissao = self._gerar_comissao()
        self.client.force_authenticate(self.vendedor)
        resposta = self.client.post(f"/api/v1/finance/commissions/{comissao.id}/pay/")
        self.assertEqual(resposta.status_code, status.HTTP_403_FORBIDDEN)

    def test_financeiro_marca_comissao_como_paga(self):
        comissao = self._gerar_comissao()
        self.client.force_authenticate(self.financeiro)
        resposta = self.client.post(f"/api/v1/finance/commissions/{comissao.id}/pay/")
        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.assertEqual(resposta.data["status"], Commission.Status.PAID)


class SubscriptionApiTests(FinanceApiTestCase):
    def _payload(self, **overrides):
        payload = {
            "customer": str(self.cliente.id), "service_description": "Hospedagem mensal",
            "amount": "150.00", "start_date": "2026-09-10",
        }
        payload.update(overrides)
        return payload

    def test_financeiro_cria_assinatura(self):
        self.client.force_authenticate(self.financeiro)
        resposta = self.client.post("/api/v1/finance/subscriptions/", self._payload())

        self.assertEqual(resposta.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resposta.data["status"], "ACTIVE")
        self.assertEqual(resposta.data["next_billing_date"], "2026-09-10")

    def test_vendedor_nao_cria_assinatura(self):
        self.client.force_authenticate(self.vendedor)
        resposta = self.client.post("/api/v1/finance/subscriptions/", self._payload())
        self.assertEqual(resposta.status_code, status.HTTP_403_FORBIDDEN)

    def test_gerente_so_ve_nao_cria(self):
        self.client.force_authenticate(self.gerente)
        resposta_leitura = self.client.get("/api/v1/finance/subscriptions/")
        self.assertEqual(resposta_leitura.status_code, status.HTTP_200_OK)

        resposta_escrita = self.client.post("/api/v1/finance/subscriptions/", self._payload())
        self.assertEqual(resposta_escrita.status_code, status.HTTP_403_FORBIDDEN)

    def test_pausa_retoma_e_cancela_via_api(self):
        self.client.force_authenticate(self.financeiro)
        criada = self.client.post("/api/v1/finance/subscriptions/", self._payload()).data

        pausada = self.client.post(f"/api/v1/finance/subscriptions/{criada['id']}/pause/")
        self.assertEqual(pausada.data["status"], "PAUSED")

        retomada = self.client.post(f"/api/v1/finance/subscriptions/{criada['id']}/resume/")
        self.assertEqual(retomada.data["status"], "ACTIVE")

        cancelada = self.client.post(f"/api/v1/finance/subscriptions/{criada['id']}/cancel/")
        self.assertEqual(cancelada.data["status"], "CANCELLED")

    def test_nao_edita_valor_de_assinatura_existente(self):
        self.client.force_authenticate(self.financeiro)
        criada = self.client.post("/api/v1/finance/subscriptions/", self._payload()).data

        resposta = self.client.patch(f"/api/v1/finance/subscriptions/{criada['id']}/", {"amount": "999.00"})
        self.assertEqual(resposta.status_code, status.HTTP_400_BAD_REQUEST)

    def test_edita_descricao_do_servico(self):
        self.client.force_authenticate(self.financeiro)
        criada = self.client.post("/api/v1/finance/subscriptions/", self._payload()).data

        resposta = self.client.patch(
            f"/api/v1/finance/subscriptions/{criada['id']}/", {"service_description": "Hospedagem + manutenção"}
        )
        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.assertEqual(resposta.data["service_description"], "Hospedagem + manutenção")

    def test_sem_rota_de_exclusao(self):
        self.client.force_authenticate(self.financeiro)
        criada = self.client.post("/api/v1/finance/subscriptions/", self._payload()).data

        resposta = self.client.delete(f"/api/v1/finance/subscriptions/{criada['id']}/")
        self.assertIn(resposta.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_405_METHOD_NOT_ALLOWED))
