"""Única camada que fala HTTP com a Evolution API
(ARCHITECTURE.md §6.9: "Nenhum outro app importa `whatsapp` diretamente").

A Evolution API é open-source e tem builds/versões com contrato de payload
ligeiramente diferente entre si (o endpoint `/message/sendText/{instance}` e
o header `apikey` são estáveis entre versões comuns; o formato exato do corpo
JSON pode variar). `_montar_corpo` é a única função que sabe a forma desse
corpo — se a instância da Feny usar uma variação diferente, o ajuste é uma
linha aqui, não uma mudança em `apps.notifications` ou em quem chama `send()`.
"""

import re

import requests
from django.conf import settings

from apps.whatsapp.exceptions import EvolutionApiError

_TIMEOUT_SEGUNDOS = 10
_DDI_BRASIL = "55"


def _somente_digitos(numero: str) -> str:
    return re.sub(r"\D", "", numero)


def normalizar_numero(numero: str) -> str:
    """Põe o código do país no telefone antes de mandar pra Evolution.

    O cadastro guarda o telefone como a pessoa digitou — "(69) 99226-4398"
    vira 11 dígitos. O WhatsApp exige o número internacional, e sem o `55` na
    frente ele não resolve o destinatário: a mensagem não chega e a Evolution
    **não devolve erro**, o que faz o envio parecer bem-sucedido e some sem
    deixar rastro. Esse silêncio é o que torna a falha difícil de achar.

    - 10 ou 11 dígitos: DDD + número do Brasil, falta o DDI.
    - 12 ou 13 começando com 55: já está internacional.
    - Qualquer outro tamanho: devolve como está — pode ser um número de fora,
      e inventar prefixo seria pior do que deixar passar.
    """
    digitos = _somente_digitos(numero)
    if len(digitos) in (10, 11):
        return _DDI_BRASIL + digitos
    return digitos


def _montar_corpo(numero: str, texto: str) -> dict:
    return {"number": normalizar_numero(numero), "text": texto}


def _configuracao() -> tuple[str, str, str]:
    base_url = settings.EVOLUTION_API_BASE_URL
    api_key = settings.EVOLUTION_API_KEY
    instance = settings.EVOLUTION_API_INSTANCE
    if not (base_url and api_key and instance):
        raise EvolutionApiError("Evolution API não está configurada neste ambiente.")
    return base_url, api_key, instance


def numero_tem_whatsapp(numero: str) -> bool:
    """Pergunta ao WhatsApp, pela Evolution, se o número existe de verdade.

    Validar formato só pega erro de digitação grosseiro: "(69) 99226-4398" é
    um número perfeitamente válido que pode não ter WhatsApp nenhum. Como toda
    a cobrança da Feny sai por WhatsApp, número sem conta é cobrança que nunca
    chega — e antes esse erro só aparecia depois, no silêncio.
    """
    base_url, api_key, instance = _configuracao()
    try:
        resposta = requests.post(
            f"{base_url}/chat/whatsappNumbers/{instance}",
            json={"numbers": [normalizar_numero(numero)]},
            headers={"apikey": api_key, "Content-Type": "application/json"},
            timeout=_TIMEOUT_SEGUNDOS,
        )
    except requests.exceptions.RequestException as exc:
        raise EvolutionApiError(f"Falha de rede ao verificar o número {numero}: {exc}") from exc

    if not resposta.ok:
        raise EvolutionApiError(f"Evolution API recusou a verificação: {resposta.status_code} {resposta.text}")

    dados = resposta.json()
    if not isinstance(dados, list) or not dados:
        return False
    return bool(dados[0].get("exists"))


def send_text(numero: str, texto: str) -> dict:
    base_url, api_key, instance = _configuracao()

    try:
        resposta = requests.post(
            f"{base_url}/message/sendText/{instance}",
            json=_montar_corpo(numero, texto),
            headers={"apikey": api_key, "Content-Type": "application/json"},
            timeout=_TIMEOUT_SEGUNDOS,
        )
    except requests.exceptions.RequestException as exc:
        raise EvolutionApiError(f"Falha de rede ao enviar WhatsApp para {numero}: {exc}") from exc

    if not resposta.ok:
        raise EvolutionApiError(f"Evolution API recusou o envio para {numero}: {resposta.status_code} {resposta.text}")
    return resposta.json()
