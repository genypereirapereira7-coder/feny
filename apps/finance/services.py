"""Ações de domínio do financeiro (ARCHITECTURE.md §6.5, §8, §9, §10).

`confirm_payment` é a "correção administrativa auditada" que o §9 já prevê
como forma de dar baixa manual num pagamento (`can_confirm_manual_payment`).
Até a Fase 5 era o único caminho possível (sem Mercado Pago ainda); a partir
da Fase 6, `apps.mercadopago.webhooks` também chama esta mesma função — o
service não sabe nem precisa saber se quem chamou foi um humano ou um
webhook, só que alguém confirmou um pagamento (por isso `actor` aceita
`None`: "ação do sistema", já previsto em `AuditLog.user`). `issue_charge` é
a única função daqui que fala com `apps.mercadopago` — nenhuma outra função
deste módulo sabe que Mercado Pago existe. `issue_charge` e `confirm_payment`
também criam uma `Notification` (§11) pra avisar o cliente por WhatsApp —
mas só criam o registro `PENDING`; quem entende WhatsApp e envia de verdade é
`apps.notifications`/`apps.whatsapp`, nunca este módulo. Dinheiro é sempre
`Decimal` (§8.4) — nenhum `float` em nenhuma linha aqui.
"""

import calendar
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from django.conf import settings

from apps.audit.services import record
from apps.core.exceptions import DomainError
from apps.core.formatacao import formatar_reais
from apps.finance.models.payments import gerar_token_de_comprovante
from apps.finance.models import (
    Charge,
    ChargeStatus,
    ChargeType,
    Commission,
    Expense,
    RecurringExpense,
    Payment,
    RecurringSubscription,
    Revenue,
    RevenueSource,
    SubscriptionStatus,
    ChargeReminder,
    ReminderKind,
)
from apps.mercadopago import adapter as mercadopago_adapter
from apps.mercadopago.exceptions import MercadoPagoError
from apps.notifications import services as notifications_services
from apps.notifications.models import NotificationChannel
from apps.projects import services as project_services
from apps.projects.models import Project
from apps.whatsapp import service as whatsapp_service

_DUAS_CASAS = Decimal("0.01")


def _arredondar(valor: Decimal) -> Decimal:
    return valor.quantize(_DUAS_CASAS, rounding=ROUND_HALF_UP)


def create_customer_fixed_charges(customer, total, *, payment_method=None):
    """Cria as duas cobranças do cliente FIXO: sinal 30% e saldo 70%, ligadas
    ao cliente (sem projeto). Cada uma é disparada no WhatsApp por botão
    (`send_charge_whatsapp`). O saldo é `total - sinal` (não 70% recalculado)
    pra não divergir um centavo do total. Nenhum `float` — tudo `Decimal`."""
    total = Decimal(str(total))
    metodo = payment_method or customer.preferred_payment_method
    sinal = _arredondar(total * Decimal("0.30"))
    saldo = _arredondar(total - sinal)
    hoje = timezone.localdate()
    with transaction.atomic():
        inicial = Charge.objects.create(
            customer=customer, charge_type=ChargeType.INITIAL, percentage=Decimal("30.00"),
            amount=sinal, due_date=hoje, payment_method=metodo, status=ChargeStatus.PENDING,
        )
        final = Charge.objects.create(
            customer=customer, charge_type=ChargeType.FINAL, percentage=Decimal("70.00"),
            amount=saldo, due_date=hoje, payment_method=metodo, status=ChargeStatus.PENDING,
        )
    return inicial, final


def _emitir_no_mercadopago(charge) -> dict:
    """Emite a cobrança como link de pagamento do Mercado Pago.

    Um link só, servindo os três meios: o cliente abre e escolhe entre Pix,
    cartão e boleto na hora de pagar.
    """
    # Um link só, com os três meios. Quem decide como pagar é o cliente, na
    # hora — não a Feny, no cadastro. Escolher por ele no cadastro obrigava a
    # adivinhar a preferência de alguém que ainda nem foi cobrado, e travava
    # num meio só quem talvez preferisse outro.
    return mercadopago_adapter.create_charge_preference(charge)


def _link_esta_atualizado(charge) -> bool:
    """O link guardado é do formato que o sistema emite hoje?

    A cobrança guarda o link da primeira emissão. Quando a forma de emitir
    muda, os links antigos continuam lá e cada reenvio repete o caminho
    velho — a correção não alcança o que já existe. Comparar pela forma da
    URL não é elegante, mas é o único sinal guardado, e errar custa só uma
    reemissão a mais.
    """
    return "/checkout/" in (charge.payment_link or "")


