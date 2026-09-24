"""A assinatura é a parte do sistema que pode ir parar num processo.

Cada teste aqui existe por causa de uma pergunta que um advogado faria:
quem assinou? leu o quê? o texto mudou depois? dá pra alguém assinar no lugar
do cliente? o link vaza pra quem não deveria?
"""

import hashlib
from decimal import Decimal

from django.test import TestCase, override_settings
from rest_framework.test import APITestCase

from apps.contracts import services
from apps.contracts.models import Contract, ContractStatus
from apps.core.choices import PaymentMethod
from apps.core.exceptions import DomainError
from apps.customers.models import BillingType, Customer, CustomerKind
from apps.finance import services as finance_services
from apps.users.models import Role, User

CPF_DO_CLIENTE = "11144477735"
OUTRO_CPF = "52998224725"


class BaseContrato(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="adm", password="senha-forte-123", role=Role.ADMIN)
        self.cliente = Customer.objects.create(
            kind=CustomerKind.INDIVIDUAL, legal_name="Fulano de Tal", document=CPF_DO_CLIENTE,
            phone="69992264398", preferred_payment_method=PaymentMethod.PIX,
            created_by=self.admin, billing_type=BillingType.FIXED,
            project_type="WEBSITE", project_notes="Site institucional da clínica",
        )

    def _contrato_enviado(self) -> Contract:
        contrato = services.criar_contrato(self.cliente, self.admin)
        return services.enviar_para_assinatura(contrato, self.admin)

    def _assinar(self, contrato, **ajustes):
        dados = {"nome": "Fulano de Tal", "documento": CPF_DO_CLIENTE,
                 "aceite": "on"}
        dados.update(ajustes)
        return self.client.post(f"/contrato/{contrato.signing_token}/assinar/", dados)


class GerarContratoTests(BaseContrato):
    def test_numero_e_sequencial_por_ano(self):
        a = services.criar_contrato(self.cliente, self.admin)
        b = services.criar_contrato(self.cliente, self.admin)

        self.assertTrue(a.number.startswith("FENY-"))
        self.assertEqual(int(b.number.rsplit("-", 1)[1]), int(a.number.rsplit("-", 1)[1]) + 1)

    def test_condicoes_de_pagamento_saem_das_cobrancas_do_cliente(self):
        """O contrato não pode dizer um valor e o sistema cobrar outro."""
        finance_services.create_customer_fixed_charges(self.cliente, Decimal("2000.00"))

        contrato = services.criar_contrato(self.cliente, self.admin)

        self.assertEqual(contrato.total_amount, Decimal("2000.00"))
        self.assertIn("R$ 600,00", contrato.condicoes_pagamento)
        self.assertIn("R$ 1.400,00", contrato.condicoes_pagamento)

    def test_contratada_sai_como_pessoa_fisica_enquanto_nao_houver_cnpj(self):
        """A Feny ainda é pessoa física: quem contrata é o CPF, com "Feny"
        como nome fantasia."""
        contrato = services.criar_contrato(self.cliente, self.admin)

        self.assertIn("inscrito no CPF sob o nº 059.548.972-98", contrato.body)
        self.assertIn("nome fantasia Feny", contrato.body)
        self.assertNotIn("[PREENCHER", contrato.body)

    @override_settings(FENY_CNPJ="11222333000181", FENY_RAZAO_SOCIAL="Feny Tecnologia Ltda")
    def test_contrato_vira_pessoa_juridica_sozinho_quando_o_cnpj_existir(self):
        contrato = services.criar_contrato(self.cliente, self.admin)

        self.assertIn("Feny Tecnologia Ltda", contrato.body)
        self.assertIn("CNPJ sob o nº 11.222.333/0001-81", contrato.body)
        self.assertNotIn("nome fantasia", contrato.body)

    def test_sem_comarca_o_foro_e_o_do_cliente(self):
        """Cláusula de foro que joga o cliente pra longe de casa costuma cair
        em juízo. Sem comarca informada, o padrão é o domicílio dele."""
        contrato = services.criar_contrato(self.cliente, self.admin)

        self.assertIn("foro da comarca do domicílio da CONTRATANTE", contrato.body)

    @override_settings(FENY_COMARCA="Ji-Paraná/RO", FENY_ENDERECO="Rua X, 100, Ji-Paraná/RO")
    def test_comarca_e_endereco_entram_quando_informados(self):
        contrato = services.criar_contrato(self.cliente, self.admin)

        self.assertIn("foro da comarca de Ji-Paraná/RO", contrato.body)
        self.assertIn("com sede em Rua X, 100", contrato.body)

    def test_contrato_ja_assinado_nao_muda_quando_o_cnpj_chegar(self):
        """O corpo fica congelado em cada contrato: abrir CNPJ amanhã não
        reescreve o que o cliente assinou ontem."""
        contrato = self._contrato_enviado()
        self._assinar(contrato)
        contrato.refresh_from_db()
        corpo_assinado = contrato.body

        with self.settings(FENY_CNPJ="11222333000181", FENY_RAZAO_SOCIAL="Feny Ltda"):
            contrato.refresh_from_db()

        self.assertEqual(contrato.body, corpo_assinado)
        self.assertIn("059.548.972-98", contrato.body)

    def test_padroes_das_quatro_decisoes_entram_no_texto(self):
        contrato = services.criar_contrato(self.cliente, self.admin)

        self.assertEqual(contrato.prazo_dias, 30)
        self.assertEqual(contrato.garantia_dias, 90)
        self.assertIn("30 (trinta) dias corridos", contrato.body)
        self.assertIn("90 (noventa) dias", contrato.body)
        self.assertIn("multa de 2%", contrato.body)
        self.assertIn("juros de 1% ao mês", contrato.body)
        self.assertIn("titular do código-fonte", contrato.body)

    def test_clausula_de_aceite_eletronico_esta_sempre_presente(self):
        """É ela que sustenta a assinatura simples (MP 2.200-2, art. 10 §2º).
        Sem essa cláusula, o resto do mecanismo não se sustenta."""
        contrato = services.criar_contrato(self.cliente, self.admin)

        self.assertIn("MP 2.200-2/2001", contrato.body)
        self.assertIn("Lei 14.063/2020", contrato.body)


