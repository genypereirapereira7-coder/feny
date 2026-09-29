from rest_framework import status
from rest_framework.test import APITestCase

from apps.core.choices import PaymentMethod
from apps.customers.models import BillingType, Customer, CustomerContact, CustomerKind
from apps.finance.models import SubscriptionStatus
from apps.projects.models import Project
from apps.users.models import Role, User


class CustomerApiTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="admin1", password="senha-forte-123", role=Role.ADMIN)
        self.vendedor = User.objects.create_user(username="v1", password="senha-forte-123", role=Role.SALES)
        self.outro_vendedor = User.objects.create_user(username="v2", password="senha-forte-123", role=Role.SALES)
        self.dev = User.objects.create_user(username="dev1", password="senha-forte-123", role=Role.DEVELOPER)

        self.payload_valido = {
            "kind": CustomerKind.INDIVIDUAL,
            "legal_name": "Fulano de Tal",
            "document": "111.444.777-35",
            "preferred_payment_method": PaymentMethod.BOLETO,
        }

    def test_vendedor_cria_cliente(self):
        self.client.force_authenticate(self.vendedor)
        resposta = self.client.post("/api/v1/customers/", self.payload_valido)

        self.assertEqual(resposta.status_code, status.HTTP_201_CREATED)
        cliente = Customer.objects.get()
        self.assertEqual(cliente.created_by, self.vendedor)
        self.assertEqual(cliente.document, "11144477735")

    def test_cpf_invalido_devolve_400_nao_500(self):
        self.client.force_authenticate(self.vendedor)
        payload = {**self.payload_valido, "document": "111.444.777-36"}

        resposta = self.client.post("/api/v1/customers/", payload)

        self.assertEqual(resposta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("document", resposta.data)

    def test_documento_duplicado_devolve_400_nao_500(self):
        """Achado num smoke test da Fase 4: `UniqueValidator` automático do
        DRF comparava o valor bruto (com pontuação) contra o normalizado no
        banco, nunca batia, e o duplicado só estourava dentro de `.save()`
        como 500. `validate()` agora checa unicidade manualmente, depois de
        normalizar."""
        self.client.force_authenticate(self.vendedor)
        self.client.post("/api/v1/customers/", self.payload_valido)

        resposta = self.client.post("/api/v1/customers/", {**self.payload_valido, "legal_name": "Outro Nome"})

        self.assertEqual(resposta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("document", resposta.data)
        self.assertEqual(Customer.objects.count(), 1)

    def test_cria_empresa_com_cnpj_formatado(self):
        """Achado no mesmo smoke test: `document` do model tem `max_length=14`
        (valor normalizado), mas o `ModelSerializer` herdava esse limite pro
        campo de entrada — um CNPJ formatado com pontuação (18 caracteres)
        era recusado por tamanho antes de `validate()` normalizar."""
        self.client.force_authenticate(self.vendedor)
        payload = {
            "kind": CustomerKind.COMPANY,
            "legal_name": "Empresa Fulano LTDA",
            "document": "11.222.333/0001-81",
            "preferred_payment_method": PaymentMethod.BOLETO,
        }

        resposta = self.client.post("/api/v1/customers/", payload)

        self.assertEqual(resposta.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resposta.data["document"], "11222333000181")

    def test_desenvolvedor_nao_cria_cliente(self):
        self.client.force_authenticate(self.dev)
        resposta = self.client.post("/api/v1/customers/", self.payload_valido)
        self.assertEqual(resposta.status_code, status.HTTP_403_FORBIDDEN)

    def test_qualquer_papel_autenticado_le_clientes(self):
        self.client.force_authenticate(self.dev)
        resposta = self.client.get("/api/v1/customers/")
        self.assertEqual(resposta.status_code, status.HTTP_200_OK)

    def test_vendedor_edita_cliente_que_criou(self):
        self.client.force_authenticate(self.vendedor)
        criado = self.client.post("/api/v1/customers/", self.payload_valido).data

        resposta = self.client.patch(f"/api/v1/customers/{criado['id']}/", {"phone": "11999999999"})
        self.assertEqual(resposta.status_code, status.HTTP_200_OK)

    def test_vendedor_nao_edita_cliente_de_outro_vendedor(self):
        self.client.force_authenticate(self.outro_vendedor)
        criado = self.client.post("/api/v1/customers/", self.payload_valido).data

        self.client.force_authenticate(self.vendedor)
        resposta = self.client.patch(f"/api/v1/customers/{criado['id']}/", {"phone": "11999999999"})
        self.assertEqual(resposta.status_code, status.HTTP_403_FORBIDDEN)

    def test_vendedor_nao_exclui_cliente(self):
        self.client.force_authenticate(self.vendedor)
        criado = self.client.post("/api/v1/customers/", self.payload_valido).data

        resposta = self.client.delete(f"/api/v1/customers/{criado['id']}/")
        self.assertEqual(resposta.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_exclui_cliente(self):
        self.client.force_authenticate(self.vendedor)
        criado = self.client.post("/api/v1/customers/", self.payload_valido).data

        self.client.force_authenticate(self.admin)
        resposta = self.client.delete(f"/api/v1/customers/{criado['id']}/")
        self.assertEqual(resposta.status_code, status.HTTP_204_NO_CONTENT)


class CustomerContactApiTests(APITestCase):
    def setUp(self):
        self.vendedor = User.objects.create_user(username="v1", password="senha-forte-123", role=Role.SALES)
        self.cliente = Customer.objects.create(
            kind=CustomerKind.INDIVIDUAL, legal_name="Fulano", document="11144477735",
            preferred_payment_method=PaymentMethod.BOLETO, created_by=self.vendedor,
        )

    def test_cria_contato_do_cliente(self):
        self.client.force_authenticate(self.vendedor)
        resposta = self.client.post(
            "/api/v1/customer-contacts/",
            {"customer": str(self.cliente.id), "name": "Fulaninho", "role": "financeiro"},
        )
        self.assertEqual(resposta.status_code, status.HTTP_201_CREATED)
        self.assertEqual(CustomerContact.objects.count(), 1)

    def test_filtra_contatos_por_cliente(self):
        CustomerContact.objects.create(customer=self.cliente, name="Contato 1")
        outro_cliente = Customer.objects.create(
            kind=CustomerKind.COMPANY, legal_name="Outra Empresa", document="11222333000181",
            preferred_payment_method=PaymentMethod.CARD, created_by=self.vendedor,
        )
        CustomerContact.objects.create(customer=outro_cliente, name="Contato 2")

        self.client.force_authenticate(self.vendedor)
        resposta = self.client.get(f"/api/v1/customer-contacts/?customer={self.cliente.id}")

        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resposta.data["results"]), 1)
        self.assertEqual(resposta.data["results"][0]["name"], "Contato 1")


class CustomerSearchAndOrderingTests(APITestCase):
    """Frontend §19 ("Buscar", "Ordenar") — filtro nativo do DRF."""

    def setUp(self):
        self.vendedor = User.objects.create_user(username="v1", password="senha-forte-123", role=Role.SALES)
        Customer.objects.create(
            kind=CustomerKind.INDIVIDUAL, legal_name="Ana Torres", document="11144477735",
            preferred_payment_method=PaymentMethod.BOLETO, created_by=self.vendedor,
        )
        Customer.objects.create(
            kind=CustomerKind.COMPANY, legal_name="Bento Comércio", document="11222333000181",
            preferred_payment_method=PaymentMethod.CARD, created_by=self.vendedor,
        )
        self.client.force_authenticate(self.vendedor)

    def test_busca_por_nome(self):
        resposta = self.client.get("/api/v1/customers/?search=Torres")
        self.assertEqual(len(resposta.data["results"]), 1)
        self.assertEqual(resposta.data["results"][0]["legal_name"], "Ana Torres")

    def test_ordena_por_nome_descendente(self):
        resposta = self.client.get("/api/v1/customers/?ordering=-legal_name")
        nomes = [c["legal_name"] for c in resposta.data["results"]]
        self.assertEqual(nomes, sorted(nomes, reverse=True))


class CustomerUpdateTests(APITestCase):
    """A edição é onde o cadastro erra de verdade: criar é uma tela só, mas
    editar mexe em coisa que já está rodando — assinatura ativa, cobrança
    agendada. Errar aqui cobra quem não devia ser cobrado."""

    def setUp(self):
        self.admin = User.objects.create_user(username="admin1", password="senha-forte-123", role=Role.ADMIN)
        self.client.force_authenticate(self.admin)
        self.cliente = Customer.objects.create(
            kind=CustomerKind.INDIVIDUAL, legal_name="Fulano", document="11144477735",
            phone="69992264398", created_by=self.admin, billing_type=BillingType.FIXED,
        )

    def _assinatura(self):
        return self.cliente.subscriptions.order_by("-created_at").first()

    def test_virar_recorrente_sem_valor_devolve_400_nao_500(self):
        resposta = self.client.patch(
            f"/api/v1/customers/{self.cliente.id}/", {"billing_type": BillingType.RECURRING}, format="json"
        )

        self.assertEqual(resposta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("recurring_amount", resposta.data)
        self.assertFalse(self.cliente.subscriptions.exists())

    def test_editar_recorrente_pausado_nao_cria_segunda_assinatura(self):
        self.client.patch(
            f"/api/v1/customers/{self.cliente.id}/",
            {"billing_type": BillingType.RECURRING, "recurring_amount": "250.00",
             "recurring_due_date": "2026-10-10"},
            format="json",
        )
        assinatura = self._assinatura()
        assinatura.status = SubscriptionStatus.PAUSED
        assinatura.save(update_fields=["status"])

        self.client.patch(
            f"/api/v1/customers/{self.cliente.id}/", {"recurring_amount": "300.00"}, format="json"
        )

        self.assertEqual(self.cliente.subscriptions.count(), 1)
        assinatura.refresh_from_db()
        self.assertEqual(str(assinatura.amount), "300.00")
        # Mexer no valor não pode religar a cobrança de quem foi desativado.
        self.assertEqual(assinatura.status, SubscriptionStatus.PAUSED)

    def test_voltar_para_fixo_cancela_a_assinatura(self):
        self.client.patch(
            f"/api/v1/customers/{self.cliente.id}/",
            {"billing_type": BillingType.RECURRING, "recurring_amount": "250.00",
             "recurring_due_date": "2026-10-10"},
            format="json",
        )

        self.client.patch(
            f"/api/v1/customers/{self.cliente.id}/", {"billing_type": BillingType.FIXED}, format="json"
        )

        assinatura = self._assinatura()
        self.assertEqual(assinatura.status, SubscriptionStatus.CANCELLED)

    def test_editar_telefone_de_recorrente_nao_exige_reenviar_valor(self):
        self.client.patch(
            f"/api/v1/customers/{self.cliente.id}/",
            {"billing_type": BillingType.RECURRING, "recurring_amount": "250.00",
             "recurring_due_date": "2026-10-10"},
            format="json",
        )

        resposta = self.client.patch(
            f"/api/v1/customers/{self.cliente.id}/", {"phone": "69992264399"}, format="json"
        )

        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.assertEqual(str(self._assinatura().amount), "250.00")

    def test_cpf_continua_travado_na_edicao(self):
        resposta = self.client.patch(
            f"/api/v1/customers/{self.cliente.id}/", {"document": "52998224725"}, format="json"
        )

        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.cliente.refresh_from_db()
        self.assertEqual(self.cliente.document, "11144477735")

    def test_editar_tipo_de_projeto_cria_projeto_com_valor_ja_existente(self):
        """Definir o tipo de projeto na edição, sem reenviar o valor, cria o
        Projeto usando as cobranças 30/70 que já existem.

        Achado real: cadastrar o cliente com valor mas sem tipo de projeto (o
        valor vira as cobranças 30/70), e só depois escolher o tipo na edição,
        não gerava Projeto nenhum — o frontend não reenvia o valor na edição.
        """
        resposta = self.client.post(
            "/api/v1/customers/",
            {
                "kind": CustomerKind.INDIVIDUAL,
                "legal_name": "Cliente sem tipo ainda",
                "document": "52998224725",
                "billing_type": BillingType.FIXED,
                "fixed_total_amount": "100.00",
            },
            format="json",
        )
        self.assertEqual(resposta.status_code, status.HTTP_201_CREATED)
        cliente_id = resposta.data["id"]
        self.assertFalse(Project.objects.filter(customer_id=cliente_id).exists())

        resposta = self.client.patch(
            f"/api/v1/customers/{cliente_id}/", {"project_type": "SYSTEM"}, format="json"
        )
        self.assertEqual(resposta.status_code, status.HTTP_200_OK)

        projetos = Project.objects.filter(customer_id=cliente_id)
        self.assertEqual(projetos.count(), 1)
        self.assertEqual(projetos[0].project_type, "SYSTEM")
        self.assertEqual(str(projetos[0].amount), "100.00")

    def test_editar_tipo_de_projeto_em_recorrente_usa_valor_da_assinatura(self):
        """Mesmo caminho, pra cliente recorrente: a edição define o tipo de
        projeto sem reenviar valor, e o Projeto nasce com o valor da assinatura."""
        resposta = self.client.post(
            "/api/v1/customers/",
            {
                "kind": CustomerKind.INDIVIDUAL,
                "legal_name": "Recorrente sem tipo",
                "document": "52998224725",
                "billing_type": BillingType.RECURRING,
                "recurring_amount": "250.00",
                "recurring_due_date": "2026-10-10",
            },
            format="json",
        )
        self.assertEqual(resposta.status_code, status.HTTP_201_CREATED)
        cliente_id = resposta.data["id"]
        self.assertFalse(Project.objects.filter(customer_id=cliente_id).exists())

        resposta = self.client.patch(
            f"/api/v1/customers/{cliente_id}/", {"project_type": "WEBSITE"}, format="json"
        )
        self.assertEqual(resposta.status_code, status.HTTP_200_OK)

        projetos = Project.objects.filter(customer_id=cliente_id)
        self.assertEqual(projetos.count(), 1)
        self.assertEqual(projetos[0].project_type, "WEBSITE")
        self.assertEqual(str(projetos[0].amount), "250.00")
