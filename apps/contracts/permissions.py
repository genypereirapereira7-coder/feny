"""Quem mexe em contrato — mesma régua do financeiro (ARCHITECTURE.md §9).

Contrato define preço e prazo, então quem pode criar e enviar é quem já podia
cobrar: Admin e Financeiro. Gerente e Vendedor veem, porque precisam saber se
o cliente assinou antes de tocar o projeto pra frente.
"""

from rest_framework.permissions import BasePermission

from apps.users.models import Role

_PODE_GERENCIAR = (Role.ADMIN, Role.FINANCE)
_PODE_VER = (*_PODE_GERENCIAR, Role.MANAGER, Role.SALES)


class ContractPermission(BasePermission):
    def has_permission(self, request, view) -> bool:
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if view.action in ("list", "retrieve"):
            return user.role in _PODE_VER
        return user.role in _PODE_GERENCIAR