class CongelamentoDoTextoTests(BaseContrato):
    def test_rascunho_pode_ser_alterado(self):
        contrato = services.criar_contrato(self.cliente, self.admin)

        services.atualizar_contrato(contrato, self.admin, prazo_dias=45)

        contrato.refresh_from_db()
        self.assertIn("45 (quarenta e cinco) dias corridos", contrato.body)

    def test_contrato_enviado_nao_pode_mais_ser_alterado(self):
        """Depois que o cliente tem o link, mudar o texto por baixo dele
        transformaria a assinatura em nada."""
        contrato = self._contrato_enviado()

        with self.assertRaises(DomainError):
            services.atualizar_contrato(contrato, self.admin, prazo_dias=90)

    def test_contrato_assinado_nao_pode_ser_alterado_nem_cancelado(self):
        contrato = self._contrato_enviado()
        self._assinar(contrato)
        contrato.refresh_from_db()

        with self.assertRaises(DomainError):
            services.atualizar_contrato(contrato, self.admin, prazo_dias=90)
        with self.assertRaises(DomainError):
            services.cancelar(contrato, self.admin)


class PaginaDeAssinaturaTests(BaseContrato):
    def test_rascunho_nao_abre_pelo_link(self):
        """O link existe desde a criação, mas só vale depois do envio."""
        contrato = services.criar_contrato(self.cliente, self.admin)

        resposta = self.client.get(f"/contrato/{contrato.signing_token}/")

        self.assertEqual(resposta.status_code, 404)

    def test_token_errado_da_404(self):
        self.assertEqual(self.client.get("/contrato/nao-existe/").status_code, 404)

    def test_contrato_enviado_abre_e_mostra_o_texto(self):
        contrato = self._contrato_enviado()

        resposta = self.client.get(f"/contrato/{contrato.signing_token}/")

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "CLÁUSULA 1ª")
        self.assertContains(resposta, "Assinar contrato")

    def test_pagina_publica_nao_pode_ser_indexada(self):
        contrato = self._contrato_enviado()
        resposta = self.client.get(f"/contrato/{contrato.signing_token}/")
        self.assertContains(resposta, "noindex")


