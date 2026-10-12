"""Conferência rápida de pagamentos + envio imediato de avisos.

Roda com frequência (a cada poucos minutos), separada da `rotina_diaria`, pra
o cliente não esperar a rotina da madrugada pra receber o comprovante. O
webhook do Mercado Pago é o caminho rápido, mas não é garantia (ARCHITECTURE.md
§10) — esta rotina é a rede de segurança que fecha o espaço entre "cliente
pagou" e "comprovante chegou".

Aqui só as duas etapas que precisam ser rápidas:
  1. conferir pagamentos — reconhece o que o webhook não avisou;
  2. disparar avisos      — manda o que ficou PENDING/FAILED (inclusive o
                            comprovante de um pagamento recém-conferido, caso
                            o envio imediato `dispatch_now` tenha falhado).

As etapas de cadência diária (gerar mensalidade, lembrete, despesa fixa)
continuam na `rotina_diaria`, uma vez por dia.
"""

import traceback

from django.core.management.base import BaseCommand

from apps.finance import services as finance_services
from apps.notifications import services as notifications_services


def _conferir():
    r = finance_services.reconciliar_pagamentos()
    return f"{r['confirmadas']} confirmada(s), {r['consultadas']} consultada(s)"


def _disparar():
    r = notifications_services.dispatch_pending()
    return f"{r['enviadas']} enviada(s), {r['falharam']} falharam"


ETAPAS = (
    ("Conferir pagamentos", _conferir),
    ("Disparar avisos no WhatsApp", _disparar),
)


class Command(BaseCommand):
    help = (
        "Conferência rápida: reconhece os pagamentos que o webhook não avisou e "
        "dispara os avisos pendentes (inclusive o comprovante)."
    )

    def handle(self, *args, **options):
        falhas = []

        for nome, etapa in ETAPAS:
            try:
                resultado = etapa()
            except Exception:
                falhas.append(nome)
                self.stderr.write(self.style.ERROR(f"[FALHOU] {nome}"))
                self.stderr.write(traceback.format_exc())
                continue
            self.stdout.write(self.style.SUCCESS(f"[ok] {nome}: {resultado}"))

        if falhas:
            self.stderr.write(self.style.ERROR(f"\n{len(falhas)} etapa(s) falharam: {', '.join(falhas)}"))
            raise SystemExit(1)

        self.stdout.write(self.style.SUCCESS("\nConferência rápida concluída."))
