from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import BaseModel


class Expense(BaseModel):
    """Despesa da empresa — infra, software, fornecedor, funcionário...
    (ARCHITECTURE.md §6.5)."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pendente"
        PAID = "PAID", "Paga"
        OVERDUE = "OVERDUE", "Vencida"
        CANCELLED = "CANCELLED", "Cancelada"

    category = models.CharField(max_length=100)
    description = models.CharField(max_length=200)
    amount = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    due_date = models.DateField()
    paid_at = models.DateTimeField(null=True, blank=True)
    # `db_index`: dashboard filtra "pago no mês" toda consulta (Fase 10).
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    document = models.ForeignKey(
        "documents.Document", null=True, blank=True, related_name="+", on_delete=models.SET_NULL
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", on_delete=models.PROTECT)
    # De qual despesa fixa este lançamento nasceu. É o que impede gerar a
    # mesma hospedagem duas vezes no mesmo mês quando o cron roda de novo.
    recurring = models.ForeignKey(
        "finance.RecurringExpense", null=True, blank=True, related_name="expenses",
        on_delete=models.SET_NULL,
    )

    class Meta:
        db_table = "finance_expense"
        ordering = ["-due_date"]

    def __str__(self) -> str:
        return f"{self.description} — {self.get_status_display()}"


class RecurringExpense(BaseModel):
    """Despesa que se repete todo mês — hospedagem, domínio, Railway, internet.

    Mesma divisão que a mensalidade do cliente usa (`RecurringSubscription` →
    `Charge`): este modelo só **descreve** a despesa fixa, e quem cria a
    `Expense` de cada mês é `services.generate_recurring_expenses`, chamado
    pelo cron diário. Guardar o molde separado do lançamento é o que permite
    mudar o valor da hospedagem sem reescrever o histórico do que já foi pago.

    Sem isto, as mesmas cinco despesas seriam redigitadas todo mês — e, na
    prática, um mês alguém esquece e o lucro do mês fica errado pra sempre.
    """

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Ativa"
        PAUSED = "PAUSED", "Pausada"

    category = models.CharField(max_length=100)
    description = models.CharField(max_length=200)
    amount = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    # Dia do mês em que vence. Mês que não tem o dia (31 em fevereiro) cai no
    # último dia — quem resolve isso é o service, não este campo.
    due_day = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    # Até quando gerar. Vazio = enquanto estiver ativa.
    ends_on = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", on_delete=models.PROTECT)

    class Meta:
        db_table = "finance_recurring_expense"
        ordering = ["description"]

    def __str__(self) -> str:
        return f"{self.description} — R$ {self.amount}/mês"
