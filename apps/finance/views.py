"""A página do comprovante que o cliente abre.

Renderizada no servidor pelo mesmo motivo do contrato: é um documento, o que
a pessoa lê tem que vir exatamente do que está guardado, e precisa imprimir
em qualquer celular sem depender de JavaScript.
"""

from django.conf import settings
from django.shortcuts import get_object_or_404, render
from django.views.decorators.clickjacking import xframe_options_deny
from django.views.decorators.http import require_http_methods

from apps.finance.models import Payment


@xframe_options_deny
@require_http_methods(["GET"])
def ver_comprovante(request, token: str):
    pagamento = get_object_or_404(
        Payment.objects.select_related("charge__customer"), receipt_token=token
    )
    # Quem emitiu: os mesmos dados que assinam o contrato. Enquanto a Feny
    # for pessoa física, é o CPF do Geny com "Feny" como nome fantasia.
    cnpj = getattr(settings, "FENY_CNPJ", "")
    if cnpj:
        nome = getattr(settings, "FENY_RAZAO_SOCIAL", "") or "Feny"
        documento = f"CNPJ {_pontuar(cnpj)}"
    else:
        nome = getattr(settings, "FENY_NOME_FANTASIA", "") or "Feny"
        documento = f"{getattr(settings, 'FENY_NOME', '')} · CPF {_pontuar(getattr(settings, 'FENY_CPF', ''))}"

    return render(request, "finance/comprovante.html", {
        "p": pagamento,
        "cliente": pagamento.charge.customer,
        "contratada_nome": nome,
        "contratada_documento": documento,
    })


def _pontuar(digitos: str) -> str:
    if len(digitos) == 11:
        return f"{digitos[:3]}.{digitos[3:6]}.{digitos[6:9]}-{digitos[9:]}"
    if len(digitos) == 14:
        return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"
    return digitos
