"""Contrato e a assinatura eletrônica do cliente.

A assinatura aqui é **eletrônica simples** (Lei 14.063/2020): o cliente abre
um link só dele, confere os dados, declara quem é e aceita. Vale entre as
partes porque as duas aceitaram esse meio — é a cláusula de aceite eletrônico
dentro do próprio contrato que sustenta isso (MP 2.200-2/2001, art. 10 §2º).

O que dá peso à assinatura não é o PDF: é a prova guardada no momento do
aceite — o texto exato que a pessoa leu, o hash desse texto, quem declarou
ser, de qual IP, em que navegador e quando. PDF é só uma forma de olhar isso
depois.
"""

import secrets

from django.db import models

from apps.core.models import BaseModel


def gerar_token() -> str:
    """O link é a única credencial de quem assina, então o token precisa ser
    longo o bastante pra não ser adivinhado nem por tentativa em massa.
    43 caracteres aleatórios (256 bits) dão isso com folga."""
    return secrets.token_urlsafe(32)


class ContractStatus(models.TextChoices):
    DRAFT = "DRAFT", "Rascunho"
    SENT = "SENT", "Enviado para assinatura"
    SIGNED = "SIGNED", "Assinado"
    CANCELLED = "CANCELLED", "Cancelado"


class CodeOwnership(models.TextChoices):
    CLIENT = "CLIENT", "Cliente, após o pagamento integral"
    FENY_LICENSE = "FENY_LICENSE", "Feny, com licença de uso para o cliente"


class Contract(BaseModel):
    customer = models.ForeignKey(
        "customers.Customer", related_name="contracts", on_delete=models.CASCADE
    )
    project = models.ForeignKey(
        "projects.Project", null=True, blank=True, related_name="contracts",
        on_delete=models.SET_NULL,
    )
    number = models.CharField(max_length=30, unique=True)
    status = models.CharField(
        max_length=20, choices=ContractStatus.choices, default=ContractStatus.DRAFT, db_index=True
    )

    # --- condições comerciais, com os padrões que o contrato usa quando
    # ninguém mexe. Ficam como campo (e não fixos no texto) porque mudam de
    # cliente pra cliente e precisam aparecer editáveis na tela.
    objeto = models.TextField()
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    condicoes_pagamento = models.CharField(max_length=300)
    prazo_dias = models.PositiveIntegerField(default=30)
    garantia_dias = models.PositiveIntegerField(default=90)
    multa_atraso_percent = models.DecimalField(max_digits=5, decimal_places=2, default=2)
    juros_mes_percent = models.DecimalField(max_digits=5, decimal_places=2, default=1)
    suspensao_dias = models.PositiveIntegerField(default=15)
    propriedade_codigo = models.CharField(
        max_length=20, choices=CodeOwnership.choices, default=CodeOwnership.CLIENT
    )

    # Congelado no envio: depois que o cliente recebeu o link, o texto não
    # pode mais mudar por baixo dele. Sem isso a assinatura não prova nada —
    # sempre daria pra alegar que o que foi assinado era outra coisa.
    body = models.TextField(blank=True)

    signing_token = models.CharField(max_length=64, unique=True, default=gerar_token, editable=False)
    sent_at = models.DateTimeField(null=True, blank=True)

    # --- a prova da assinatura ---
    signed_at = models.DateTimeField(null=True, blank=True)
    signer_name = models.CharField(max_length=200, blank=True)
    signer_document = models.CharField(max_length=14, blank=True)
    signer_ip = models.GenericIPAddressField(null=True, blank=True)
    signer_user_agent = models.CharField(max_length=400, blank=True)
    # SHA-256 do `body` no instante do aceite. É o que permite provar, depois,
    # que o texto guardado é exatamente o que a pessoa assinou.
    content_hash = models.CharField(max_length=64, blank=True)

    created_by = models.ForeignKey(
        "users.User", null=True, blank=True, related_name="contracts_created",
        on_delete=models.SET_NULL,
    )

    class Meta:
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.number} — {self.customer.legal_name}"

    @property
    def assinado(self) -> bool:
        return self.status == ContractStatus.SIGNED