def send_charge_whatsapp(charge):
    """Dispara a cobrança no WhatsApp do cliente pela Evolution. Monta a
    mensagem com o valor e, se já houver, o copia-e-cola/link do Mercado Pago.
    Sem telefone não há pra quem mandar — erro de domínio, não 500."""
    from apps.whatsapp import client as whatsapp_client

    numero = (charge.customer.phone or "").strip()
    if not numero:
        raise DomainError("Cliente sem telefone cadastrado — não há pra quem enviar.")

    # Um botão só: emite no Mercado Pago aqui, se for o caso. Sem MP
    # configurado não é erro — manda a cobrança mesmo assim, só sem o link.
    #
    # Reemite quando o link guardado não serve mais: cobrança pendente que
    # ficou com link de checkout enquanto o cliente paga por Pix veio de uma
    # emissão anterior e mandaria o caminho longo de novo. Sem esta checagem,
    # o link errado se perpetua — cada reenvio repete o que já não funcionava.
    if charge.status == ChargeStatus.PENDING and not _link_esta_atualizado(charge):
        try:
            emissao = _emitir_no_mercadopago(charge)
        except MercadoPagoError:
            emissao = None
        if emissao:
            charge.external_id = emissao["external_id"]
            charge.payment_link = emissao.get("payment_link", "")
            charge.pix_copy_paste = emissao.get("pix_copy_paste", "")
            charge.save(update_fields=["external_id", "payment_link", "pix_copy_paste", "updated_at"])

    whatsapp_client.send_text(numero, montar_mensagem_da_cobranca(charge))
    return charge


_MESES = (
    "janeiro", "fevereiro", "mar\u00e7o", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
)


def _descricao_do_projeto(customer) -> str:
    """O que o cliente contratou, em texto curto \u2014 pra mensagem dizer do que \u00e9
    a cobran\u00e7a em vez de s\u00f3 "sinal". Prefere a descri\u00e7\u00e3o escrita \u00e0 m\u00e3o; se n\u00e3o
    houver, usa o tipo de projeto."""
    if customer.project_notes.strip():
        return customer.project_notes.strip()
    if customer.project_type:
        return customer.get_project_type_display().lower()
    return ""


def montar_mensagem_da_cobranca(charge) -> str:
    """Monta o texto que o cliente recebe no WhatsApp.

    A mensagem antiga dizia s\u00f3 "segue a cobran\u00e7a do seu Sinal (30%)" \u2014 quem
    recebe n\u00e3o sabe de que projeto \u00e9, at\u00e9 quando pagar, nem por que est\u00e1 sendo
    cobrado. Aqui cada tipo de cobran\u00e7a explica o pr\u00f3prio motivo, e o valor e o
    vencimento ficam destacados.
    """
    nome = charge.customer.legal_name
    # `formatar_reais`, não troca de ponto por vírgula: a versão manual
    # escrevia "R$ 1350,00" em vez de "R$ 1.350,00" — e valor de milhar sem
    # separador, numa cobrança, é justamente onde o cliente lê errado.
    valor = formatar_reais(charge.amount)
    vencimento = charge.due_date.strftime("%d/%m/%Y")
    projeto = _descricao_do_projeto(charge.customer)
    de_projeto = f" do seu projeto de *{projeto}*" if projeto else " do seu projeto"

    if charge.charge_type == ChargeType.INITIAL:
        motivo = (
            f"Segue a cobran\u00e7a do *sinal (30%)*{de_projeto} \u2014 \u00e9 ela que "
            f"libera o in\u00edcio do desenvolvimento."
        )
        fecho = "Assim que o pagamento for confirmado, j\u00e1 come\u00e7amos a trabalhar."
    elif charge.charge_type == ChargeType.FINAL:
        motivo = (
            f"Chegamos na etapa final{de_projeto}! Segue a cobran\u00e7a do "
            f"*saldo (70%)*, referente \u00e0 entrega."
        )
        fecho = "Confirmado o pagamento, fa\u00e7o a entrega completa e a passagem de acesso."
    elif charge.charge_type == ChargeType.RECURRING:
        from apps.finance.models.recurring import RecurrenceType

        assinatura = charge.recurring_subscription
        referencia = f"{_MESES[charge.due_date.month - 1]}/{charge.due_date.year}"
        # Artigo escolhido pelo tipo, pra n\u00e3o sair "mensalidade da site".
        servico = "do seu servi\u00e7o"
        if assinatura is not None:
            servico = (
                "da *manuten\u00e7\u00e3o*"
                if assinatura.recurrence_type == RecurrenceType.MAINTENANCE
                else "do seu *site/sistema*"
            )
        motivo = f"Segue a mensalidade {servico}, referente a {referencia}."
        fecho = "Obrigado por seguir com a gente!"
    else:
        motivo = f"Segue a cobran\u00e7a de *{charge.get_charge_type_display().lower()}*{de_projeto}."
        fecho = "Qualquer d\u00favida, \u00e9 s\u00f3 chamar."

    # O link vem primeiro: o cliente toca e paga, e na p\u00e1gina escolhe Pix,
    # cart\u00e3o ou boleto. Mandar o copia-e-cola de 150 caracteres no corpo da
    # mensagem obriga a pessoa a selecionar o texto certo no celular.
    if charge.payment_link and charge.pix_copy_paste:
        # Link do Pix: abre no QR Code j\u00e1 pronto, com bot\u00e3o de copiar.
        pagamento = (
            "\U0001F517 *Para pagar por Pix, \u00e9 s\u00f3 tocar no link:*\n"
            f"{charge.payment_link}\n\n"
            "Ele abre direto no QR Code, com bot\u00e3o de copiar o c\u00f3digo."
        )
    elif charge.payment_link:
        pagamento = (
            "\U0001F517 *Para pagar, \u00e9 s\u00f3 tocar no link abaixo:*\n"
            f"{charge.payment_link}\n\n"
            "Na p\u00e1gina voc\u00ea escolhe cart\u00e3o ou boleto."
        )
    elif charge.pix_copy_paste:
        pagamento = (
            "\U0001F4CB *Pix copia e cola* \u2014 \u00e9 s\u00f3 copiar o c\u00f3digo abaixo e colar no seu banco:\n\n"
            f"{charge.pix_copy_paste}"
        )
    else:
        # Sem Mercado Pago configurado n\u00e3o h\u00e1 c\u00f3digo nenhum. Dizer isso \u00e9 melhor
        # do que terminar a mensagem no vazio e o cliente ficar sem saber como pagar.
        pagamento = "Em seguida te envio os dados para pagamento."

    return (
        f"Ol\u00e1, {nome}! \U0001F44B\n"
        f"Aqui \u00e9 a *Feny*.\n\n"
        f"{motivo}\n\n"
        f"\U0001F4B0 *Valor:* {valor}\n"
        f"\U0001F4C5 *Vencimento:* {vencimento}\n\n"
        f"{pagamento}\n\n"
        f"{fecho} Qualquer d\u00favida, \u00e9 s\u00f3 responder por aqui."
    )


