"""A página que o cliente abre pra assinar.

Renderizada no servidor, não no React, por três motivos: é um documento
jurídico e o que a pessoa lê tem que ser exatamente o que está guardado, sem
JavaScript no meio; imprime direto em qualquer navegador, inclusive celular;
e funciona mesmo pra cliente com internet ruim, que é a realidade de boa
parte de quem recebe essa cobrança.
"""

from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.clickjacking import xframe_options_deny
from django.views.decorators.http import require_http_methods

from apps.contracts import services
from apps.contracts.models import Contract, ContractStatus
from apps.core.exceptions import DomainError
from apps.customers.models import CustomerKind
from apps.customers.validators import somente_digitos, validar_cpf


def _ip_do_cliente(request) -> str:
    """Atrás do proxy do Railway, `REMOTE_ADDR` é o proxy. O IP real é o
    primeiro da cadeia do `X-Forwarded-For`."""
    encaminhado = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if encaminhado:
        return encaminhado.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")


def _buscar(token: str) -> Contract:
    contrato = get_object_or_404(Contract.objects.select_related("customer"), signing_token=token)
    if contrato.status == ContractStatus.DRAFT:
        # Rascunho não existe pro cliente: o link só passa a valer no envio.
        raise Http404
    return contrato


@xframe_options_deny
@require_http_methods(["GET"])
def ver_contrato(request, token: str):
    contrato = _buscar(token)
    return render(request, "contracts/contrato.html", {"contrato": contrato})


@xframe_options_deny
@require_http_methods(["POST"])
def assinar_contrato(request, token: str):
    contrato = _buscar(token)
    nome = (request.POST.get("nome") or "").strip()
    documento = somente_digitos(request.POST.get("documento") or "")
    aceite = request.POST.get("aceite") == "on"

    erro = _validar(contrato, nome, documento, aceite)
    if erro:
        return render(
            request, "contracts/contrato.html",
            {"contrato": contrato, "erro": erro, "nome": nome, "documento": documento},
            status=400,
        )

    try:
        services.assinar(
            contrato, nome=nome, documento=documento,
            ip=_ip_do_cliente(request),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
        )
    except DomainError as exc:
        return render(request, "contracts/contrato.html",
                      {"contrato": contrato, "erro": str(exc)}, status=400)

    # Redirect depois do POST pra recarregar a página não reenviar o formulário.
    return redirect("contrato-ver", token=token)


def _validar(contrato: Contract, nome: str, documento: str, aceite: bool) -> str:
    if len(nome.split()) < 2:
        return "Digite seu nome completo, como está no documento."
    if not validar_cpf(documento):
        return "CPF inválido. Confira os números."
    # Cliente pessoa física: o CPF de quem assina tem que ser o do contrato.
    # É a única checagem de identidade que dá pra fazer sem atrapalhar, e sem
    # ela qualquer pessoa com o link assinaria no lugar dele.
    if contrato.customer.kind == CustomerKind.INDIVIDUAL and documento != contrato.customer.document:
        return "Este CPF não é o do contrato. Quem assina precisa ser o titular."
    if not aceite:
        return "Marque a confirmação de que leu e concorda com o contrato."
    return ""
