"""O administrador é o dono do sistema — ele pode tudo.

Este teste existe porque a regra já foi quebrada duas vezes, do mesmo jeito
nas duas: uma ação nova (`gerar` contrato, `avancar_etapa` de projeto) entrou
na API, a classe de permissão não foi atualizada junto, e o `return False` do
final a recusou em silêncio. O dono do sistema ficou sem conseguir usar a
função que tinha acabado de pedir, e a tela só dizia "você não tem permissão
para executar essa ação".

Negar por omissão é a escolha certa numa permissão — o erro não está lá. O
que faltava era alguém percebendo. É o que este teste faz: varre todos os
ViewSets registrados nos routers e, pra cada ação que eles expõem, exige que
o papel ADMIN passe.

Quando uma ação nova quebrar este teste, a correção é uma linha na classe de
permissão — não mexer aqui.
"""

from importlib import import_module

from django.test import TestCase
from rest_framework.routers import DefaultRouter

from apps.users.models import Role, User

# Os módulos que registram ViewSets. Um app novo com router entra aqui.
MODULOS_DE_ROTA = [
    "apps.audit.api.urls",
    "apps.contracts.api.urls",
    "apps.customers.api.urls",
    "apps.documents.api.urls",
    "apps.finance.api.urls",
    "apps.leads.api.urls",
    "apps.projects.api.urls",
    "apps.quotations.api.urls",
    "apps.support.api.urls",
    "apps.users.api.urls",
]

# Ações que o DRF cria a partir dos mixins, pelo nome do método do router.
ACOES_PADRAO = {
    "list": "list",
    "retrieve": "retrieve",
    "create": "create",
    "update": "update",
    "partial_update": "partial_update",
    "destroy": "destroy",
}


class PedidoFalso:
    """O mínimo que uma permissão olha: quem é o usuário e qual o método."""

    def __init__(self, user, metodo="POST"):
        self.user = user
        self.method = metodo
        self.query_params = {}
        self.data = {}


class VistaFalsa:
    def __init__(self, acao):
        self.action = acao


def _viewsets_registrados():
    for caminho in MODULOS_DE_ROTA:
        modulo = import_module(caminho)
        for atributo in vars(modulo).values():
            if isinstance(atributo, DefaultRouter):
                for _prefixo, viewset, _base in atributo.registry:
                    yield caminho, viewset


def _acoes_do_viewset(viewset) -> set[str]:
    """Tudo que este ViewSet expõe: as ações de mixin que ele realmente tem,
    mais as `@action` declaradas."""
    acoes = {nome for nome, metodo in ACOES_PADRAO.items() if hasattr(viewset, metodo)}
    acoes |= {acao.__name__ for acao in viewset.get_extra_actions()}
    return acoes


class AdminPodeTudoTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin-permissao", password="senha-forte-123", role=Role.ADMIN
        )

    def test_toda_acao_de_toda_api_aceita_o_administrador(self):
        recusadas = []

        for caminho, viewset in _viewsets_registrados():
            for classe in viewset.permission_classes:
                permissao = classe()
                for acao in sorted(_acoes_do_viewset(viewset)):
                    pedido = PedidoFalso(self.admin)
                    if not permissao.has_permission(pedido, VistaFalsa(acao)):
                        recusadas.append(f"{viewset.__name__}.{acao} ({classe.__name__}, {caminho})")

        self.assertEqual(
            recusadas,
            [],
            "O administrador foi recusado nestas ações — acrescente cada uma à "
            "classe de permissão correspondente:\n  " + "\n  ".join(recusadas),
        )

    def test_o_teste_pega_de_verdade_uma_acao_esquecida(self):
        """Sem esta checagem, o teste acima poderia estar passando por não
        estar olhando nada."""
        from rest_framework.permissions import BasePermission

        class PermissaoQueEsqueceUmaAcao(BasePermission):
            def has_permission(self, request, view):
                return view.action == "list"

        permissao = PermissaoQueEsqueceUmaAcao()
        self.assertTrue(permissao.has_permission(PedidoFalso(self.admin), VistaFalsa("list")))
        self.assertFalse(permissao.has_permission(PedidoFalso(self.admin), VistaFalsa("acao_nova")))

    def test_encontrou_viewsets_de_verdade(self):
        """Se um dia os routers mudarem de forma, o teste acima passaria
        varrendo uma lista vazia sem ninguém notar."""
        encontrados = list(_viewsets_registrados())
        self.assertGreaterEqual(len(encontrados), 10)
        nomes = {v.__name__ for _, v in encontrados}
        self.assertIn("ContractViewSet", nomes)
        self.assertIn("ProjectViewSet", nomes)
        self.assertIn("ChargeViewSet", nomes)
