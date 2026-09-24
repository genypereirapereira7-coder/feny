from django.db.models import Q
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.contracts import services
from apps.contracts.api.serializers import ContractCreateSerializer, ContractSerializer
from apps.contracts.models import Contract, ContractStatus
from apps.contracts.permissions import ContractPermission
from apps.customers.models import Customer
from apps.customers.validators import somente_digitos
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
        parametros = self.request.query_params

        cliente = parametros.get("customer")
        if cliente:
            qs = qs.filter(customer_id=cliente)

        # `?situacao=assinados|pendentes` — a divisão que importa na tela.
        # Cancelado não é "pendente": ninguém vai assinar, e deixá-lo na fila
        # faria a lista de pendências mentir sobre quanto trabalho falta.
        situacao = parametros.get("situacao")
        if situacao == "assinados":
            qs = qs.filter(status=ContractStatus.SIGNED)
        elif situacao == "pendentes":
            qs = qs.filter(status__in=(ContractStatus.DRAFT, ContractStatus.SENT))
        elif situacao == "cancelados":
            qs = qs.filter(status=ContractStatus.CANCELLED)

        busca = (parametros.get("busca") or "").strip()
        if busca:
            # CPF vem digitado de qualquer jeito — "059.548.972-98",
            # "05954897298", ou só um pedaço. O banco guarda só dígitos, então
            # comparar o texto cru nunca acharia nada. Quem digita letra está
            # procurando por nome, e o mesmo campo atende os dois: uma busca
            # só é mais rápida do que escolher em qual campo procurar.
            digitos = somente_digitos(busca)
            if digitos:
                qs = qs.filter(
                    Q(customer__document__contains=digitos) | Q(number__icontains=busca)
                )
            else:
                qs = qs.filter(
                    Q(customer__legal_name__icontains=busca)
                    | Q(signer_name__icontains=busca)
                    | Q(number__icontains=busca)
                )
        return qs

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
