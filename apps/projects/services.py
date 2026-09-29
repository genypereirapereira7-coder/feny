"""Ações de domínio do projeto (ARCHITECTURE.md §7.2).

Cada função corresponde a uma transição da máquina de estado. Duas delas —
`confirm_initial_payment` e `confirm_final_payment` — não têm `@action` na
API: a tabela de guardas do §7.2 é explícita que essa transição "só via
ConfirmPayment, disparado pelo webhook do Mercado Pago — nunca por um
funcionário marcando manualmente". Na Fase 5, sem Mercado Pago ainda, quem
chama essas duas é `apps.finance.services.confirm_payment` (a correção
administrativa auditada que o §9 já antecipa) — nunca uma view chamada
diretamente por um `role_required` de funcionário comum.
"""

from django.conf import settings
from django.utils import timezone

from apps.audit.services import record
from apps.core.exceptions import DomainError
from apps.projects.models import Project, ProjectStatus
from apps.quotations.models import Quotation, QuotationStatus
from apps.users.models import Role

_PODE_SER_RESPONSAVEL = (Role.ADMIN, Role.MANAGER, Role.DEVELOPER)


def generate_project_from_quotation(
    quotation: Quotation,
    actor,
    *,
    name: str,
    responsible,
    description: str = "",
    expected_delivery_at=None,
) -> Project:
    """ARCHITECTURE.md §6.4: "Um Project nasce de um Quotation aprovado —
    nunca é criado solto." `quotation` sendo `OneToOneField` já impede duas
    gerações a nível de banco; a checagem de status aqui dá o erro de domínio
    correto (400) em vez de deixar estourar um `IntegrityError` (500)."""
    if quotation.status != QuotationStatus.APPROVED:
        raise DomainError("Só um orçamento aprovado pode gerar um projeto.")
    if hasattr(quotation, "project"):
        raise DomainError("Este orçamento já gerou um projeto.")
    if responsible.role not in _PODE_SER_RESPONSAVEL:
        raise DomainError("O responsável pelo projeto precisa ser admin, gerente ou desenvolvedor.")

    project = Project.objects.create(
        customer=quotation.customer,
        quotation=quotation,
        name=name,
        project_type=quotation.service_type,
        description=description,
        responsible=responsible,
        amount=quotation.amount,
        status=ProjectStatus.APPROVED,
        expected_delivery_at=expected_delivery_at,
    )

    record(
        user=actor, action="project.created", entity=project,
        before=None, after={"status": project.status},
        metadata={"quotation_id": str(quotation.id)},
    )
    return project


def _transicionar(project: Project, actor, *, de, para, acao: str, extra_fields: dict | None = None) -> Project:
    if project.status != de:
        raise DomainError(f"Projeto precisa estar em {de} para esta ação (está em {project.status}).")

    estado_anterior = project.status
    project.status = para
    update_fields = ["status", "updated_at"]
    for campo, valor in (extra_fields or {}).items():
        setattr(project, campo, valor)
        update_fields.append(campo)
    project.save(update_fields=update_fields)

    record(
        user=actor, action=acao, entity=project,
        before={"status": estado_anterior}, after={"status": project.status},
    )
    return project


def request_initial_payment(project: Project, actor) -> Project:
    """Disparado só por `finance.services.create_initial_charge` — nunca
    diretamente por uma view de funcionário."""
    return _transicionar(
        project, actor, de=ProjectStatus.APPROVED, para=ProjectStatus.AWAITING_INITIAL_PAYMENT,
        acao="project.awaiting_initial_payment",
    )


def confirm_initial_payment(project: Project, actor) -> Project:
    """Disparado só por `finance.services.confirm_payment` — ver docstring do módulo."""
    return _transicionar(
        project, actor, de=ProjectStatus.AWAITING_INITIAL_PAYMENT, para=ProjectStatus.INITIAL_PAYMENT_CONFIRMED,
        acao="project.initial_payment_confirmed",
    )


def start_development(project: Project, actor) -> Project:
    return _transicionar(
        project, actor, de=ProjectStatus.INITIAL_PAYMENT_CONFIRMED, para=ProjectStatus.IN_DEVELOPMENT,
        acao="project.development_started",
    )


def complete_development(project: Project, actor) -> Project:
    """§7.2: "Automática ao marcar desenvolvimento concluído" — os dois nós do
    diagrama (`DEVELOPMENT_COMPLETED` e `AWAITING_CLIENT_ACCEPTANCE`) viram um
    único passo aqui; não existe uma ação separada pra sair de
    `DEVELOPMENT_COMPLETED`, então não faria sentido parar nele."""
    return _transicionar(
        project, actor, de=ProjectStatus.IN_DEVELOPMENT, para=ProjectStatus.AWAITING_CLIENT_ACCEPTANCE,
        acao="project.development_completed",
    )


def register_client_acceptance(project: Project, actor) -> Project:
    """§7.2: "Evento explícito de aceite — nunca inferido." Por isso é uma
    ação separada, e não algo que acontece sozinho a partir de outro evento."""
    return _transicionar(
        project, actor, de=ProjectStatus.AWAITING_CLIENT_ACCEPTANCE, para=ProjectStatus.ACCEPTED,
        acao="project.client_accepted",
    )


def url_de_aprovacao(project: Project) -> str:
    """Link público de aprovação. Absoluto, porque o destino é o WhatsApp —
    caminho relativo não serve pra nada fora do navegador."""
    base = (getattr(settings, "SITE_BASE_URL", "") or "").rstrip("/")
    return f"{base}/aprovacao/{project.approval_token}/"


