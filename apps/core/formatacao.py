"""Formatação de valor pra leitura humana.

Mora em `core` porque não é regra de nenhum domínio: contrato, comprovante e
mensagem de WhatsApp escrevem o mesmo real do mesmo jeito. Antes isto vivia
em `contracts`, e `finance` teve que importar de lá — uma dependência que não
descrevia relação nenhuma entre os dois domínios, só a falta de um lugar
comum.
"""

from decimal import Decimal


def formatar_reais(valor: Decimal | float | int | None) -> str:
    """R$ 1.350,00 — separador de milhar e vírgula decimal, como se escreve
    em contrato e em comprovante no Brasil."""
    if valor is None:
        return "conforme proposta comercial"
    inteiro, centavos = f"{Decimal(str(valor)):.2f}".split(".")
    com_pontos = f"{int(inteiro):,}".replace(",", ".")
    return f"R$ {com_pontos},{centavos}"
