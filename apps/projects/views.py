"""Página pública de aprovação do projeto — o cliente abre o link, confere o
projeto e clica em "aprovar". Renderizada no servidor (como o contrato), pra
funcionar em qualquer celular sem depender de JavaScript."""

from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.clickjacking import xframe_options_deny
from django.views.decorators.http import require_http_methods

from apps.projects import services
from apps.projects.models import Project, ProjectStatus


@xframe_options_deny
@require_http_methods(["GET"])
def ver_aprovacao(request, token):
    projeto = get_object_or_404(Project.objects.select_related("customer"), approval_token=token)
    ja_aprovado = projeto.status != ProjectStatus.AWAITING_CLIENT_ACCEPTANCE
    return render(request, "projects/aprovacao.html", {"projeto": projeto, "ja_aprovado": ja_aprovado})


@xframe_options_deny
@require_http_methods(["POST"])
def aprovar_projeto(request, token):
    projeto = get_object_or_404(Project.objects.select_related("customer"), approval_token=token)
    if projeto.status == ProjectStatus.AWAITING_CLIENT_ACCEPTANCE:
        # `actor=None`: é o cliente aprovando pelo link, não um funcionário no
        # painel. A auditoria registra como ação do sistema (mesmo padrão do
        # webhook do Mercado Pago).
        services.register_client_acceptance(projeto, None)
    return redirect("aprovacao-ver", token=token)
