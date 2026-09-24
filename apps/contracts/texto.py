"""O texto do contrato.

Os quatro pontos que o Geny não decidiu — prazo, garantia, inadimplência e
propriedade do código — entram aqui com o padrão de mercado, e cada um é um
campo editável do contrato (ver `models.Contract`), não texto fixo. O que
está escrito abaixo é o que sai quando ninguém mexe em nada.

Os dados da Feny (razão social, CNPJ, endereço) ainda não foram informados:
saem como `[PREENCHER: ...]` de propósito, bem visível, pra ninguém mandar um
contrato pro cliente com lacuna sem perceber.
"""

from decimal import Decimal

from django.conf import settings

from apps.contracts.models import CodeOwnership, Contract


_UNIDADES = ["zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove",
             "dez", "onze", "doze", "treze", "catorze", "quinze", "dezesseis", "dezessete",
             "dezoito", "dezenove"]
_DEZENAS = ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta",
            "oitenta", "noventa"]
_CENTENAS = ["", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos",
             "setecentos", "oitocentos", "novecentos"]


def _extenso(numero: int) -> str:
    """Número por extenso, no formato que contrato usa: "30 (trinta) dias".

    Vai até 999, que cobre com folga prazo, garantia e dias de tolerância —
    nenhum deles chega perto disso. Acima, devolve o próprio número, que é
    melhor do que escrever errado.
    """
    if numero < 0 or numero > 999:
        return str(numero)
    if numero < 20:
        return _UNIDADES[numero]
    if numero < 100:
        dezena, unidade = divmod(numero, 10)
        return _DEZENAS[dezena] + (f" e {_UNIDADES[unidade]}" if unidade else "")
    if numero == 100:
        return "cem"
    centena, resto = divmod(numero, 100)
    return _CENTENAS[centena] + (f" e {_extenso(resto)}" if resto else "")


def _dado_da_feny(nome_da_variavel: str, rotulo: str) -> str:
    valor = getattr(settings, nome_da_variavel, "")
    return valor or f"[PREENCHER: {rotulo}]"


def _formatar_cpf(digitos: str) -> str:
    return f"{digitos[:3]}.{digitos[3:6]}.{digitos[6:9]}-{digitos[9:]}"


def _formatar_cnpj(digitos: str) -> str:
    return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"


def identificacao_da_feny() -> str:
    """Quem é a CONTRATADA no contrato.

    Enquanto a Feny for pessoa física, quem contrata é o Geny com o CPF dele,
    usando "Feny" como nome fantasia — marca não precisa de CNPJ pra aparecer
    no contrato, e o cliente reconhece o nome que ele já conhece. No dia em
    que o CNPJ existir, basta preencher `FENY_CNPJ` e `FENY_RAZAO_SOCIAL`:
    o texto troca sozinho, sem tocar em contrato já assinado (o corpo fica
    congelado em cada um).
    """
    cnpj = getattr(settings, "FENY_CNPJ", "")
    marca = getattr(settings, "FENY_NOME_FANTASIA", "") or "Feny"
    endereco = getattr(settings, "FENY_ENDERECO", "")
    sede = f", com sede em {endereco}" if endereco else ""

    if cnpj:
        razao = _dado_da_feny("FENY_RAZAO_SOCIAL", "razão social da Feny")
        return (
            f"{razao}, inscrita no CNPJ sob o nº {_formatar_cnpj(cnpj)}{sede}, "
            f"doravante denominada CONTRATADA"
        )

    nome = _dado_da_feny("FENY_NOME", "nome completo do responsável")
    cpf = getattr(settings, "FENY_CPF", "")
    documento = _formatar_cpf(cpf) if cpf else "[PREENCHER: CPF do responsável]"
    return (
        f"{nome}, inscrito no CPF sob o nº {documento}, que atua sob o nome "
        f"fantasia {marca}{sede}, doravante denominado CONTRATADA"
    )


