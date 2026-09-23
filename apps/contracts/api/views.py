from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.contracts import services
from apps.contracts.api.serializers import ContractCreateSerializer, ContractSerializer
from apps.contracts.models import Contract
from apps.contracts.permissions import ContractPermission
from apps.customers.models import Customer
from apps.whatsapp.exceptions import EvolutionApiError


class ContractViewSet(
    mixins.RetrieveModelMixin, mixins.ListModelMixin, mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Contract.objects.select_related("customer")
    serializer_class = ContractSerializer
    permission_classes = [ContractPermission]

    def get_queryset(self):
        qs = super().get_queryset()
        cliente = self.request.query_params.get("customer")
        return qs.filter(customer_id=cliente) if cliente else qs

    def perform_update(self, serializer):
        services.atualizar_contrato(
            serializer.instance, self.request.user, **serializer.validated_data
        )

    @action(detail=False, methods=["post"])
    def gerar(self, request):
        entrada = ContractCreateSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        cliente = Customer.objects.get(pk=entrada.validated_data["customer"])
        contrato = services.criar_contrato(
            cliente, request.user, objeto=entrada.validated_data.get("objeto", "")
        )
        return Response(self.get_serializer(contrato).data, status=201)

    @action(detail=True, methods=["post"])
    def enviar(self, request, pk=None):
        """Congela o texto, abre o link e manda no WhatsApp do cliente.

        Falha de WhatsApp não desfaz o envio: o contrato já está aberto pra
        assinatura e o link continua na tela pra ser copiado à mão. Melhor
        isso do que um contrato preso porque a Evolution estava fora do ar.
        """
        contrato = services.enviar_para_assinatura(self.get_object(), request.user)
        dados = self.get_serializer(contrato).data
        try:
            services.avisar_no_whatsapp(contrato, dados["signing_url"])
        except EvolutionApiError as exc:
            return Response({**dados, "aviso_whatsapp": str(exc)})
        return Response({**dados, "aviso_whatsapp": ""})

    @action(detail=True, methods=["post"])
    def cancelar(self, request, pk=None):
        contrato = services.cancelar(self.get_object(), request.user)
        return Response(self.get_serializer(contrato).data)
