"""Enums compartilhados por mais de um domínio — evita redefinir o mesmo
`TextChoices` em dois apps (ARCHITECTURE.md §21: uma regra, uma fonte)."""

from django.db import models


class PaymentMethod(models.TextChoices):
    # PIX primeiro: é o padrão da Feny — o "copia e cola" que o Mercado Pago
    # gera e a Evolution manda no WhatsApp do cliente.
    PIX = "PIX", "Pix (copia e cola)"
    BOLETO = "BOLETO", "Boleto"
    CARD = "CARD", "Cartão"


class ProjectType(models.TextChoices):
    """Tipo de serviço (site, sistema, automação...) — compartilhado por
    `customers`, `quotations` e `leads`. Vive aqui, numa fonte só, pra nenhum
    app redefinir a mesma lista (ARCHITECTURE.md §21)."""

    SYSTEM = "SYSTEM", "Sistema"
    AUTOMATION = "AUTOMATION", "Automação"
    WEBSITE = "WEBSITE", "Site"
    PWA = "PWA", "PWA"
    APP = "APP", "Aplicativo"
    SAAS = "SAAS", "SaaS"
    OTHER = "OTHER", "Outro"