def _foro() -> str:
    """Sem comarca informada, o foro é o do domicílio da CONTRATANTE.

    Não é só um padrão pra tapar buraco: cláusula de foro que joga o cliente
    pra longe de casa costuma ser afastada em juízo quando há desequilíbrio
    entre as partes. Este padrão é mais seguro do que um endereço chutado.
    """
    comarca = getattr(settings, "FENY_COMARCA", "")
    return f"da comarca de {comarca}" if comarca else "da comarca do domicílio da CONTRATANTE"


def formatar_reais(valor: "Decimal | None") -> str:
    """R$ 1.350,00 — separador de milhar e vírgula decimal, como se escreve
    em contrato no Brasil."""
    if valor is None:
        return "conforme proposta comercial"
    inteiro, centavos = f"{valor:.2f}".split(".")
    with_dots = f"{int(inteiro):,}".replace(",", ".")
    return f"R$ {with_dots},{centavos}"


def _identificacao_do_cliente(customer) -> str:
    documento = customer.document
    if customer.kind == "INDIVIDUAL" and len(documento) == 11:
        documento = f"{documento[:3]}.{documento[3:6]}.{documento[6:9]}-{documento[9:]}"
        rotulo = "CPF"
    elif len(documento) == 14:
        documento = f"{documento[:2]}.{documento[2:5]}.{documento[5:8]}/{documento[8:12]}-{documento[12:]}"
        rotulo = "CNPJ"
    else:
        rotulo = "documento"
    return f"{customer.legal_name}, inscrito(a) no {rotulo} sob o nº {documento}"


def _propriedade(contract: Contract) -> str:
    if contract.propriedade_codigo == CodeOwnership.CLIENT:
        return (
            "Quitado integralmente o preço, a CONTRATANTE passa a ser titular do código-fonte "
            "desenvolvido sob medida para este projeto, podendo usá-lo, alterá-lo e transferi-lo "
            "livremente. Enquanto houver parcela em aberto, a licença de uso é provisória e "
            "revogável.\n\n"
            "A CONTRATADA conserva a titularidade de bibliotecas, componentes e ferramentas de uso "
            "geral que já existiam antes deste projeto ou que sejam reaproveitáveis em outros, "
            "concedendo à CONTRATANTE licença perpétua, gratuita e irrevogável para usá-los dentro "
            "do sistema entregue. A CONTRATADA pode citar o projeto e exibir imagens do resultado "
            "em seu portfólio, salvo pedido expresso em contrário da CONTRATANTE."
        )
    return (
        "O código-fonte permanece de titularidade da CONTRATADA, que concede à CONTRATANTE licença "
        "de uso não exclusiva e intransferível enquanto vigorar este contrato e estiverem quitadas "
        "as obrigações financeiras."
    )


