from django.db.models import ProtectedError
from rest_framework import filters, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.customers import services as customer_services
from apps.customers.api.serializers import CustomerContactSerializer, CustomerSerializer
from apps.customers.models import Customer, CustomerContact
from apps.customers.permissions import CustomerPermission


class CustomerViewSet(viewsets.ModelViewSet):
    queryset = Customer.objects.select_related("created_by").prefetch_related("contacts")
    serializer_class = CustomerSerializer
    permission_classes = [CustomerPermission]
    # Busca (`?search=`) e ordenação (`?ordering=`) — frontend §19. Filtro
    # nativo do DRF, sem dependência nova; `search` já normaliza acento/caixa
    # via `icontains` do Postgres.
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["legal_name", "document", "email", "phone"]
    ordering_fields = ["legal_name", "created_at"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def destroy(self, request, *args, **kwargs):
        """Apagar cliente com cobrança/projeto ligado estoura `ProtectedError`
        lá no banco e viraria um 500 sem explicação. Aqui vira um 400 que diz
        o que fazer.

        Com `?force=true` a exclusão leva junto cobranças, pagamentos,
        recorrências, projetos e orçamentos do cliente. É a saída pra limpar
        base de teste — a tela só chama isso depois de uma segunda
        confirmação, porque apaga o histórico financeiro junto.
        """
        forcar = str(request.query_params.get("force", "")).lower() in ("1", "true", "sim")
        if forcar:
            apagados = customer_services.excluir_com_vinculos(self.get_object())
            return Response({"detail": "Cliente excluído.", "apagados": apagados}, status=200)

        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response(
                {
                    "detail": (
                        "Este cliente tem cobranças ou projetos ligados a ele e não pode ser apagado. "
                        "Desative a cobrança dele em vez de apagar."
                    ),
                    "pode_forcar": True,
                },
                status=400,
            )


class CustomerContactViewSet(viewsets.ModelViewSet):
    """`/api/v1/customer-contacts/?customer=<id>` — sem router aninhado de
    propósito: um parâmetro de query resolve sem puxar dependência nova."""

    serializer_class = CustomerContactSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = CustomerContact.objects.select_related("customer")
        customer_id = self.request.query_params.get("customer")
        if customer_id:
            qs = qs.filter(customer_id=customer_id)
        return qs
