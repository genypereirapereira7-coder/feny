"""Única camada que fala HTTP com o Mercado Pago de verdade
(ARCHITECTURE.md §10: "Nenhuma chamada HTTP ao Mercado Pago fora de
`apps/mercadopago/`"). Não sabe nada de `Charge`/`Payment` — isso é trabalho
de `adapter.py`."""

import requests
from django.conf import settings

from apps.mercadopago.exceptions import MercadoPagoError

_TIMEOUT_SEGUNDOS = 10


def _access_token() -> str:
    token = settings.MERCADOPAGO_ACCESS_TOKEN
    if not token:
        raise MercadoPagoError("MERCADOPAGO_ACCESS_TOKEN não está configurado neste ambiente.")
    return token


def _headers() -> dict:
    return {"Authorization": f"Bearer {_access_token()}", "Content-Type": "application/json"}


def create_preference(
    *, external_reference: str, description: str, amount, payer: dict | None = None,
    back_urls: dict | None = None,
) -> dict:
    """POST /checkout/preferences — devolve o payload cru do Mercado Pago
    (tem `id` da preferência e `init_point`, o link de pagamento)."""
    corpo = {
        "external_reference": external_reference,
        "items": [{"title": description, "quantity": 1, "unit_price": float(amount), "currency_id": "BRL"}],
    }
    if payer:
        # Com o pagador preenchido, o checkout não para pra pedir e-mail —
        # o cliente cai direto na escolha do meio de pagamento. Cada campo a
        # menos no caminho é uma cobrança a mais que se paga na hora.
        corpo["payer"] = payer
    if settings.MERCADOPAGO_NOTIFICATION_URL:
        corpo["notification_url"] = settings.MERCADOPAGO_NOTIFICATION_URL
    if back_urls:
        corpo["back_urls"] = back_urls

    try:
        resposta = requests.post(
            f"{settings.MERCADOPAGO_BASE_URL}/checkout/preferences",
            json=corpo, headers=_headers(), timeout=_TIMEOUT_SEGUNDOS,
        )
    except requests.exceptions.RequestException as exc:
        raise MercadoPagoError(f"Falha de rede ao criar preferência no Mercado Pago: {exc}") from exc

    if not resposta.ok:
        raise MercadoPagoError(f"Mercado Pago recusou a criação da preferência: {resposta.status_code} {resposta.text}")
    return resposta.json()


def create_pix_payment(*, external_reference: str, description: str, amount, payer_email: str) -> dict:
    """POST /v1/payments com `payment_method_id=pix` — devolve o payload cru,
    onde mora o copia-e-cola em
    `point_of_interaction.transaction_data.qr_code`.

    É um endpoint diferente do `/checkout/preferences`: preferência devolve um
    link de checkout, e o que o cliente da Feny precisa receber no WhatsApp é
    o código copia-e-cola pra colar no banco. `X-Idempotency-Key` com o id da
    cobrança evita cobrar duas vezes se a requisição for repetida.
    """
    corpo = {
        "transaction_amount": float(amount),
        "description": description,
        "payment_method_id": "pix",
        "external_reference": external_reference,
        "payer": {"email": payer_email},
    }
    if settings.MERCADOPAGO_NOTIFICATION_URL:
        corpo["notification_url"] = settings.MERCADOPAGO_NOTIFICATION_URL
    cabecalhos = {**_headers(), "X-Idempotency-Key": external_reference}
    try:
        resposta = requests.post(
            f"{settings.MERCADOPAGO_BASE_URL}/v1/payments",
            json=corpo, headers=cabecalhos, timeout=_TIMEOUT_SEGUNDOS,
        )
    except requests.exceptions.RequestException as exc:
        raise MercadoPagoError(f"Falha de rede ao criar Pix no Mercado Pago: {exc}") from exc
    if not resposta.ok:
        raise MercadoPagoError(f"Mercado Pago recusou a criação do Pix: {resposta.status_code} {resposta.text}")
    return resposta.json()


def search_payments(external_reference: str) -> list[dict]:
    """Procura no Mercado Pago os pagamentos de uma cobrança nossa.

    Existe porque webhook não é garantia: ele pode não chegar, chegar fora de
    ordem ou falhar no meio. Depender só do aviso é deixar dinheiro que
    entrou aparecendo como "não pago" — e o cliente sendo cobrado de novo.
    Perguntar direto é a rede de segurança.
    """
    try:
        resposta = requests.get(
            f"{settings.MERCADOPAGO_BASE_URL}/v1/payments/search",
            params={"external_reference": external_reference},
            headers=_headers(), timeout=_TIMEOUT_SEGUNDOS,
        )
    except requests.exceptions.RequestException as exc:
        raise MercadoPagoError(f"Falha de rede ao procurar pagamentos de {external_reference}: {exc}") from exc

    if not resposta.ok:
        raise MercadoPagoError(f"Mercado Pago recusou a busca: {resposta.status_code} {resposta.text}")
    # Corpo pode vir vazio (`null`) ou sem a chave `results`; a camada de cima
    # espera SEMPRE uma lista, então devolve `[]` em vez de `None`/chave ausente.
    dados = resposta.json() or {}
    return dados.get("results") or []


def search_merchant_orders(preference_id: str) -> list[dict]:
    """GET /merchant_orders/search — os pedidos gerados por uma preferência.

    Existe porque `external_reference` não é o caminho mais confiável pra
    achar pagamento de Checkout Pro. Quando o cliente abre o link e paga, o
    Mercado Pago cria um *merchant order* amarrado à preferência, e é ele que
    lista os pagamentos daquele link — inclusive as tentativas recusadas
    antes da que deu certo. Guardamos o id da preferência em
    `Charge.external_id`, então dá pra perguntar direto.
    """
    try:
        resposta = requests.get(
            f"{settings.MERCADOPAGO_BASE_URL}/merchant_orders/search",
            params={"preference_id": preference_id},
            headers=_headers(), timeout=_TIMEOUT_SEGUNDOS,
        )
    except requests.exceptions.RequestException as exc:
        raise MercadoPagoError(
            f"Falha de rede ao procurar pedidos da preferência {preference_id}: {exc}"
        ) from exc

    if not resposta.ok:
        raise MercadoPagoError(
            f"Mercado Pago recusou a busca de pedidos: {resposta.status_code} {resposta.text}"
        )
    # Mesmo cuidado de `search_payments`: `elements` pode vir `null` ou ausente,
    # e a camada de cima faz `for pedido in ...` — `None` aqui quebrava a
    # conferência de pagamentos com `TypeError: 'NoneType' object is not iterable`.
    dados = resposta.json() or {}
    return dados.get("elements") or []


def get_payment(payment_id: str) -> dict:
    """GET /v1/payments/{id} — a única fonte de verdade sobre o status real
    de um pagamento; o webhook nunca confia no que o payload dele mesmo diz."""
    try:
        resposta = requests.get(
            f"{settings.MERCADOPAGO_BASE_URL}/v1/payments/{payment_id}",
            headers=_headers(), timeout=_TIMEOUT_SEGUNDOS,
        )
    except requests.exceptions.RequestException as exc:
        raise MercadoPagoError(f"Falha de rede ao consultar pagamento {payment_id} no Mercado Pago: {exc}") from exc

    if not resposta.ok:
        raise MercadoPagoError(f"Mercado Pago recusou a consulta do pagamento {payment_id}: {resposta.status_code} {resposta.text}")
    return resposta.json()
