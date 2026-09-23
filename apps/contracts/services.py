"""Regras do contrato: gerar, enviar e assinar.

A ordem importa e não é acidental. O texto só é congelado no envio, e depois
disso nada nele pode mudar — é isso que faz a assinatura significar alguma
coisa. Um sistema que deixa editar o contrato depois de assinado não tem
contrato, tem rascunho com carimbo.
"""

import hashlib
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.audit.services import record
from apps.contracts.models import Contract, ContractStatus
from apps.contracts.texto import formatar_reais, montar_corpo
from apps.core.exceptions import DomainError
from apps.customers.models import BillingType
from apps.finance.models import SubscriptionStatus


def _proximo_numero() -> str:
    """FENY-2026-0001. Sequencial por ano, pra o número dizer alguma coisa
    quando alguém procurar o contrato daqui a dois anos."""
    ano = timezone.localdate().year
    prefixo = f"FENY-{ano}-"
    ultimo = (
        Contract.objects.filter(number__startswith=prefixo)
        .order_by("-number")
        .values_list("number", flat=True)
        .first()
    )
    proximo = int(ultimo.rsplit("-", 1)[1]) + 1 if ultimo else 1
    return f"{prefixo}{proximo:04d}"


def _condicoes_do_cliente(customer) -> tuple[str, Decimal | None]:
    """Traduz como o cliente paga em uma frase de contrato e no valor total.

    Sai do mesmo lugar que a cobrança usa — cadastro do cliente — pra o
    contrato não dizer uma coisa e o sistema cobrar outra.
    """
    if customer.billing_type == BillingType.RECURRING:
        assinatura = (
            customer.subscriptions.exclude(status=SubscriptionStatus.CANCELLED)
            .order_by("-created_at")
            .first()
        )
        if assinatura is None:
            return ("Mensalidade, conforme proposta comercial.", None)
        return (
            f"Mensalidade de {formatar_reais(assinatura.amount)} por mês, com vencimento todo "
            f"dia {assinatura.next_billing_date.day}, enquanto vigorar este contrato.",
            None,
        )

    cobrancas = list(customer.charges.all())
    if not cobrancas:
        return ("30% (trinta por cento) na assinatura e 70% (setenta por cento) na entrega.", None)
    total = sum((c.amount for c in cobrancas), Decimal("0.00"))
    sinal = next((c.amount for c in cobrancas if c.charge_type == "INITIAL"), None)
    saldo = next((c.amount for c in cobrancas if c.charge_type == "FINAL"), None)
    if sinal is None or saldo is None:
        return ("Conforme proposta comercial.", total)
    frase = (
        f"30% (trinta por cento) na assinatura deste contrato, no valor de {formatar_reais(sinal)}, "
        f"e 70% (setenta por cento) na entrega, no valor de {formatar_reais(saldo)}."
    )
    return (frase, total)


def criar_contrato(customer, actor, *, objeto: str = "", **condicoes) -> Contract:
    """Cria o contrato em rascunho, já preenchido com o que o sistema sabe.

    Nasce como rascunho de propósito: é a janela pra revisar os padrões antes
    de o cliente ver qualquer coisa.
    """
    condicoes_pagamento, total = _condicoes_do_cliente(customer)
    contrato = Contract.objects.create(
        customer=customer,
        number=_proximo_numero(),
        objeto=objeto or (customer.project_notes.strip() or customer.get_project_type_display() or "Desenvolvimento de software sob medida."),
        total_amount=condicoes.pop("total_amount", None) or total,
        condicoes_pagamento=condicoes.pop("condicoes_pagamento", None) or condicoes_pagamento,
        created_by=actor,
        **condicoes,
    )
    # O corpo já é montado no rascunho pra dar o que revisar na tela; ele é
    # remontado no envio, que é quando congela de verdade.
    contrato.body = montar_corpo(contrato)
    contrato.save(update_fields=["body", "updated_at"])
    record(user=actor, action="contract.created", entity=contrato,
           before=None, after={"number": contrato.number})
    return contrato