def create_initial_charge(project: Project, actor, *, due_date=None, payment_method=None) -> Charge:
    """Cria a cobrança do sinal (30%) e avança o projeto pra
    `AWAITING_INITIAL_PAYMENT` (ARCHITECTURE.md §8.1). A própria transição de
    projeto (`request_initial_payment`) já recusa se o projeto não estiver em
    `APPROVED` — inclusive numa segunda tentativa, o que evita gerar duas
    cobranças iniciais para o mesmo projeto sem precisar de outra checagem."""
    with transaction.atomic():
        project_services.request_initial_payment(project, actor)

        valor = _arredondar(project.amount * Decimal("0.30"))
        charge = Charge.objects.create(
            project=project,
            customer=project.customer,
            charge_type=ChargeType.INITIAL,
            percentage=Decimal("30.00"),
            amount=valor,
            due_date=due_date or timezone.now().date(),
            payment_method=payment_method or project.customer.preferred_payment_method,
        )

        record(
            user=actor, action="charge.created", entity=charge,
            before=None, after={"charge_type": charge.charge_type, "amount": str(charge.amount)},
            metadata={"project_id": str(project.id)},
        )
        return charge


def create_final_charge(project: Project, actor, *, due_date=None, payment_method=None) -> Charge:
    """Cria a cobrança do saldo (70%) e avança o projeto pra
    `AWAITING_FINAL_PAYMENT`. O valor é `amount - já cobrado`, não
    `0.70 * amount` de novo — evita divergência de centavos por
    arredondamento se algum `SCOPE_CHANGE` tiver mexido no total (§8.1)."""
    with transaction.atomic():
        project_services.request_final_payment(project, actor)

        ja_cobrado = sum(
            (c.amount for c in project.charges.exclude(status=ChargeStatus.CANCELLED)),
            Decimal("0.00"),
        )
        valor = _arredondar(project.amount - ja_cobrado)
        if valor <= Decimal("0.00"):
            raise DomainError("Não há saldo restante a cobrar neste projeto.")

        charge = Charge.objects.create(
            project=project,
            customer=project.customer,
            charge_type=ChargeType.FINAL,
            percentage=Decimal("70.00"),
            amount=valor,
            due_date=due_date or timezone.now().date(),
            payment_method=payment_method or project.customer.preferred_payment_method,
        )

        record(
            user=actor, action="charge.created", entity=charge,
            before=None, after={"charge_type": charge.charge_type, "amount": str(charge.amount)},
            metadata={"project_id": str(project.id)},
        )
        return charge