def send_approval_link(project: Project, actor) -> Project:
    """Envia o link de aprovação pro cliente no WhatsApp. O link abre uma
    página pública onde o cliente clica em "aprovar" — e o sistema marca
    `ACCEPTED` sozinho, nunca por alguém digitando no painel."""
    from apps.whatsapp import client as whatsapp_client

    if project.status != ProjectStatus.AWAITING_CLIENT_ACCEPTANCE:
        raise DomainError("O link de aprovação só é enviado na etapa de aceite do cliente.")

    numero = (project.customer.phone or "").strip()
    if not numero:
        raise DomainError("Cliente sem telefone cadastrado — não há pra quem enviar.")

    texto = (
        f"Olá, {project.customer.legal_name}! Seu projeto *{project.name}* está pronto.\n\n"
        f"Pra aprovar, abra este link e clique em \"Aprovar\":\n{url_de_aprovacao(project)}"
    )
    whatsapp_client.send_text(numero, texto)

    project.approval_sent_at = timezone.now()
    project.save(update_fields=["approval_sent_at", "updated_at"])
    record(
        user=actor, action="project.approval_link_sent", entity=project,
        before=None, after={"approval_sent_at": str(project.approval_sent_at)},
    )
    return project


def request_final_payment(project: Project, actor) -> Project:
    """Disparado só por `finance.services.create_final_charge`."""
    return _transicionar(
        project, actor, de=ProjectStatus.ACCEPTED, para=ProjectStatus.AWAITING_FINAL_PAYMENT,
        acao="project.awaiting_final_payment",
    )


def confirm_final_payment(project: Project, actor) -> Project:
    """Disparado só por `finance.services.confirm_payment`."""
    return _transicionar(
        project, actor, de=ProjectStatus.AWAITING_FINAL_PAYMENT, para=ProjectStatus.FINAL_PAYMENT_CONFIRMED,
        acao="project.final_payment_confirmed",
    )


def mark_delivered(project: Project, actor) -> Project:
    return _transicionar(
        project, actor, de=ProjectStatus.FINAL_PAYMENT_CONFIRMED, para=ProjectStatus.DELIVERED,
        acao="project.delivered", extra_fields={"delivered_at": timezone.now()},
    )


def enter_maintenance(project: Project, actor) -> Project:
    return _transicionar(
        project, actor, de=ProjectStatus.DELIVERED, para=ProjectStatus.MAINTENANCE,
        acao="project.entered_maintenance",
    )


# A ordem real do fluxo, do orçamento aprovado até a entrega. É a mesma
# sequência que a tela desenha — mantida aqui, junto das transições, pra não
# existir uma "ordem do backend" e outra "ordem do frontend" divergindo.
#
# `DEVELOPMENT_COMPLETED` fica de fora de propósito: `complete_development`
# pula direto pra `AWAITING_CLIENT_ACCEPTANCE` (§7.2), então é um estado que
# nunca aparece na prática. `MAINTENANCE` também: é o que vem depois do
# fluxo, não um passo dele.
SEQUENCIA = (
    ProjectStatus.APPROVED,
    ProjectStatus.AWAITING_INITIAL_PAYMENT,
    ProjectStatus.INITIAL_PAYMENT_CONFIRMED,
    ProjectStatus.IN_DEVELOPMENT,
    ProjectStatus.AWAITING_CLIENT_ACCEPTANCE,
    ProjectStatus.ACCEPTED,
    ProjectStatus.AWAITING_FINAL_PAYMENT,
    ProjectStatus.FINAL_PAYMENT_CONFIRMED,
    ProjectStatus.DELIVERED,
)


def avancar_etapa(project: Project, actor) -> Project:
    """Empurra o projeto pra próxima etapa do fluxo, na marra.

    Existe porque o fluxo automático depende de eventos que nem sempre
    acontecem: o cliente pagou por fora, o aceite veio por WhatsApp, o
    Mercado Pago não avisou. Sem uma saída manual, o projeto trava numa etapa
    e a tela passa a mentir sobre onde ele está — e um painel em que ninguém
    confia deixa de ser usado.

    Não pula etapa nem inventa caminho: anda exatamente um passo na
    `SEQUENCIA`, registrando na auditoria que foi avanço manual, pra depois
    dar pra distinguir o que o sistema concluiu sozinho do que alguém forçou.
    """
    if project.status == ProjectStatus.MAINTENANCE:
        raise DomainError("Projeto em manutenção já passou por todo o fluxo.")

    try:
        posicao = SEQUENCIA.index(project.status)
    except ValueError:
        # DEVELOPMENT_COMPLETED é o único fora da sequência: trata como se
        # estivesse no passo que ele representa na prática.
        if project.status == ProjectStatus.DEVELOPMENT_COMPLETED:
            posicao = SEQUENCIA.index(ProjectStatus.IN_DEVELOPMENT)
        else:
            raise DomainError(f"Não sei qual é a próxima etapa a partir de {project.status}.") from None

    if posicao >= len(SEQUENCIA) - 1:
        raise DomainError("Projeto já foi entregue — não há próxima etapa.")

    proxima = SEQUENCIA[posicao + 1]
    extras = {"delivered_at": timezone.now()} if proxima == ProjectStatus.DELIVERED else None
    return _transicionar(
        project, actor, de=project.status, para=proxima,
        acao="project.avancado_manualmente", extra_fields=extras,
    )
