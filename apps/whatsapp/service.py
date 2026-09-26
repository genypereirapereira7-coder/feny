"""Expõe `send(notification)` pro domínio `notifications` — nada mais daqui
é chamado de fora (ARCHITECTURE.md §6.9)."""

from apps.whatsapp import client
from apps.whatsapp.exceptions import EvolutionApiError

# Só os dois gatilhos que `apps.finance` já dispara nesta fase (emissão de
# cobrança e confirmação de pagamento — ARCHITECTURE.md §10). Novos templates
# entram aqui conforme o domínio que os dispara for escrito, não antes.
_TEMPLATES = {
    # Mensagem já montada pelo domínio. Existe porque a cobrança muda de
    # texto conforme o tipo (sinal, saldo, mensalidade de site ou de
    # manutenção) — ramificação que um modelo de formatação não expressa.
    # O texto vem pronto de `finance.services.montar_mensagem_da_cobranca`.
    "cobranca.detalhada": "{texto}",
    "payment.received": (
        "Olá, {customer_name}! Confirmamos o recebimento do seu pagamento de "
        "{payment_amount}. Obrigado!\n\n"
        "Seu comprovante (nº {receipt_number}): {receipt_url}"
    ),

    # --- Régua de cobrança da mensalidade -------------------------------
    # Do gentil ao firme, e para em 15 dias. Três coisas se repetem em todas
    # de propósito: o valor, a data e a saída ("me chama"). Cobrança que não
    # deixa caminho pra conversa vira cliente que some.
    "lembrete.antes": (
        "Olá, {customer_name}! Passando só pra lembrar: sua mensalidade de "
        "{amount} vence dia {due_date}.\n\n"
        "Se quiser adiantar, o link está aqui: {payment_link}"
    ),
    "lembrete.no_dia": (
        "Olá, {customer_name}! Sua mensalidade de {amount} vence hoje.\n\n"
        "Link pra pagar: {payment_link}"
    ),
    "lembrete.atraso_3": (
        "Olá, {customer_name}! A mensalidade de {amount} venceu dia {due_date} "
        "e ainda consta em aberto por aqui.\n\n"
        "O link continua valendo: {payment_link}\n\n"
        "Se você já pagou, pode ignorar esta mensagem."
    ),
    "lembrete.atraso_7": (
        "Olá, {customer_name}! A mensalidade de {amount}, vencida em {due_date}, "
        "está em aberto há uma semana.\n\n"
        "{payment_link}\n\n"
        "Se estiver apertado este mês, me chama aqui que a gente combina um prazo."
    ),
    "lembrete.atraso_15": (
        "Olá, {customer_name}! A mensalidade de {amount} está com 15 dias de "
        "atraso (venceu em {due_date}).\n\n"
        "Conforme a Cláusula 7ª do nosso contrato, o serviço pode ser suspenso "
        "a partir de agora. Pra regularizar: {payment_link}\n\n"
        "Se precisar de prazo, me chama aqui antes — prefiro resolver conversando."
    ),
}


def montar_mensagem(template: str, contexto: dict) -> str:
    """O texto pronto, sem mandar nada.

    Separado do `send` pro modo de teste dos lembretes poder mostrar
    exatamente o que sairia — ler a mensagem antes de ela chegar no cliente
    é a única forma de conferir tom e valor sem cobrar ninguém por engano.
    """
    modelo = _TEMPLATES.get(template)
    if modelo is None:
        raise EvolutionApiError(f"Sem modelo de mensagem cadastrado para o template {template!r}.")
    try:
        return modelo.format(**contexto)
    except KeyError as exc:
        raise EvolutionApiError(f"Contexto incompleto pro template {template!r}: falta {exc}.") from exc


def send(notification) -> None:
    texto = montar_mensagem(notification.template, notification.context)
    client.send_text(notification.recipient, texto)
