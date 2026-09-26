"""Régua de cobrança da mensalidade. Roda no cron diário, depois de
`conferir_pagamentos` — essa ordem é o que impede cobrar quem já pagou."""

from django.core.management.base import BaseCommand

from apps.finance import services


class Command(BaseCommand):
    help = "Envia os lembretes de vencimento e atraso das mensalidades."

    def add_arguments(self, parser):
        parser.add_argument(
            "--teste", action="store_true",
            help="Mostra as mensagens que sairiam, sem mandar nada e sem gravar nada.",
        )

    def handle(self, *args, **options):
        if options["teste"]:
            resultado = services.enviar_lembretes(modo_teste=True)
            previstos = resultado["previstos"]
            if not previstos:
                self.stdout.write("Nenhum lembrete sairia hoje.")
                return
            self.stdout.write(self.style.WARNING(f"{len(previstos)} lembrete(s) sairiam hoje (nada foi enviado):\n"))
            for item in previstos:
                self.stdout.write(self.style.SUCCESS(f"── {item['cliente']} ({item['telefone']}) · {item['lembrete']}"))
                self.stdout.write(f"{item['mensagem']}\n")
            return

        resultado = services.enviar_lembretes()
        self.stdout.write(self.style.SUCCESS(f"{resultado['enviados']} lembrete(s) enviado(s)."))
