"""Agregações de leitura pra `GET /api/v1/dashboard/summary/` (ARCHITECTURE.md
§5, §19 Fase 9). Cada seção é uma função própria — cada uma usa `annotate`/
`aggregate` do ORM, nunca soma linha por linha em Python (evita N+1: um
projeto com mil orçamentos não deve custar mil consultas).

O que cada papel vê é decidido aqui, no backend, igual a qualquer outra
autorização da plataforma (§9) — nunca é o frontend que esconde uma seção.
"""

from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone

from apps.customers.models import BillingType, Customer
from apps.finance.models import (
    Charge,
    ChargeStatus,
    Expense,
    RecurringSubscription,
    Revenue,
    SubscriptionStatus,
)
from apps.users.models import Role

_ZERO = Decimal("0.00")


def _inicio_do_mes():
    return timezone.now().date().replace(day=1)


def customers_summary() -> dict:
    inicio_mes = _inicio_do_mes()
    return {
        "total": Customer.objects.count(),
        "new_this_month": Customer.objects.filter(created_at__date__gte=inicio_mes).count(),
        "fixed": Customer.objects.filter(billing_type=BillingType.FIXED).count(),
        "recurring": Customer.objects.filter(billing_type=BillingType.RECURRING).count(),
    }


def finance_summary() -> dict:
    """O que importa no fluxo da Feny: o que há pra receber, o que venceu,
    quanto entra todo mês pelas recorrências — e quanto sobrou.

    "Sobrou" é entrou menos saiu no mês corrente. Sem o lado da despesa, o
    painel mostraria faturamento chamando de resultado, e boa parte desse
    dinheiro já tem dono antes de chegar."""
    hoje = timezone.localdate()

    a_receber = Charge.objects.filter(status__in=(ChargeStatus.PENDING, ChargeStatus.PROCESSING)).aggregate(
        total=Sum("amount"),
    )["total"] or _ZERO

    # Vencida é a pendente com vencimento no passado — calculado na hora, sem
    # depender de nenhuma rotina que vire o status.
    vencidas_agregado = Charge.objects.filter(status=ChargeStatus.PENDING, due_date__lt=hoje).aggregate(
        total=Sum("amount"), quantidade=Count("id"),
    )

    mensal = RecurringSubscription.objects.filter(status=SubscriptionStatus.ACTIVE).aggregate(
        total=Sum("amount"),
    )["total"] or _ZERO

    # Entrou e saiu no mês corrente. É o par que transforma "faturamento" em
    # "lucro": sem a despesa do lado, o painel mostra dinheiro que em boa
    # parte já tem dono (hospedagem, domínio, taxa do Mercado Pago).
    inicio_do_mes = _inicio_do_mes()
    entrou = Revenue.objects.filter(received_at__date__gte=inicio_do_mes).aggregate(
        total=Sum("amount"),
    )["total"] or _ZERO
    saiu = Expense.objects.filter(
        status=Expense.Status.PAID, paid_at__date__gte=inicio_do_mes,
    ).aggregate(total=Sum("amount"))["total"] or _ZERO

    # Despesa já lançada e ainda não paga: é compromisso do mês, não sobra.
    a_pagar = Expense.objects.filter(
        status=Expense.Status.PENDING, due_date__lte=hoje,
    ).aggregate(total=Sum("amount"))["total"] or _ZERO

    return {
        "receivable_pending": str(a_receber),
        "overdue_total": str(vencidas_agregado["total"] or _ZERO),
        "overdue_count": vencidas_agregado["quantidade"],
        "monthly_recurring": str(mensal),
        "month_in": str(entrou),
        "month_out": str(saiu),
        "month_left": str(entrou - saiu),
        "payable_pending": str(a_pagar),
    }


def build_summary(user) -> dict:
    if user.role in (Role.ADMIN, Role.MANAGER, Role.FINANCE):
        return {
            "finance": finance_summary(),
            "customers": customers_summary(),
        }
    if user.role == Role.SALES:
        return {"customers": customers_summary()}
    return {}