def send_project_charge(project: Project, actor, *, charge_type: str):
    """Cria (se preciso) e envia no WhatsApp a cobrança do sinal ou do saldo.

    O botão da tela do projeto precisa ser idempotente: reabrir a tela e clicar
    de novo não pode gerar uma segunda cobrança do mesmo tipo. Então procura a
    cobrança existente (ignorando cancelada) e só cria se não houver. Devolve
    `(charge, erro_do_envio)` — se o WhatsApp falhar, a cobrança já existe e é
    válida, e quem chamou precisa poder dizer isso em vez de parecer que nada
    aconteceu.
    """
    from apps.whatsapp.exceptions import EvolutionApiError

    if charge_type == ChargeType.INITIAL:
        charge = project.charges.filter(charge_type=ChargeType.INITIAL).exclude(status=ChargeStatus.CANCELLED).first()
        if charge is None:
            charge = create_initial_charge(project, actor)
    elif charge_type == ChargeType.FINAL:
        charge = project.charges.filter(charge_type=ChargeType.FINAL).exclude(status=ChargeStatus.CANCELLED).first()
        if charge is None:
            charge = create_final_charge(project, actor)
    else:
        raise DomainError("Tipo de cobrança inválido pra este fluxo.")

    if charge.status not in (ChargeStatus.PENDING, ChargeStatus.PROCESSING):
        raise DomainError("Esta cobrança já foi paga ou cancelada — não há o que enviar.")

    try:
        send_charge_whatsapp(charge)
    except (DomainError, EvolutionApiError) as exc:
        return charge, str(exc)
    return charge, None


def cancel_charge(charge: Charge, actor) -> Charge:
    if charge.status != ChargeStatus.PENDING:
        raise DomainError("Só uma cobrança pendente pode ser cancelada.")

    estado_anterior = charge.status
    charge.status = ChargeStatus.CANCELLED
    charge.save(update_fields=["status", "updated_at"])

    record(
        user=actor, action="charge.cancelled", entity=charge,
        before={"status": estado_anterior}, after={"status": charge.status},
    )
    return charge


def issue_charge(charge: Charge, actor) -> Charge:
    """Emite a cobrança no Mercado Pago (ARCHITECTURE.md §10): cria a
    preferência de pagamento e grava `external_id`/`payment_link` na `Charge`.

    Separado de `create_initial_charge`/`create_final_charge` de propósito —
    a obrigação financeira já existe e é válida sem isso (é o que a Fase 5
    testou), emitir no Mercado Pago é um passo seguinte, não uma condição
    pra a cobrança existir. Também mantém `MERCADOPAGO_ACCESS_TOKEN` ausente
    (ambiente sem a integração configurada) como um erro de domínio recusado
    aqui, não uma 500 vazando lá de dentro do `client.py`.
    """
    if charge.status != ChargeStatus.PENDING:
        raise DomainError("Só uma cobrança pendente pode ser emitida no Mercado Pago.")
    if charge.external_id:
        raise DomainError("Esta cobrança já foi emitida no Mercado Pago.")

    try:
        preferencia = mercadopago_adapter.create_charge_preference(charge)
    except MercadoPagoError as exc:
        raise DomainError(str(exc)) from exc

    charge.external_id = preferencia["external_id"]
    charge.payment_link = preferencia["payment_link"]
    charge.save(update_fields=["external_id", "payment_link", "updated_at"])

    record(
        user=actor, action="charge.issued", entity=charge,
        before=None, after={"external_id": charge.external_id},
    )

    # A mesma mensagem do botão "Enviar cobrança", e não um resumo à parte.
    # O texto antigo saía como "o link para pagamento do seu Mensalidade
    # (R$ 250.00)" — concordância errada e valor em formato de banco de dados,
    # numa mensagem que o cliente recebia todo mês sem ninguém revisar.
    notifications_services.notify(
        channel=NotificationChannel.WHATSAPP, recipient=charge.customer.phone,
        template="cobranca.detalhada",
        context={
            "texto": montar_mensagem_da_cobranca(charge),
        },
    )
    return charge


def _proximo_numero_de_comprovante(momento) -> str:
    """2026-0001. Sequencial por ano, que é como comprovante se numera e como
    alguém procura depois ("o comprovante de 2026")."""
    ano = timezone.localtime(momento).year if momento else timezone.localdate().year
    prefixo = f"{ano}-"
    ultimo = (
        Payment.objects.filter(receipt_number__startswith=prefixo)
        .order_by("-receipt_number")
        .values_list("receipt_number", flat=True)
        .first()
    )
    proximo = int(ultimo.split("-", 1)[1]) + 1 if ultimo else 1
    return f"{prefixo}{proximo:04d}"


def url_do_comprovante(payment: Payment) -> str:
    """Link público do comprovante. Absoluto, porque o destino dele é o WhatsApp —
    caminho relativo não serve pra nada fora do navegador."""
    if not payment.receipt_token:
        return ""
    base = (getattr(settings, "SITE_BASE_URL", "") or "").rstrip("/")
    return f"{base}/comprovante/{payment.receipt_token}/"


