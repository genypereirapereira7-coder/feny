from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.exceptions import DomainError
from apps.projects import services
from apps.projects.api.serializers import ProjectSerializer
from apps.projects.models import Project
from apps.projects.permissions import ProjectPermission
from apps.users.models import Role
from apps.whatsapp.exceptions import EvolutionApiError


def _filtrar(qs, params):
    """Filtros de `?query=` pro frontend (spec de frontend §25) — mesmo
    padrão manual do resto do projeto, sem `django-filter`."""
    status = params.get("status")
    if status:
        qs = qs.filter(status=status)
    customer = params.get("customer")
    if customer:
        qs = qs.filter(customer_id=customer)
    responsible = params.get("responsible")
    if responsible:
        qs = qs.filter(responsible_id=responsible)
    tipo = params.get("project_type")
    if tipo:
        qs = qs.filter(project_type=tipo)
    prazo_ate = params.get("expected_delivery_before")
    if prazo_ate:
        qs = qs.filter(expected_delivery_at__lte=prazo_ate)
    return qs


class ProjectViewSet(
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    """Sem `destroy` — ver `apps/projects/permissions.py`.

    As ações abaixo cobrem só as transições de estado disparadas por gente
    (§7.2) — as disparadas por cobrança/pagamento vivem em `apps.finance`."""

    queryset = Project.objects.select_related("customer", "quotation", "responsible")
    serializer_class = ProjectSerializer
    permission_classes = [ProjectPermission]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if user.role == Role.SALES:
            qs = qs.filter(quotation__sales_rep=user)
        elif user.role == Role.DEVELOPER:
            qs = qs.filter(responsible=user)
        return _filtrar(qs, self.request.query_params)

    @action(detail=True, methods=["post"], url_path="start-development")
    def start_development(self, request, pk=None):
        project = services.start_development(self.get_object(), request.user)
        return Response(self.get_serializer(project).data)

    @action(detail=True, methods=["post"], url_path="complete-development")
    def complete_development(self, request, pk=None):
        project = services.complete_development(self.get_object(), request.user)
        return Response(self.get_serializer(project).data)

    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        project = services.register_client_acceptance(self.get_object(), request.user)
        return Response(self.get_serializer(project).data)

    @action(detail=True, methods=["post"], url_path="send-approval-link")
    def send_approval_link(self, request, pk=None):
        """Envia pro WhatsApp do cliente o link público de aprovação. O cliente
        abre, clica em "aprovar" e o projeto vira `ACCEPTED` sozinho."""
        try:
            project = services.send_approval_link(self.get_object(), request.user)
        except DomainError as exc:
            return Response({"detail": str(exc)}, status=400)
        except EvolutionApiError as exc:
            return Response({"detail": f"Link não enviado no WhatsApp: {exc}"}, status=400)
        return Response(self.get_serializer(project).data)

    @action(detail=True, methods=["post"], url_path="avancar-etapa")
    def avancar_etapa(self, request, pk=None):
        """Botão "avançar etapa" da tela do projeto — a saída manual pra
        quando o fluxo automático não tem como saber que a etapa terminou."""
        projeto = services.avancar_etapa(self.get_object(), request.user)
        return Response(self.get_serializer(projeto).data)

    @action(detail=True, methods=["post"], url_path="mark-delivered")
    def mark_delivered(self, request, pk=None):
        project = services.mark_delivered(self.get_object(), request.user)
        return Response(self.get_serializer(project).data)

    @action(detail=True, methods=["post"], url_path="enter-maintenance")
    def enter_maintenance(self, request, pk=None):
        project = services.enter_maintenance(self.get_object(), request.user)
        return Response(self.get_serializer(project).data)
