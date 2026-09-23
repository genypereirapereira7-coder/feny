"""Conferência diária de pagamentos, no mesmo cron das cobranças.

Existe porque o webhook do Mercado Pago não é garantia — já aconteceu de um
pagamento aprovado nunca chegar aqui e o cliente continuar marcado como
devedor. Perguntar todo dia é barato; cobrar de novo quem já pagou, não.
"""

from django.core.management.base import BaseCommand

from apps.finance import services


class Command(BaseCommand):
    help = "Pergunta ao Mercado Pago se alguma cobrança pendente já foi paga e confirma as que foram."

    def handle(self, *args, **options):
        resultado = services.reconciliar_pagamentos()
        self.stdout.write(self.style.SUCCESS(
            f"{resultado['consultadas']} cobrança(s) conferida(s); "
            f"{resultado['confirmadas']} confirmada(s) como paga(s)."
        ))