def reenviar_comprovante(payment: Payment) -> None:
    """Manda o comprovante de novo. Existe porque mensagem de WhatsApp se perde:
    o cliente apagou a conversa, trocou de celular, ou simplesmente não
    achou. Sem isto, a saída seria procurar o pagamento no Mercado Pago e
    mandar print."""
    from apps.whatsapp import client as whatsapp_client

    numero = (payment.charge.customer.phone or "").strip()
    if not numero:
        raise DomainError("Cliente sem telefone cadastrado — não há pra quem enviar.")

    texto = (
        f"Olá, {payment.charge.customer.legal_name}! Segue o comprovante do seu pagamento de "
        f"{formatar_reais(payment.amount)} (comprovante nº {payment.receipt_number}).\n\n"
        f"{url_do_comprovante(payment)}"
    )
    whatsapp_client.send_text(numero, texto)


def confirm_payment(
    charge: Charge, actor, *, external_id: str, amount: Decimal, method: str, paid_at=None, raw_payload=None
) -> Charge:
    """"ConfirmPayment" (§7.2, §8.3). Na Fase 6 isto passa a ser chamado pelo
    processador de webhook do Mercado Pago; por enquanto é uma ação
    administrativa auditada — a permissão de API restringe quem chega aqui
    (ver `apps/finance/permissions.py`), não este service.

    Idempotência (§8.3.1-2): se já existe um `Payment` com este `external_id`,
    o evento já foi processado — encerra sem reprocessar, sem tratar isso
    como erro."""
    pagamento_existente = Payment.objects.filter(external_id=external_id).first()
    if pagamento_existente is not None:
        return charge

    if charge.status not in (ChargeStatus.PENDING, ChargeStatus.PROCESSING):
        raise DomainError("Só uma cobrança pendente ou em processamento pode ser confirmada como paga.")

    momento_pagamento = paid_at or timezone.now()

    with transaction.atomic():
        payment = Payment.objects.create(
            charge=charge, amount=amount, external_id=external_id, method=method,
            paid_at=momento_pagamento, raw_payload=raw_payload or {},
            receipt_number=_proximo_numero_de_comprovante(momento_pagamento),
            receipt_token=gerar_token_de_comprovante(),
        )

        charge.status = ChargeStatus.PAID
        charge.paid_at = momento_pagamento
        charge.save(update_fields=["status", "paid_at", "updated_at"])

        Revenue.objects.create(
            source=RevenueSource.PROJECT if charge.project_id else RevenueSource.OTHER,
            payment=payment, amount=payment.amount, received_at=momento_pagamento,
        )

        record(
            user=actor, action="payment.confirmed", entity=payment,
            before=None, after={"amount": str(payment.amount), "method": payment.method},
            metadata={"charge_id": str(charge.id)},
        )

        aviso = notifications_services.notify(
            channel=NotificationChannel.WHATSAPP, recipient=charge.customer.phone, template="payment.received",
            context={
                "customer_name": charge.customer.legal_name,
                "payment_amount": formatar_reais(payment.amount),
                "receipt_number": payment.receipt_number,
                "receipt_url": url_do_comprovante(payment),
            },
        )
        if aviso is not None:
            # O comprovante sai JÁ, na confirmação — o cliente acabou de pagar e
            # não deve esperar a próxima rodada do cron. `on_commit` garante que
            # o envio só dispara depois de a transação commitar (pagamento
            # gravado); se o WhatsApp falhar, a notificação fica PENDING/FAILED
            # e o `dispatch_notifications` reprocessa depois.
            transaction.on_commit(lambda: notifications_services.dispatch_now(aviso))

        if charge.project_id:
            if charge.charge_type == ChargeType.INITIAL:
                project_services.confirm_initial_payment(charge.project, actor)
            elif charge.charge_type == ChargeType.FINAL:
                project_services.confirm_final_payment(charge.project, actor)
                # Saldo (70%) pago: o projeto já vai direto pra "Entregue" — não
                # fica parado em "pagamento final confirmado" esperando alguém
                # marcar a entrega na mão. O `delivered_at` é gravado aqui mesmo.
                project_services.mark_delivered(charge.project, actor)

            _generate_commission(payment, actor)

    return charge


def _generate_commission(payment: Payment, actor) -> Commission:
    """§8.2: 10% sobre o que foi **recebido**, gerada só depois do `Payment`
    existir — nunca antes, nunca sobre valor contratado."""
    project = payment.charge.project
    sales_rep = project.quotation.sales_rep

    commission = Commission.objects.create(
        sales_rep=sales_rep, project=project, payment=payment,
        percentage=Decimal("10.00"), amount=_arredondar(payment.amount * Decimal("0.10")),
    )

    record(
        user=actor, action="commission.generated", entity=commission,
        before=None, after={"amount": str(commission.amount), "status": commission.status},
    )
    return commission


def pay_commission(commission: Commission, actor) -> Commission:
    if commission.status != Commission.Status.PENDING:
        raise DomainError("Só uma comissão pendente pode ser marcada como paga.")

    commission.status = Commission.Status.PAID
    commission.paid_at = timezone.now()
    commission.save(update_fields=["status", "paid_at", "updated_at"])

    record(
        user=actor, action="commission.paid", entity=commission,
        before={"status": Commission.Status.PENDING}, after={"status": commission.status},
    )
    return commission


