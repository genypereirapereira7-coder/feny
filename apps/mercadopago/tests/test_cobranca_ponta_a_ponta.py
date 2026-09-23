"""O caminho inteiro de um pagamento, do link até "pago" na tela.

Os outros testes cobrem cada peça isolada. Este cobre a pergunta que
realmente importa pro dono do sistema: *se o cliente pagar agora, aparece
como pago?* São dois caminhos independentes e este arquivo exercita os dois
com o formato de resposta que o Mercado Pago manda de verdade — copiado de
um pagamento real (nº 179446336237, R$ 1,40), não inventado:

1. o aviso (webhook), que é o caminho rápido;
2. a conferência, que é a rede de segurança pra quando o aviso não chega.

O ponto do teste é que basta UM dos dois funcionar — e que os dois juntos
não registram o dinheiro em dobro.
"""

from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.core.choices import PaymentMethod
from apps.customers.models import Customer, CustomerKind
from apps.finance import services as finance_services
from apps.finance.models import Charge, ChargeStatus, ChargeType, Payment, Revenue
from apps.users.models import Role, User

URL_DO_AVISO = "https://feny-production.up.railway.app/api/webhooks/mercadopago/"


def pagamento_real(charge, **ajustes) -> dict:
    """A resposta do Mercado Pago, com os nomes de campo que ele usa mesmo."""
    corpo = {
        "id": 179446336237,
        "status": "approved",
        "status_detail": "accredited",
        "transaction_amount": float(charge.amount),
        "payment_method_id": "pix",
        "payment_type_id": "bank_transfer",
        "date_approved": "2026-09-22T21:14:03.000-04:00",
        "external_reference": str(charge.id),
        "currency_id": "BRL",
    }
    corpo.update(ajustes)
    return corpo