def atualizar_contrato(contrato: Contract, actor, **campos) -> Contract:
    """Só rascunho pode mudar. Depois de enviado, o texto que o cliente tem na
    mão e o que está no banco precisam ser o mesmo — senão a assinatura não
    prova nada."""
    if contrato.status != ContractStatus.DRAFT:
        raise DomainError("Só um contrato em rascunho pode ser alterado.")
    for campo, valor in campos.items():
        setattr(contrato, campo, valor)
    contrato.body = montar_corpo(contrato)
    contrato.save()
    record(user=actor, action="contract.updated", entity=contrato, before=None, after=campos)
    return contrato


def enviar_para_assinatura(contrato: Contract, actor) -> Contract:
    """Congela o texto e abre o link. Daqui pra frente o contrato é só leitura."""
    if contrato.status == ContractStatus.SIGNED:
        raise DomainError("Este contrato já foi assinado.")
    if contrato.status == ContractStatus.CANCELLED:
        raise DomainError("Este contrato foi cancelado.")

    with transaction.atomic():
        contrato.body = montar_corpo(contrato)
        contrato.status = ContractStatus.SENT
        contrato.sent_at = timezone.now()
        contrato.save(update_fields=["body", "status", "sent_at", "updated_at"])
        record(user=actor, action="contract.sent", entity=contrato,
               before=None, after={"number": contrato.number})
    return contrato


def cancelar(contrato: Contract, actor) -> Contract:
    if contrato.status == ContractStatus.SIGNED:
        raise DomainError("Contrato assinado não pode ser cancelado — faça um distrato.")
    contrato.status = ContractStatus.CANCELLED
    contrato.save(update_fields=["status", "updated_at"])
    record(user=actor, action="contract.cancelled", entity=contrato, before=None, after=None)
    return contrato


def assinar(contrato: Contract, *, nome: str, documento: str, ip: str, user_agent: str) -> Contract:
    """Registra o aceite do cliente.

    Guarda tudo que sustenta a assinatura depois: o hash do texto exato que
    foi lido, quem declarou ser, de onde e quando. Sem transação atômica
    daria pra ter um contrato marcado como assinado sem a prova junto, que é
    pior do que não ter assinatura nenhuma.
    """
    if contrato.status == ContractStatus.SIGNED:
        raise DomainError("Este contrato já foi assinado.")
    if contrato.status != ContractStatus.SENT:
        raise DomainError("Este contrato não está aberto para assinatura.")

    with transaction.atomic():
        contrato.status = ContractStatus.SIGNED
        contrato.signed_at = timezone.now()
        contrato.signer_name = nome.strip()
        contrato.signer_document = documento
        contrato.signer_ip = ip or None
        contrato.signer_user_agent = (user_agent or "")[:400]
        contrato.content_hash = hashlib.sha256(contrato.body.encode("utf-8")).hexdigest()
        contrato.save(update_fields=[
            "status", "signed_at", "signer_name", "signer_document", "signer_ip",
            "signer_user_agent", "content_hash", "updated_at",
        ])
        # Ator nulo de propósito: quem assinou foi o cliente, que não é
        # usuário do sistema. Quem ele diz ser está no `after`.
        record(user=None, action="contract.signed", entity=contrato, before=None,
               after={"signer_name": contrato.signer_name, "signer_document": documento,
                      "ip": str(contrato.signer_ip or ""), "hash": contrato.content_hash})
    return contrato


def avisar_no_whatsapp(contrato: Contract, link: str) -> None:
    """Manda o link de assinatura no WhatsApp do cliente.

    A mensagem diz o que é, de quanto é e o que fazer — quem recebe um link
    seco de número desconhecido não clica, e com razão.
    """
    from apps.whatsapp import client as whatsapp_client

    numero = (contrato.customer.phone or "").strip()
    if not numero:
        raise DomainError("Cliente sem telefone cadastrado — não há pra quem enviar.")

    valor = f" no valor de {formatar_reais(contrato.total_amount)}" if contrato.total_amount else ""
    texto = (
        f"Olá, {contrato.customer.legal_name}! Aqui é a Feny.\n\n"
        f"Seu contrato de prestação de serviços{valor} está pronto para assinatura "
        f"(nº {contrato.number}).\n\n"
        f"É só abrir o link, ler e assinar direto pelo celular — leva menos de um minuto, "
        f"não precisa imprimir nem baixar nada:\n{link}\n\n"
        f"Qualquer dúvida sobre alguma cláusula, é só responder por aqui antes de assinar."
    )
    whatsapp_client.send_text(numero, texto)
