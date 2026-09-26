"""Lança a despesa do mês de cada despesa fixa. Roda no cron diário, junto
das cobranças — ver `railway.cobranca.json`."""

from django.core.management.base import BaseCommand

from apps.finance import services


class Command(BaseCommand):
    help = "Cria a despesa deste mês para cada despesa fixa ativa (hospedagem, domínio, etc)."

    def handle(self, *args, **options):
        resultado = services.generate_recurring_expenses()
        self.stdout.write(self.style.SUCCESS(f"{resultado['geradas']} despesa(s) fixa(s) lançada(s)."))
