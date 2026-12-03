"""Traduz `Charge`/`ChargeStatus` internos ↔ formato do Mercado Pago
(ARCHITECTURE.md §6.8, §10). Quem sabe o que é um "Mercado Pago payment_id"
é só aqui — `apps.finance` só enxerga `external_id`/`payment_link` genéricos."""

import hashlib
import hmac

from apps.finance.models import ChargeStatus
from apps.mercadopago import client

# Status reais que a API do Mercado Pago devolve pra um `payment`
# (https://www.mercadopago.com.br/developers — não é lista inventada).
_MAPA_STATUS = {
    "approved": ChargeStatus.PAID,
    "pending": ChargeStatus.PENDING,
    "in_process": ChargeStatus.PROCESSING,
    "authorized": ChargeStatus.PROCESSING,
    "cancelled": ChargeStatus.CANCELLED,
    "refunded": ChargeStatus.FAILED,
    "charged_back": ChargeStatus.FAILED,
    "rejected": ChargeStatus.FAILED,
}


def map_status(mp_status: str) -> ChargeStatus:
    """Nunca copia o status do provedor direto pro domínio (§10) — passa por
    esta tabela, então o domínio preserva a própria semântica mesmo se o
    Mercado Pago adicionar um status novo (cai em `FAILED`, o mais seguro:
    não confirma pagamento por omissão)."""
    return _MAPA_STATUS.get(mp_status, ChargeStatus.FAILED)


def _pagador(customer) -> dict | None:
    """Dados do cliente pra o checkout já vir preenchido. Sem e-mail não há o
    que preencher — devolve `None` e quem chama decide o que fazer."""
    email = (customer.email or "").strip()
    if not email:
        return None
    partes = customer.legal_name.strip().split(" ", 1)
    pagador = {"email": email, "name": partes[0]}
    if len(partes) > 1:
        pagador["surname"] = partes[1]
    return pagador


def create_charge_preference(charge) -> dict:
    """Cria a preferência de pagamento pra uma `Charge` já existente e devolve
    `{"external_id": ..., "payment_link": ...}` — quem persiste isso na
    `Charge` é `apps.finance.services.issue_charge`, não aqui."""
    resposta = client.create_preference(
        external_reference=str(charge.id),
        description=f"{charge.get_charge_type_display()} — {charge.customer.legal_name}",
        amount=charge.amount,
        payer=_pagador(charge.customer),
    )
    return {"external_id": resposta["id"], "payment_link": resposta.get("init_point", "")}


def create_charge_pix(charge) -> dict:
    """Gera o Pix da cobrança e devolve
    `{"external_id", "pix_copy_paste", "payment_link"}`.

    O e-mail do pagador é exigido pelo Mercado Pago; cliente sem e-mail
    cadastrado recebe um endereço derivado do id — bem-formado, só pra a API
    aceitar, já que a cobrança chega pelo WhatsApp e não por e-mail."""
    email = (charge.customer.email or "").strip() or f"cliente-{charge.customer.id}@feny.com.br"
    resposta = client.create_pix_payment(
        external_reference=str(charge.id),
        description=f"{charge.get_charge_type_display()} — {charge.customer.legal_name}",
        amount=charge.amount,
        payer_email=email,
    )
    dados = (resposta.get("point_of_interaction") or {}).get("transaction_data") or {}
    return {
        "external_id": str(resposta["id"]),
        "pix_copy_paste": dados.get("qr_code", ""),
        "payment_link": dados.get("ticket_url", ""),
    }


def verify_signature(*, data_id: str, x_signature: str, x_request_id: str, secret: str) -> bool:
    """Esquema `x-signature` do Mercado Pago: `ts=<epoch>,v1=<hmac-sha256>`
    sobre o manifesto `id:<data_id>;request-id:<x_request_id>;ts:<ts>;`.

    Camada extra, opcional (só roda se `MERCADOPAGO_WEBHOOK_SECRET` estiver
    configurado) — a proteção que não é opcional é `client.get_payment` no
    processador do webhook: mesmo uma assinatura válida nunca é motivo pra
    dar baixa financeira sem confirmar direto na API (§10)."""
    partes = dict(par.split("=", 1) for par in x_signature.split(",") if "=" in par)
    ts, v1 = partes.get("ts"), partes.get("v1")
    if not ts or not v1:
        return False

    manifesto = f"id:{data_id};request-id:{x_request_id};ts:{ts};"
    esperado = hmac.new(secret.encode(), manifesto.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, v1)


def pagamentos_da_cobranca(charge) -> list[dict]:
    """Todos os pagamentos que o Mercado Pago conhece desta cobrança.

    Dois caminhos, porque um só não basta:

    1. busca por `external_reference` — direta, mas o índice de pagamentos do
       Mercado Pago nem sempre devolve pagamento feito por link de checkout;
    2. o *merchant order* da preferência — é o caminho que o próprio Mercado
       Pago documenta pra conciliar Checkout Pro, e `Charge.external_id`
       guarda justamente o id da preferência.

    O segundo só é usado quando o primeiro não achou nada aprovado: assim a
    conta normal continua sendo uma chamada só, e a chamada extra é paga
    apenas por quem precisa dela.
    """
    encontrados = client.search_payments(str(charge.id))
    if any(map_status(p.get("status", "")) == ChargeStatus.PAID for p in encontrados):
        return encontrados

    preferencia = (charge.external_id or "").strip()
    # Id de pagamento é só dígitos; preferência tem o formato
    # "<collector>-<uuid>". Só a segunda serve pra procurar pedido.
    if not preferencia or preferencia.isdigit():
        return encontrados

    ids = []
    # `or []` é defesa extra: mesmo que a camada HTTP devolva `None` (resposta
    # vazia do Mercado Pago), a conferência não pode estourar — sem pagamento
    # novo, segue em frente com o que `search_payments` já encontrou.
    for pedido in client.search_merchant_orders(preferencia) or []:
        # A busca por `preference_id` deveria devolver só pedidos desta
        # preferência, mas não há garantia: um pedido de OUTRA cobrança (mesmo
        # cliente, outro mês) pode vir junto, e ele carrega o pagamento aprovado
        # daquela outra cobrança. Sem este filtro, a conferência marcaria esta
        # cobrança como paga com dinheiro que não é dela — e o comprovante sairia
        # antes de o cliente pagar esta. Só aceita o pedido cujo `preference_id`
        # bate com o `external_id` guardado.
        if (pedido.get("preference_id") or "").strip() != preferencia:
            continue
        for pagamento in pedido.get("payments", []):
            if pagamento.get("id"):
                ids.append(str(pagamento["id"]))
    # O resumo dentro do pedido é enxuto demais (sem `date_approved`), então
    # busca o pagamento inteiro — é dele que sai valor, meio e data.
    return encontrados + [client.get_payment(pid) for pid in ids]
