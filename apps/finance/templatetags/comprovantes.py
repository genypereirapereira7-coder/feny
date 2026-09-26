"""Filtros do comprovante — formatação, nada de regra de negócio."""

from django import template
from apps.core.formatacao import formatar_reais

register = template.Library()

_FORMAS = {
    "pix": "Pix", "bolbradesco": "Boleto", "credit_card": "Cartão de crédito",
    "debit_card": "Cartão de débito", "account_money": "Saldo Mercado Pago",
    "PIX": "Pix", "BOLETO": "Boleto", "CREDIT_CARD": "Cartão de crédito",
}


@register.filter
def reais(valor):
    return formatar_reais(valor)


@register.filter
def forma_de_pagamento(codigo):
    return _FORMAS.get(codigo or "", codigo or "—")


@register.filter
def rotulo_documento(kind):
    return "CNPJ" if kind == "COMPANY" else "CPF"


@register.filter
def documento(valor):
    digitos = "".join(c for c in (valor or "") if c.isdigit())
    if len(digitos) == 11:
        return f"{digitos[:3]}.{digitos[3:6]}.{digitos[6:9]}-{digitos[9:]}"
    if len(digitos) == 14:
        return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"
    return valor or "—"
