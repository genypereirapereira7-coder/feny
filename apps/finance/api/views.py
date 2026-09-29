from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.exceptions import DomainError
from apps.finance import services
from apps.whatsapp.exceptions import EvolutionApiError
from apps.finance.api.serializers import (
    ChargeCreateSerializer,
    ChargeSerializer,
    CommissionSerializer,
    ConfirmPaymentSerializer,
    ExpenseSerializer,
    PaymentSerializer,
    RevenueSerializer,
    SendProjectChargeSerializer,
    SubscriptionSerializer,
    RecurringExpenseSerializer,
)
from apps.finance.models import (
    Charge,
    Commission,
    Expense,
    Payment,
    RecurringExpense,
    RecurringSubscription,
    Revenue,
)
from apps.finance.permissions import (
    ChargePermission,
    CommissionPermission,
    ExpensePermission,
    SubscriptionPermission,
)
from apps.users.models import Role


class ChargeViewSet(mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Sem `create`/`update`/`destroy` genéricos — uma cobrança só nasce por
    `create-initial`/`create-final` (o valor é sempre calculado, nunca
    informado) e só muda de estado por `confirm-payment`/`cancel`."""

    queryset = Charge.objects.select_related("project", "customer")
    serializer_class = ChargeSerializer
    permission_classes = [ChargePermission]

    def get_queryset(self):
        qs = super().get_queryset()
        # `?project=`/`?customer=`/`?status=` — frontend §22/§26/§30.
        for campo in ("project", "customer", "status"):
            valor = self.request.query_params.get(campo)
            if valor:
                qs = qs.filter(**{campo if campo == "status" else f"{campo}_id": valor})
        return qs

    @action(detail=False, methods=["post"], url_path="send-project-charge")
    def send_project_charge(self, request):
        """Botão da tela do projeto: cria (se preciso) e dispara no WhatsApp a
        cobrança do sinal (30%) ou do saldo (70%). Idempotente — não duplica."""
        entrada = SendProjectChargeSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            charge, erro_envio = services.send_project_charge(actor=request.user, **entrada.validated_data)
        except DomainError as exc:
            return Response({"detail": str(exc)}, status=400)
        if erro_envio:
            # A cobrança existe; só o envio falhou. Dizer isso evita o usuário
            # clicar de novo achando que nada aconteceu e gerar duplicata.
            return Response(
                {"detail": f"Cobrança gerada, mas não foi enviada no WhatsApp: {erro_envio}",
                 "charge": ChargeSerializer(charge).data},
                status=200,
            )
        return Response(
            {"detail": "Cobrança enviada no WhatsApp.", "charge": ChargeSerializer(charge).data},
            status=200,
        )

    @action(detail=False, methods=["post"], url_path="create-initial")
    def create_initial(self, request):
        entrada = ChargeCreateSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        charge = services.create_initial_charge(actor=request.user, **entrada.validated_data)
        return Response(ChargeSerializer(charge).data, status=201)

    @action(detail=False, methods=["post"], url_path="create-final")
    def create_final(self, request):
        entrada = ChargeCreateSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        charge = services.create_final_charge(actor=request.user, **entrada.validated_data)
        return Response(ChargeSerializer(charge).data, status=201)

    @action(detail=True, methods=["post"], url_path="confirm-payment")
    def confirm_payment(self, request, pk=None):
        entrada = ConfirmPaymentSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        charge = services.confirm_payment(self.get_object(), request.user, **entrada.validated_data)
        return Response(self.get_serializer(charge).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        charge = services.cancel_charge(self.get_object(), request.user)
        return Response(self.get_serializer(charge).data)

    @action(detail=True, methods=["post"])
    def issue(self, request, pk=None):
        charge = services.issue_charge(self.get_object(), request.user)
        return Response(self.get_serializer(charge).data)

    @action(detail=False, methods=["post"], url_path="conferir-pagamentos")
    def conferir_pagamentos(self, request):
        """Pergunta ao Mercado Pago quais pendências já foram pagas.

        O webhook já faz isso sozinho quando chega. Este botão é pra quando
        ele não chega: o cliente diz que pagou, a tela ainda mostra pendente,
        e alguém precisa resolver agora — sem esperar a conferência da noite.
        """
        resultado = services.reconciliar_pagamentos(request.user)
        return Response({
            "conferidas": resultado["consultadas"],
            "confirmadas": resultado["confirmadas"],
            # A falha vai junto: sem isso "o Mercado Pago recusou a consulta"
            # chegava na tela como "nenhum pagamento novo", e não dava pra
            # saber a diferença entre ninguém ter pago e o sistema não ter
            # conseguido perguntar.
            "erros": resultado["erros"],
        })

    @action(detail=True, methods=["post"], url_path="reenviar-comprovante")
    def reenviar_comprovante(self, request, pk=None):
        """Manda o comprovante de novo no WhatsApp do cliente.

        Existe porque mensagem se perde: o cliente apagou a conversa, trocou
        de celular, ou simplesmente não achou. Sem isto, a saída seria
        procurar o pagamento no Mercado Pago e mandar print.
        """
        charge = self.get_object()
        pagamento = charge.payments.order_by("-paid_at").first()
        if pagamento is None:
            return Response({"detail": "Esta cobrança ainda não tem pagamento registrado."}, status=400)
        try:
            services.reenviar_comprovante(pagamento)
        except (DomainError, EvolutionApiError) as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response({"detail": "Comprovante enviado no WhatsApp."})

    @action(detail=True, methods=["post"], url_path="send-whatsapp")
    def send_whatsapp(self, request, pk=None):
        """Dispara a cobrança no WhatsApp do cliente (botão do fluxo Fixo 30/70
        e também útil no recorrente). Erro de telefone/Evolution vira 400 com
        mensagem, não 500."""
        try:
            services.send_charge_whatsapp(self.get_object())
        except (DomainError, EvolutionApiError) as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response({"detail": "Cobrança enviada no WhatsApp."})


class PaymentViewSet(mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Só leitura — `Payment` nasce exclusivamente dentro de
    `finance.services.confirm_payment`."""

    queryset = Payment.objects.select_related("charge")
    serializer_class = PaymentSerializer
    permission_classes = [ChargePermission]

    def get_queryset(self):
        qs = super().get_queryset()
        charge_id = self.request.query_params.get("charge")
        if charge_id:
            qs = qs.filter(charge_id=charge_id)
        return qs


class RevenueViewSet(mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Só leitura — livro-razão derivado de `finance.services.confirm_payment`,
    nunca um cadastro manual (ver docstring de `Revenue`)."""

    queryset = Revenue.objects.select_related("payment")
    serializer_class = RevenueSerializer
    permission_classes = [ChargePermission]


class ExpenseViewSet(
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    """Sem `destroy` — despesa se cancela (`cancel`), não se apaga."""

    queryset = Expense.objects.select_related("created_by", "document")
    serializer_class = ExpenseSerializer
    permission_classes = [ExpensePermission]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        expense = services.pay_expense(self.get_object(), request.user)
        return Response(self.get_serializer(expense).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        expense = services.cancel_expense(self.get_object(), request.user)
        return Response(self.get_serializer(expense).data)


class RecurringExpenseViewSet(
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.ListModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """O molde da despesa fixa. Diferente de `Expense`, este PODE ser
    apagado: ele não é um lançamento, é uma instrução pro futuro. Apagar
    "hospedagem R$ 30/mês" não apaga nenhuma despesa já lançada — elas ficam
    no histórico, que é o que interessa pro imposto."""

    queryset = RecurringExpense.objects.select_related("created_by")
    serializer_class = RecurringExpenseSerializer
    permission_classes = [ExpensePermission]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class SubscriptionViewSet(
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    """Sem `destroy` — assinatura se cancela (`cancel`), não se apaga."""

    queryset = RecurringSubscription.objects.select_related("customer", "project")
    serializer_class = SubscriptionSerializer
    permission_classes = [SubscriptionPermission]

    @action(detail=True, methods=["post"])
    def pause(self, request, pk=None):
        subscription = services.pause_subscription(self.get_object(), request.user)
        return Response(self.get_serializer(subscription).data)

    @action(detail=True, methods=["post"])
    def resume(self, request, pk=None):
        subscription = services.resume_subscription(self.get_object(), request.user)
        return Response(self.get_serializer(subscription).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        subscription = services.cancel_subscription(self.get_object(), request.user)
        return Response(self.get_serializer(subscription).data)

    @action(detail=True, methods=["post"], url_path="charge-now")
    def charge_now(self, request, pk=None):
        """Cobra a recorrência fora do vencimento (antes ou depois) e dispara
        no WhatsApp na hora. Problema de telefone/Evolution vira 400 com
        mensagem, não 500."""
        try:
            _, erro_envio = services.charge_subscription_now(self.get_object(), request.user)
        except DomainError as exc:
            return Response({"detail": str(exc)}, status=400)
        if erro_envio:
            # A cobrança existe; só o envio falhou. Dizer isso evita o usuário
            # achar que nada aconteceu e clicar de novo, gerando cobrança dupla.
            return Response(
                {"detail": f"Cobrança gerada, mas não foi enviada no WhatsApp: {erro_envio}"},
                status=200,
            )
        return Response({"detail": "Cobrança gerada e enviada no WhatsApp."})


class CommissionViewSet(mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = Commission.objects.select_related("sales_rep", "project")
    serializer_class = CommissionSerializer
    permission_classes = [CommissionPermission]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.user.role == Role.SALES:
            qs = qs.filter(sales_rep=self.request.user)
        return qs

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        commission = services.pay_commission(self.get_object(), request.user)
        return Response(self.get_serializer(commission).data)