def pay_expense(expense: Expense, actor) -> Expense:
    if expense.status != Expense.Status.PENDING:
        raise DomainError("Só uma despesa pendente pode ser marcada como paga.")

    expense.status = Expense.Status.PAID
    expense.paid_at = timezone.now()
    expense.save(update_fields=["status", "paid_at", "updated_at"])

    record(
        user=actor, action="expense.paid", entity=expense,
        before={"status": Expense.Status.PENDING}, after={"status": expense.status},
    )
    return expense


def cancel_expense(expense: Expense, actor) -> Expense:
    if expense.status != Expense.Status.PENDING:
        raise DomainError("Só uma despesa pendente pode ser cancelada.")

    expense.status = Expense.Status.CANCELLED
    expense.save(update_fields=["status", "updated_at"])

    record(
        user=actor, action="expense.cancelled", entity=expense,
        before={"status": Expense.Status.PENDING}, after={"status": expense.status},
    )
    return expense


def _somar_um_mes(data: date) -> date:
    """Só `MONTHLY` existe em `SubscriptionFrequency` por enquanto (§6.5) —
    sem lib nova só pra isso. Trata o caso de dia 29-31 num mês mais curto
    (dia 31 + 1 mês em fevereiro vira o último dia de fevereiro, não estoura)."""
    mes, ano = (data.month % 12) + 1, data.year + (data.month // 12)
    ultimo_dia = calendar.monthrange(ano, mes)[1]
    return data.replace(year=ano, month=mes, day=min(data.day, ultimo_dia))


def create_subscription(
    customer, actor, *, service_description: str, amount: Decimal, start_date: date, project=None,
    recurrence_type=None,
) -> RecurringSubscription:
    """Só registra o contrato (ARCHITECTURE.md §6.5) — não gera nenhuma
    `Charge` aqui. Quem cobra é sempre `generate_recurring_charges`, pra não
    ter duas rotas que criam `Charge RECURRING` de jeitos diferentes."""
    extras = {"recurrence_type": recurrence_type} if recurrence_type else {}
    subscription = RecurringSubscription.objects.create(
        customer=customer, project=project, service_description=service_description,
        amount=amount, start_date=start_date, next_billing_date=start_date, **extras,
    )
    record(
        user=actor, action="subscription.created", entity=subscription,
        before=None, after={"status": subscription.status, "amount": str(subscription.amount)},
    )
    return subscription


def pause_subscription(subscription: RecurringSubscription, actor) -> RecurringSubscription:
    if subscription.status != SubscriptionStatus.ACTIVE:
        raise DomainError("Só uma assinatura ativa pode ser pausada.")
    return _transicionar_assinatura(subscription, actor, SubscriptionStatus.PAUSED, "subscription.paused")


def resume_subscription(subscription: RecurringSubscription, actor) -> RecurringSubscription:
    if subscription.status != SubscriptionStatus.PAUSED:
        raise DomainError("Só uma assinatura pausada pode ser retomada.")
    return _transicionar_assinatura(subscription, actor, SubscriptionStatus.ACTIVE, "subscription.resumed")


def cancel_subscription(subscription: RecurringSubscription, actor) -> RecurringSubscription:
    if subscription.status == SubscriptionStatus.CANCELLED:
        raise DomainError("Esta assinatura já está cancelada.")
    return _transicionar_assinatura(subscription, actor, SubscriptionStatus.CANCELLED, "subscription.cancelled")


def _transicionar_assinatura(subscription, actor, novo_status, acao) -> RecurringSubscription:
    estado_anterior = subscription.status
    subscription.status = novo_status
    subscription.save(update_fields=["status", "updated_at"])
    record(
        user=actor, action=acao, entity=subscription,
        before={"status": estado_anterior}, after={"status": subscription.status},
    )
    return subscription


def _cobranca_da_assinatura(subscription, actor=None) -> Charge:
    """Cria a `Charge RECURRING` de uma assinatura e avança o ciclo. Usada
    tanto pelo cron (`generate_recurring_charges`) quanto pelo botão "cobrar
    agora" — uma rota só criando cobrança recorrente, nunca duas."""
    with transaction.atomic():
        charge = Charge.objects.create(
            project=subscription.project,
            recurring_subscription=subscription,
            customer=subscription.customer,
            charge_type=ChargeType.RECURRING,
            amount=subscription.amount,
            due_date=subscription.next_billing_date,
            payment_method=subscription.customer.preferred_payment_method,
        )
        record(
            user=actor, action="charge.created", entity=charge,
            before=None, after={"charge_type": charge.charge_type, "amount": str(charge.amount)},
            metadata={"subscription_id": str(subscription.id)},
        )
        subscription.next_billing_date = _somar_um_mes(subscription.next_billing_date)
        subscription.save(update_fields=["next_billing_date", "updated_at"])
    return charge


def charge_subscription_now(subscription, actor=None):
    """Botão "cobrar agora": gera a cobrança da recorrência fora do vencimento
    (antes ou depois) e dispara no WhatsApp. O envio emite o Pix junto, se o
    Mercado Pago estiver configurado.

    Devolve `(charge, erro_do_envio)`: se o WhatsApp falhar, a cobrança **já
    existe e é válida** — falhar o envio não é motivo pra desfazer a cobrança,
    e quem chamou precisa poder dizer isso com clareza em vez de mostrar só um
    erro como se nada tivesse acontecido."""
    from apps.whatsapp.exceptions import EvolutionApiError

    if subscription.status != SubscriptionStatus.ACTIVE:
        raise DomainError("Só uma recorrência ativa pode ser cobrada.")
    charge = _cobranca_da_assinatura(subscription, actor)
    try:
        send_charge_whatsapp(charge)
    except (DomainError, EvolutionApiError) as exc:
        return charge, str(exc)
    return charge, None


def reconciliar_pagamentos(actor=None) -> dict:
    """Pergunta ao Mercado Pago se as cobranças pendentes já foram pagas.

    O webhook é o caminho normal, mas não é garantia: pode não chegar, chegar
    fora de ordem ou falhar. Sem conferência, dinheiro que entrou continua
    aparecendo como "não pago" — e o cliente é cobrado de novo por algo que
    já pagou, que é o pior erro que um sistema de cobrança pode cometer.

    Roda no mesmo agendamento diário e também pelo botão da tela.
    """
    pendentes = Charge.objects.filter(
        status__in=(ChargeStatus.PENDING, ChargeStatus.PROCESSING),
    ).select_related("customer")

    confirmadas = consultadas = 0
    erros: list[str] = []
    for charge in pendentes:
        try:
            pagamentos = mercadopago_adapter.pagamentos_da_cobranca(charge)
        except MercadoPagoError as exc:
            # Engolir esta falha em silêncio faria "o Mercado Pago está fora do
            # ar" parecer idêntico a "ninguém pagou" — e foi exatamente isso
            # que deixou um pagamento sumido sem ninguém conseguir explicar.
            erros.append(str(exc))
            continue
        consultadas += 1

        aprovado = next(
            (p for p in pagamentos if mercadopago_adapter.map_status(p.get("status", "")) == ChargeStatus.PAID),
            None,
        )
        if aprovado is None:
            continue

        aprovado_em = parse_datetime(aprovado.get("date_approved") or "") or timezone.now()
        try:
            confirm_payment(
                charge, actor,
                external_id=str(aprovado["id"]),
                amount=Decimal(str(aprovado.get("transaction_amount", charge.amount))),
                method=aprovado.get("payment_method_id", ""),
                paid_at=aprovado_em,
                raw_payload=aprovado,
            )
        except DomainError:
            # Já confirmada por outro caminho (o webhook chegou no meio):
            # não é erro, é a corrida normal entre as duas rotas.
            continue
        confirmadas += 1

    return {"consultadas": consultadas, "confirmadas": confirmadas, "erros": erros}


# Quantos dias antes do vencimento a cobrança recorrente é criada. Cinco dá
# folga pro lembrete de três dias antes sair com a cobrança já existindo.
ANTECEDENCIA_DA_COBRANCA_EM_DIAS = 5


def generate_recurring_charges(actor=None, reference_date: date | None = None) -> dict:
    """Roda por `manage.py generate_recurring_charges` (cron). Pra cada
    assinatura `ACTIVE` com `next_billing_date <= hoje`: cria a `Charge
    RECURRING`, avança `next_billing_date` um ciclo, e tenta emitir no
    Mercado Pago (§10) — se a emissão falhar (ex.: ambiente sem
    `MERCADOPAGO_ACCESS_TOKEN`), a cobrança continua existindo e válida,
    só sem link automático ainda; não é motivo pra não cobrar."""
    hoje = reference_date or timezone.now().date()
    # A cobrança nasce com antecedência, mas continua vencendo na data do
    # ciclo — o que muda é só quando a linha é criada, não quando vence.
    #
    # Sem isto o lembrete de "3 dias antes" não teria a que se agarrar: a
    # cobrança só existiria no próprio dia do vencimento. E, na prática,
    # mandar o link antes é o que evita o atraso, em vez de correr atrás
    # depois.
    subscriptions = RecurringSubscription.objects.filter(
        status=SubscriptionStatus.ACTIVE,
        next_billing_date__lte=hoje + timedelta(days=ANTECEDENCIA_DA_COBRANCA_EM_DIAS),
    )

    geradas = falhas_emissao = 0
    for subscription in subscriptions:
        charge = _cobranca_da_assinatura(subscription, actor)
        geradas += 1
        try:
            issue_charge(charge, actor)
        except DomainError:
            falhas_emissao += 1

    return {"geradas": geradas, "falhas_emissao": falhas_emissao}


def generate_recurring_expenses(hoje: date | None = None) -> dict:
    """Cria a despesa do mês pra cada despesa fixa ativa.

    Roda no mesmo cron diário das cobranças. Gera quando o dia do vencimento
    chega, e nunca duas vezes no mesmo mês — a checagem é por molde + mês, não
    por "já rodei hoje", porque o cron pode rodar duas vezes no dia (redeploy,
    nova tentativa) e o segundo lançamento estragaria o lucro do mês em
    silêncio, que é o tipo de erro que ninguém percebe até fechar o ano.
    """
    hoje = hoje or timezone.localdate()

    geradas = 0
    for fixa in RecurringExpense.objects.filter(status=RecurringExpense.Status.ACTIVE):
        if fixa.ends_on and fixa.ends_on < hoje:
            continue

        # Mês curto: dia 31 em fevereiro vira o último dia do mês.
        ultimo_dia = calendar.monthrange(hoje.year, hoje.month)[1]
        vencimento = date(hoje.year, hoje.month, min(fixa.due_day, ultimo_dia))
        if vencimento > hoje:
            continue  # ainda não chegou o dia neste mês

        ja_existe = Expense.objects.filter(
            recurring=fixa, due_date__year=vencimento.year, due_date__month=vencimento.month,
        ).exists()
        if ja_existe:
            continue

        Expense.objects.create(
            category=fixa.category, description=fixa.description, amount=fixa.amount,
            due_date=vencimento, status=Expense.Status.PENDING,
            created_by=fixa.created_by, recurring=fixa,
        )
        geradas += 1

    return {"geradas": geradas}


# Quantos dias em relação ao vencimento dispara cada lembrete. Negativo é
# antes. A régua para em 15: robô cobrando pra sempre estraga relação, e
# daquele ponto em diante o caso precisa de gente.
REGUA_DE_LEMBRETES = {
    -3: ReminderKind.ANTES_3,
    0: ReminderKind.NO_DIA,
    3: ReminderKind.ATRASO_3,
    7: ReminderKind.ATRASO_7,
    15: ReminderKind.ATRASO_15,
}

# Cada lembrete tem seu próprio template de mensagem, do gentil ao firme.
_TEMPLATE_POR_LEMBRETE = {
    ReminderKind.ANTES_3: "lembrete.antes",
    ReminderKind.NO_DIA: "lembrete.no_dia",
    ReminderKind.ATRASO_3: "lembrete.atraso_3",
    ReminderKind.ATRASO_7: "lembrete.atraso_7",
    ReminderKind.ATRASO_15: "lembrete.atraso_15",
}


def _contexto_do_lembrete(charge: Charge) -> dict:
    return {
        "customer_name": charge.customer.legal_name,
        "amount": formatar_reais(charge.amount),
        "due_date": charge.due_date.strftime("%d/%m"),
        "payment_link": charge.payment_link or "",
    }


def enviar_lembretes(hoje: date | None = None, *, modo_teste: bool = False) -> dict:
    """Manda o lembrete de vencimento e de atraso das mensalidades.

    Só mensalidade recorrente, por decisão do Geny: o cliente Fixo (30/70) é
    venda nova e conversa aberta, cobrada pessoalmente.

    Roda no cron **depois** de `conferir_pagamentos` — é isso que impede o
    pior erro possível aqui, que é cobrar alguém que já pagou e o sistema
    ainda não sabia.

    `modo_teste` devolve as mensagens sem criar nada e sem mandar nada, pra
    dar pra ler o que sairia antes de sair de verdade.
    """
    hoje = hoje or timezone.localdate()

    pendentes = Charge.objects.filter(
        status=ChargeStatus.PENDING,
        charge_type=ChargeType.RECURRING,
    ).select_related("customer")

    enviados = 0
    previstos = []
    for charge in pendentes:
        if charge.customer.reminders_paused:
            continue

        dias = (hoje - charge.due_date).days
        kind = REGUA_DE_LEMBRETES.get(dias)
        if kind is None:
            continue

        # Idempotência no banco, não aqui: o cron pode rodar duas vezes no
        # mesmo dia, e o cliente receber a mesma cobrança em duplicata é pior
        # do que não receber nenhuma.
        if ChargeReminder.objects.filter(charge=charge, kind=kind).exists():
            continue

        contexto = _contexto_do_lembrete(charge)
        template = _TEMPLATE_POR_LEMBRETE[kind]

        if modo_teste:
            previstos.append({
                "cliente": charge.customer.legal_name,
                "telefone": charge.customer.phone,
                "lembrete": ReminderKind(kind).label,
                "mensagem": whatsapp_service.montar_mensagem(template, contexto),
            })
            continue

        with transaction.atomic():
            ChargeReminder.objects.create(charge=charge, kind=kind)
            notifications_services.notify(
                channel=NotificationChannel.WHATSAPP,
                recipient=charge.customer.phone,
                template=template,
                context=contexto,
            )
        enviados += 1

    return {"enviados": enviados, "previstos": previstos}
