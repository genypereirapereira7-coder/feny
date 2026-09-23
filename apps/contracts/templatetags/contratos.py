"""Filtros do contrato — formatação, nada de regra de negócio."""

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter
def contrato_formatado(texto: str):
    """Transforma o texto guardado em HTML.

    O corpo do contrato é texto puro de propósito (é dele que sai o hash), e
    a marcação é mínima: linha começando com `## ` é título de cláusula, o
    resto é parágrafo. Tudo passa por `escape` antes — o texto vem do banco,
    mas incluir objeto digitado por alguém sem escapar seria abrir XSS numa
    página pública.
    """
    partes = []
    for bloco in (texto or "").split("\n\n"):
        bloco = bloco.strip()
        if not bloco:
            continue
        if bloco.startswith("## "):
            partes.append(f'<h2 class="clausula">{escape(bloco[3:])}</h2>')
        elif not partes:
            # O primeiro bloco é o cabeçalho do documento.
            linhas = [escape(linha) for linha in bloco.split("\n")]
            partes.append(f'<h1>{linhas[0]}</h1>')
            if len(linhas) > 1:
                partes.append(f'<p class="sub">{" ".join(linhas[1:])}</p>')
        else:
            partes.append("<p>" + escape(bloco).replace("\n", "<br>") + "</p>")
    return mark_safe("\n".join(partes))  # noqa: S308 — cada pedaço já passou por escape


@register.filter
def cpf(valor: str) -> str:
    digitos = "".join(c for c in (valor or "") if c.isdigit())
    if len(digitos) != 11:
        return valor or ""
    return f"{digitos[:3]}.{digitos[3:6]}.{digitos[6:9]}-{digitos[9:]}"