class AssinarTests(BaseContrato):
    def test_assinatura_valida_registra_toda_a_prova(self):
        contrato = self._contrato_enviado()

        self._assinar(contrato)

        contrato.refresh_from_db()
        self.assertEqual(contrato.status, ContractStatus.SIGNED)
        self.assertEqual(contrato.signer_name, "Fulano de Tal")
        self.assertEqual(contrato.signer_document, CPF_DO_CLIENTE)
        self.assertIsNotNone(contrato.signed_at)
        self.assertIsNotNone(contrato.signer_ip)
        self.assertEqual(
            contrato.content_hash, hashlib.sha256(contrato.body.encode("utf-8")).hexdigest()
        )

    def test_hash_prova_que_o_texto_nao_mudou(self):
        contrato = self._contrato_enviado()
        self._assinar(contrato)
        contrato.refresh_from_db()

        adulterado = contrato.body.replace("30 (trinta)", "90 (noventa)")

        self.assertNotEqual(hashlib.sha256(adulterado.encode()).hexdigest(), contrato.content_hash)

    def test_cpf_de_outra_pessoa_nao_assina_pelo_cliente(self):
        """Quem tiver o link não pode assinar no lugar do titular."""
        contrato = self._contrato_enviado()

        resposta = self._assinar(contrato, documento=OUTRO_CPF)

        self.assertEqual(resposta.status_code, 400)
        self.assertContains(resposta, "não é o do contrato", status_code=400)
        contrato.refresh_from_db()
        self.assertEqual(contrato.status, ContractStatus.SENT)

    def test_cpf_invalido_nao_assina(self):
        contrato = self._contrato_enviado()

        resposta = self._assinar(contrato, documento="11111111111")

        self.assertEqual(resposta.status_code, 400)
        contrato.refresh_from_db()
        self.assertEqual(contrato.status, ContractStatus.SENT)

    def test_sem_marcar_o_aceite_nao_assina(self):
        contrato = self._contrato_enviado()

        resposta = self._assinar(contrato, aceite="")

        self.assertEqual(resposta.status_code, 400)
        contrato.refresh_from_db()
        self.assertEqual(contrato.status, ContractStatus.SENT)

    def test_nome_incompleto_nao_assina(self):
        contrato = self._contrato_enviado()

        resposta = self._assinar(contrato, nome="Fulano")

        self.assertEqual(resposta.status_code, 400)

    def test_assinar_duas_vezes_nao_sobrescreve_a_primeira(self):
        contrato = self._contrato_enviado()
        self._assinar(contrato)
        contrato.refresh_from_db()
        assinado_em = contrato.signed_at

        self._assinar(contrato, nome="Outra Pessoa")

        contrato.refresh_from_db()
        self.assertEqual(contrato.signed_at, assinado_em)
        self.assertEqual(contrato.signer_name, "Fulano de Tal")

    def test_contrato_cancelado_nao_pode_ser_assinado(self):
        contrato = self._contrato_enviado()
        services.cancelar(contrato, self.admin)

        self.client.get(f"/contrato/{contrato.signing_token}/")
        resposta = self._assinar(contrato)

        self.assertEqual(resposta.status_code, 400)

    def test_pagina_do_assinado_mostra_o_selo_e_esconde_o_formulario(self):
        contrato = self._contrato_enviado()
        self._assinar(contrato)

        resposta = self.client.get(f"/contrato/{contrato.signing_token}/")

        self.assertContains(resposta, "Assinado eletronicamente")
        self.assertContains(resposta, "111.444.777-35")
        self.assertNotContains(resposta, "Assinar contrato")

    def test_cliente_pessoa_juridica_aceita_cpf_do_representante(self):
        """Quem assina por uma empresa é uma pessoa, e o CPF dela nunca vai
        bater com o CNPJ do contrato."""
        empresa = Customer.objects.create(
            kind=CustomerKind.COMPANY, legal_name="Clínica Exemplo Ltda",
            document="11222333000181", phone="69992264398",
            preferred_payment_method=PaymentMethod.PIX, created_by=self.admin,
        )
        contrato = services.enviar_para_assinatura(
            services.criar_contrato(empresa, self.admin), self.admin
        )

        self.client.post(f"/contrato/{contrato.signing_token}/assinar/",
                         {"nome": "Maria Souza", "documento": OUTRO_CPF, "aceite": "on"})

        contrato.refresh_from_db()
        self.assertEqual(contrato.status, ContractStatus.SIGNED)


class ContractApiTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="adm", password="senha-forte-123", role=Role.ADMIN)
        self.dev = User.objects.create_user(username="dev", password="senha-forte-123", role=Role.DEVELOPER)
        self.cliente = Customer.objects.create(
            kind=CustomerKind.INDIVIDUAL, legal_name="Fulano de Tal", document=CPF_DO_CLIENTE,
            phone="69992264398", preferred_payment_method=PaymentMethod.PIX,
            created_by=self.admin, billing_type=BillingType.FIXED,
        )

    def test_admin_gera_contrato_e_recebe_o_link(self):
        self.client.force_authenticate(self.admin)

        resposta = self.client.post("/api/v1/contracts/gerar/", {"customer": str(self.cliente.id)})

        self.assertEqual(resposta.status_code, 201)
        self.assertIn("/contrato/", resposta.data["signing_url"])
        self.assertTrue(resposta.data["signing_url"].startswith("http"))

    def test_desenvolvedor_nao_gera_contrato(self):
        self.client.force_authenticate(self.dev)

        resposta = self.client.post("/api/v1/contracts/gerar/", {"customer": str(self.cliente.id)})

        self.assertEqual(resposta.status_code, 403)

    def test_link_de_assinatura_nunca_sai_na_listagem_sem_login(self):
        self.assertEqual(self.client.get("/api/v1/contracts/").status_code, 401)