class CobrancaPontaAPontaTests(TestCase):
    def setUp(self):
        self.financeiro = User.objects.create_user(
            username="fin1", password="senha-forte-123", role=Role.FINANCE
        )
        self.cliente = Customer.objects.create(
            kind=CustomerKind.INDIVIDUAL, legal_name="Cliente Teste", document="11144477735",
            phone="69992264398", email="cliente@exemplo.com.br",
            preferred_payment_method=PaymentMethod.PIX, created_by=self.financeiro,
        )
        self.cobranca = Charge.objects.create(
            customer=self.cliente, charge_type=ChargeType.RECURRING,
            amount=Decimal("1.40"), due_date="2026-09-22",
            payment_method=PaymentMethod.PIX, status=ChargeStatus.PENDING,
        )

    def _avisar(self, pagamento):
        """Simula o Mercado Pago batendo no webhook, como ele faz de verdade:
        um POST com o id do pagamento, sem os dados — quem busca é o sistema."""
        with patch("apps.mercadopago.client.get_payment", return_value=pagamento):
            return self.client.post(
                "/api/webhooks/mercadopago/",
                {"type": "payment", "data": {"id": str(pagamento["id"])}},
                content_type="application/json",
            )

    def _conferir(self, pagamentos):
        with patch("apps.mercadopago.client.search_payments", return_value=pagamentos):
            return finance_services.reconciliar_pagamentos()

    # --- o link que o cliente recebe precisa pedir o aviso de volta ---

    @override_settings(MERCADOPAGO_NOTIFICATION_URL=URL_DO_AVISO, MERCADOPAGO_ACCESS_TOKEN="token-de-teste")
    def test_link_de_pagamento_pede_o_aviso_de_volta_pro_sistema(self):
        """Sem `notification_url` no link, o Mercado Pago não tem pra onde
        avisar e o pagamento nunca chegaria sozinho."""
        enviado = {}

        class RespostaFalsa:
            ok = True

            @staticmethod
            def json():
                return {"id": "pref-123", "init_point": "https://mp.com/checkout/pref-123"}

        def capturar(url, json, headers, timeout):
            enviado.update(json)
            return RespostaFalsa()

        with patch("apps.mercadopago.client.requests.post", side_effect=capturar):
            finance_services.issue_charge(self.cobranca, self.financeiro)

        self.assertEqual(enviado["notification_url"], URL_DO_AVISO)
        self.assertEqual(enviado["external_reference"], str(self.cobranca.id))

    # --- caminho 1: o aviso chega ---

    def test_pagamento_registra_quando_o_aviso_chega(self):
        resposta = self._avisar(pagamento_real(self.cobranca))

        self.assertEqual(resposta.status_code, 200)
        self.cobranca.refresh_from_db()
        self.assertEqual(self.cobranca.status, ChargeStatus.PAID)
        self.assertIsNotNone(self.cobranca.paid_at)
        self.assertEqual(Payment.objects.filter(charge=self.cobranca).count(), 1)
        self.assertEqual(Revenue.objects.count(), 1)

    # --- caminho 2: o aviso não chega ---

    def test_pagamento_registra_mesmo_sem_o_aviso_chegar(self):
        """Exatamente o que aconteceu com a cobrança de R$ 1,40: pagamento
        aprovado no Mercado Pago, nenhum aviso recebido."""
        resultado = self._conferir([pagamento_real(self.cobranca)])

        self.cobranca.refresh_from_db()
        self.assertEqual(self.cobranca.status, ChargeStatus.PAID)
        self.assertEqual(resultado["confirmadas"], 1)
        self.assertEqual(Payment.objects.filter(charge=self.cobranca).count(), 1)
        self.assertEqual(Revenue.objects.count(), 1)

    # --- os dois juntos não podem contar o dinheiro duas vezes ---

    def test_aviso_e_depois_conferencia_nao_duplicam_a_receita(self):
        self._avisar(pagamento_real(self.cobranca))
        self._conferir([pagamento_real(self.cobranca)])

        self.assertEqual(Payment.objects.filter(charge=self.cobranca).count(), 1)
        self.assertEqual(Revenue.objects.count(), 1)

    def test_conferencia_e_depois_aviso_nao_duplicam_a_receita(self):
        self._conferir([pagamento_real(self.cobranca)])
        self._avisar(pagamento_real(self.cobranca))

        self.assertEqual(Payment.objects.filter(charge=self.cobranca).count(), 1)
        self.assertEqual(Revenue.objects.count(), 1)

    def test_duas_conferencias_seguidas_nao_duplicam_a_receita(self):
        self._conferir([pagamento_real(self.cobranca)])
        self._conferir([pagamento_real(self.cobranca)])

        self.assertEqual(Payment.objects.filter(charge=self.cobranca).count(), 1)
        self.assertEqual(Revenue.objects.count(), 1)

    # --- o que NÃO pode virar "pago" ---

    def test_pagamento_recusado_nao_marca_como_pago(self):
        self._conferir([pagamento_real(self.cobranca, status="rejected")])
        self._avisar(pagamento_real(self.cobranca, status="rejected"))

        self.cobranca.refresh_from_db()
        self.assertNotEqual(self.cobranca.status, ChargeStatus.PAID)
        self.assertEqual(Revenue.objects.count(), 0)

    def test_pix_gerado_mas_ainda_nao_pago_continua_pendente(self):
        self._conferir([pagamento_real(self.cobranca, status="pending")])

        self.cobranca.refresh_from_db()
        self.assertEqual(self.cobranca.status, ChargeStatus.PENDING)

    def test_pagamento_de_outra_cobranca_nao_contamina_esta(self):
        """A busca é por `external_reference`, mas o teste garante que um
        resultado de outra cobrança não seria aplicado nesta."""
        outra = Charge.objects.create(
            customer=self.cliente, charge_type=ChargeType.RECURRING,
            amount=Decimal("99.00"), due_date="2026-09-22",
            payment_method=PaymentMethod.PIX, status=ChargeStatus.PENDING,
        )
        self._avisar(pagamento_real(outra))

        self.cobranca.refresh_from_db()
        outra.refresh_from_db()
        self.assertEqual(self.cobranca.status, ChargeStatus.PENDING)
        self.assertEqual(outra.status, ChargeStatus.PAID)

    # --- valor e meio de pagamento chegam certos ---

    def test_valor_e_meio_de_pagamento_vem_do_mercado_pago(self):
        self._conferir([pagamento_real(self.cobranca, payment_method_id="credit_card")])

        pagamento = Payment.objects.get(charge=self.cobranca)
        self.assertEqual(pagamento.amount, Decimal("1.40"))
        self.assertEqual(pagamento.method, "credit_card")
        self.assertEqual(pagamento.external_id, "179446336237")
        self.assertEqual(Revenue.objects.get().amount, Decimal("1.40"))

    def test_data_do_pagamento_e_a_do_mercado_pago_nao_a_de_hoje(self):
        """A data guardada é a do pagamento, não a da conferência — senão um
        pagamento de ontem conferido hoje entraria no mês errado do relatório.
        Comparada no fuso de São Paulo, que é o que aparece na tela."""
        self._conferir([pagamento_real(self.cobranca)])

        self.cobranca.refresh_from_db()
        em_sao_paulo = timezone.localtime(self.cobranca.paid_at)
        self.assertEqual(em_sao_paulo.date().isoformat(), "2026-09-22")
        self.assertEqual(em_sao_paulo.strftime("%H:%M"), "22:14")

    # --- a conferência não pode estragar o resto ---

    def test_cobranca_ja_paga_nao_e_mexida_de_novo(self):
        self._conferir([pagamento_real(self.cobranca)])
        pago_em = Charge.objects.get(pk=self.cobranca.pk).paid_at

        resultado = self._conferir([pagamento_real(self.cobranca)])

        self.assertEqual(resultado["consultadas"], 0)  # já não está pendente
        self.assertEqual(Charge.objects.get(pk=self.cobranca.pk).paid_at, pago_em)
