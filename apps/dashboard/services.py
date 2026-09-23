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
from apps.finance.models import Charge, ChargeStatus, RecurringSubscription, SubscriptionStatus
from apps.projects.models import Project, ProjectStatus
from apps.users.models import Role

_ZERO = Decimal("0.00")


def _inicio_do_mes():
    return timezone.now().date().replace(day=1)


def _contagem_por_status(queryset, todos_os_status) -> dict:
    contagens = dict(queryset.values_list("status").annotate(total=Count("id")))
    return {status: contagens.get(status, 0) for status in todos_os_status}


def projects_summary(queryset=None) -> dict:
    qs = queryset if queryset is not None else Project.objects.all()
    return _contagem_por_status(qs, ProjectStatus.values)


def customers_summary() -> dict:
    inicio_mes = _inicio_do_mes()
    return {
        "total": Customer.objects.count(),
        "new_this_month": Customer.objects.filter(created_at__date__gte=inicio_mes).count(),
        "fixed": Customer.objects.filter(billing_type=BillingType.FIXED).count(),
        "recurring": Customer.objects.filter(billing_type=BillingType.RECURRING).count(),
    }


def finance_summary() -> dict:
    """O que importa no fluxo da Feny: o que há pra receber, o que venceu e
    quanto entra todo mês pelas recorrências. Receita/despesa/comissão saíram
    junto com as telas que não são mais usadas."""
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

    return {
        "receivable_pending": str(a_receber),
        "overdue_total": str(vencidas_agregado["total"] or _ZERO),
        "overdue_count": vencidas_agregado["quantidade"],
        "monthly_recurring": str(mensal),
    }


def developer_summary(user) -> dict:
    return {"projects_by_status": projects_summary(Project.objects.filter(responsible=user))}


def build_summary(user) -> dict:
    if user.role in (Role.ADMIN, Role.MANAGER):
        return {
            "projects": projects_summary(),
            "finance": finance_summary(),
            "customers": customers_summary(),
        }
    if user.role == Role.FINANCE:
        return {"finance": finance_summary(), "customers": customers_summary()}
    if user.role == Role.SALES:
        return {"projects": projects_summary(), "customers": customers_summary()}
    if user.role == Role.DEVELOPER:
        return developer_summary(user)
    if user.role == Role.SUPPORT:
        return {"projects": projects_summary()}
    return {}