def montar_corpo(contract: Contract) -> str:
    """Monta o texto final do contrato a partir das condições gravadas nele.

    Devolve texto puro: é ele que vai pro `body`, é dele que sai o hash, e é
    exatamente ele que o cliente lê na tela de assinatura. Guardar o texto já
    montado (e não remontar na hora de exibir) é o que garante que mudar este
    arquivo amanhã não altera um contrato já assinado ontem.
    """
    cliente = _identificacao_do_cliente(contract.customer)
    multa = f"{contract.multa_atraso_percent:.2f}".replace(".", ",").rstrip("0").rstrip(",")
    juros = f"{contract.juros_mes_percent:.2f}".replace(".", ",").rstrip("0").rstrip(",")

    return f"""CONTRATO DE PRESTAÇÃO DE SERVIÇOS DE DESENVOLVIMENTO DE SOFTWARE
Nº {contract.number}

## PARTES

CONTRATADA: {identificacao_da_feny()}.

CONTRATANTE: {cliente}, doravante denominada CONTRATANTE.

As partes acima, de comum acordo, celebram o presente contrato, que se regerá pelas cláusulas seguintes.

## CLÁUSULA 1ª — DO OBJETO

A CONTRATADA prestará à CONTRATANTE os seguintes serviços:

{contract.objeto}

Integram o objeto as funcionalidades descritas acima e apenas elas. Qualquer acréscimo segue a Cláusula 5ª.

## CLÁUSULA 2ª — DO PRAZO

O prazo de entrega é de {contract.prazo_dias} ({_extenso(contract.prazo_dias)}) dias corridos, contados da confirmação do pagamento da primeira parcela.

O prazo fica suspenso enquanto a CONTRATADA aguardar da CONTRATANTE conteúdos, acessos, aprovações ou informações necessários à continuidade do trabalho, voltando a correr quando forem entregues.

## CLÁUSULA 3ª — DO PREÇO E DA FORMA DE PAGAMENTO

O preço total dos serviços é de {formatar_reais(contract.total_amount)}.

Forma de pagamento: {contract.condicoes_pagamento}

Os pagamentos são feitos por link emitido pela CONTRATADA, no qual a CONTRATANTE escolhe entre Pix, cartão ou boleto.

## CLÁUSULA 4ª — DAS OBRIGAÇÕES DA CONTRATANTE

A CONTRATANTE se obriga a fornecer, em tempo hábil, os conteúdos, textos, imagens, acessos e informações necessários à execução dos serviços, bem como a analisar e responder às entregas parciais em até 5 (cinco) dias úteis.

O silêncio por mais de 5 (cinco) dias úteis sobre uma entrega parcial é considerado aprovação, para efeito de continuidade do cronograma.

## CLÁUSULA 5ª — DAS ALTERAÇÕES DE ESCOPO

Pedido de funcionalidade não prevista na Cláusula 1ª será orçado à parte e só será executado após aprovação por escrito da CONTRATANTE, com o consequente ajuste de prazo e preço.

## CLÁUSULA 6ª — DA GARANTIA

A CONTRATADA garante, pelo prazo de {contract.garantia_dias} ({_extenso(contract.garantia_dias)}) dias contados da entrega, a correção sem custo de defeitos que impeçam o funcionamento do que foi contratado.

A garantia não abrange alterações de escopo, novas funcionalidades, problemas causados por terceiros, por alterações feitas pela própria CONTRATANTE ou por falha de serviços externos (hospedagem, provedores de pagamento, APIs de terceiros).

## CLÁUSULA 7ª — DA INADIMPLÊNCIA

O atraso no pagamento sujeita a CONTRATANTE a multa de {multa}% sobre o valor em atraso e juros de {juros}% ao mês, calculados pro rata die.

Decorridos {contract.suspensao_dias} ({_extenso(contract.suspensao_dias)}) dias de atraso, a CONTRATADA poderá suspender a prestação dos serviços e o acesso ao sistema até a regularização, sem que isso configure rescisão nem afaste a cobrança do valor devido.

## CLÁUSULA 8ª — DA PROPRIEDADE DO CÓDIGO

{_propriedade(contract)}

## CLÁUSULA 9ª — DA CONFIDENCIALIDADE

As partes se obrigam a manter sigilo sobre informações de negócio, dados de clientes e documentos técnicos a que tiverem acesso em razão deste contrato, obrigação que subsiste por 2 (dois) anos após o término.

## CLÁUSULA 10ª — DA RESCISÃO

Qualquer das partes pode rescindir este contrato mediante aviso por escrito com 15 (quinze) dias de antecedência.

Rescindido o contrato, são devidos à CONTRATADA os valores correspondentes ao trabalho já executado até a data da rescisão, e a CONTRATADA entregará à CONTRATANTE o que houver sido produzido até então.

## CLÁUSULA 11ª — DA ASSINATURA ELETRÔNICA

As partes reconhecem expressamente, para os fins do art. 10, §2º, da MP 2.200-2/2001 e da Lei 14.063/2020, a validade e a eficácia deste contrato firmado por assinatura eletrônica, dispensada a assinatura manuscrita ou o uso de certificado ICP-Brasil.

A CONTRATANTE declara que a aceitação registrada neste sistema — com data, hora, endereço IP, identificação do dispositivo e código de verificação do documento — é manifestação válida de sua vontade, equiparada à assinatura de próprio punho.

## CLÁUSULA 12ª — DO FORO

Fica eleito o foro {_foro()} para dirimir questões oriundas deste contrato, com renúncia a qualquer outro.

E por estarem de acordo, as partes firmam o presente instrumento por assinatura eletrônica, na forma da Cláusula 11ª."""
