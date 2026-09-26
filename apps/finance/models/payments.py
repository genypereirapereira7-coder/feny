import secrets
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import BaseModel


def gerar_token_de_comprovante() -> str:
    """O link do comprovante é aberto sem senha, então o token é a única coisa
    entre ele e qualquer um — 43 caracteres aleatórios (256 bits)."""
    return secrets.token_urlsafe(32)


class Payment(BaseModel):
    """O recebimento confirmado de uma `Charge` (ARCHITECTURE.md §6.5).

    Entidade própria, separada de `Charge`, porque "cobrança criada" e
    "dinheiro recebido" são dois eventos, não um. `external_id` é `unique` —
    a segunda notificação do mesmo pagamento nunca cria um segundo `Payment`
    (idempotência, §8.3). Nasce só por `apps.finance.services.confirm_payment`,
    nunca direto via API.
    """

    charge = models.ForeignKey("finance.Charge", related_name="payments", on_delete=models.PROTECT)
    amount = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    external_id = models.CharField(max_length=100, unique=True)
    method = models.CharField(max_length=20)
    paid_at = models.DateTimeField()
    raw_payload = models.JSONField(default=dict, blank=True)

    # --- comprovante ---
    # Número sequencial por ano, no formato que o cliente reconhece como
    # documento. Nulo só nos pagamentos anteriores a este recurso.
    receipt_number = models.CharField(max_length=30, unique=True, null=True, blank=True)
    # Link público do comprovante. `null=True` porque o banco já tinha pagamentos
    # quando isto nasceu — a migração preenche cada um com o seu, um a um
    # (um valor só pra todos daria o mesmo link pra clientes diferentes).
    receipt_token = models.CharField(max_length=64, unique=True, null=True, blank=True)

    class Meta:
        db_table = "finance_payment"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Pagamento {self.amount} — {self.charge}"
