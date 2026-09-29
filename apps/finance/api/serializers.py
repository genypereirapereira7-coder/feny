from rest_framework import serializers

from apps.core.choices import PaymentMethod
from apps.finance import services
from apps.finance.models import (
    Charge,
    ChargeType,
    Commission,
    Expense,
    Payment,
    RecurringExpense,
    RecurringSubscription,
    Revenue,
)
from apps.projects.models import Project


class ChargeSerializer(serializers.ModelSerializer):
    receipt_url = serializers.SerializerMethodField()
    reminders = serializers.SerializerMethodField()

    class Meta:
        model = Charge
        fields = (
            "id", "project", "customer", "charge_type", "percentage", "amount", "due_date",
            "status", "payment_method", "external_provider", "external_id", "payment_link",
            "pix_copy_paste", "paid_at", "receipt_url", "reminders", "created_at", "updated_at",
        )
        read_only_fields = fields

    def get_reminders(self, obj) -> list[dict]:
        """O que o cliente já recebeu sobre esta cobrança. Aparece na tela pra
        dar pra saber disso antes de ligar pra ele."""
        return [
            {"kind": r.get_kind_display(), "sent_at": r.sent_at}
            for r in obj.reminders.all()
        ]

    def get_receipt_url(self, obj) -> str:
        """Link do comprovante do pagamento desta cobrança — vazio enquanto não
        houver pagamento. Absoluto, porque a tela copia ele pro WhatsApp."""
        pagamento = obj.payments.order_by("-paid_at").first()
        if pagamento is None or not pagamento.receipt_token:
            return ""
        pedido = self.context.get("request")
        caminho = f"/comprovante/{pagamento.receipt_token}/"
        return pedido.build_absolute_uri(caminho) if pedido else caminho


class ChargeCreateSerializer(serializers.Serializer):
    """Entrada de `create-initial`/`create-final` — não é a cobrança em si
    (essa é sempre calculada pelo service, nunca informada pelo cliente da
    API); só o projeto e, opcionalmente, o vencimento/forma de pagamento."""

    project = serializers.PrimaryKeyRelatedField(queryset=Project.objects.all())
    due_date = serializers.DateField(required=False)
    payment_method = serializers.ChoiceField(choices=PaymentMethod.choices, required=False)


class SendProjectChargeSerializer(serializers.Serializer):
    """Entrada do botão "enviar cobrança do sinal/saldo" da tela do projeto —
    o valor é sempre calculado pelo service, então só vai o projeto e o tipo."""

    project = serializers.PrimaryKeyRelatedField(queryset=Project.objects.all())
    charge_type = serializers.ChoiceField(choices=[ChargeType.INITIAL, ChargeType.FINAL])


class ConfirmPaymentSerializer(serializers.Serializer):
    external_id = serializers.CharField(max_length=100)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    method = serializers.CharField(max_length=20)
    paid_at = serializers.DateTimeField(required=False)
    raw_payload = serializers.JSONField(required=False)


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ("id", "charge", "amount", "external_id", "method", "paid_at", "created_at")
        read_only_fields = fields


class ExpenseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Expense
        fields = (
            "id", "category", "description", "amount", "due_date", "paid_at", "status",
            "document", "created_by", "created_at", "updated_at",
        )
        read_only_fields = ("id", "paid_at", "status", "created_by", "created_at", "updated_at")


class RecurringExpenseSerializer(serializers.ModelSerializer):
    class Meta:
        model = RecurringExpense
        fields = (
            "id", "category", "description", "amount", "due_day", "status",
            "ends_on", "created_by", "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_by", "created_at", "updated_at")

    def validate_due_day(self, valor):
        # 1 a 28: acima disso a despesa sumiria em fevereiro, e "venceu dia 30"
        # numa conta que na prática cai no dia 28 confunde mais do que ajuda.
        if not 1 <= valor <= 28:
            raise serializers.ValidationError("Use um dia entre 1 e 28 — assim ela cai todo mês, inclusive em fevereiro.")
        return valor


class SubscriptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = RecurringSubscription
        fields = (
            "id", "customer", "project", "service_description", "recurrence_type", "amount", "frequency",
            "start_date", "next_billing_date", "status", "external_id", "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "next_billing_date", "status", "external_id", "created_at", "updated_at",
        )

    def create(self, validated_data):
        """Nunca `RecurringSubscription.objects.create()` direto — sempre por
        `services.create_subscription`, que fixa `next_billing_date` a partir
        de `start_date` num único lugar (ARCHITECTURE.md §6.5)."""
        return services.create_subscription(
            validated_data.pop("customer"), self.context["request"].user, **validated_data,
        )

    def update(self, instance, validated_data):
        """Só os campos descritivos são editáveis. `amount`/`frequency`
        mudarem no meio de uma assinatura ativa não é uma edição de campo,
        seria uma decisão de negócio (reajuste) que esta fase não define —
        cancelar e criar de novo é o caminho por enquanto."""
        campos_nao_editaveis = set(validated_data) - {"service_description", "project", "recurrence_type"}
        if campos_nao_editaveis:
            raise serializers.ValidationError(
                {campo: "Não é possível editar este campo de uma assinatura existente." for campo in campos_nao_editaveis}
            )
        return super().update(instance, validated_data)


class RevenueSerializer(serializers.ModelSerializer):
    class Meta:
        model = Revenue
        fields = ("id", "source", "payment", "amount", "description", "received_at", "created_at")
        read_only_fields = fields


class CommissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Commission
        fields = (
            "id", "sales_rep", "project", "payment", "percentage", "amount", "status",
            "created_at", "paid_at",
        )
        read_only_fields = fields
