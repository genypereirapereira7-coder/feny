"""A rotina diária inteira, num comando só.

Antes isto era uma corrente de cinco comandos ligados por `&&` no cron. O
`&&` tem uma propriedade péssima pra cobrança: se um elo falha, **os
seguintes são pulados em silêncio**. Foi o que aconteceu — o primeiro
comando parou de encadear e, por dias, nenhuma mensalidade foi gerada. Não
houve erro na tela, ninguém foi avisado, e só se descobriu quando um cliente
não recebeu a cobrança.

Aqui cada etapa roda dentro do mesmo processo Python e é isolada: se uma
falhar, as outras continuam, o erro vai pro log com o traceback, e o comando
termina com saída diferente de zero pra a execução aparecer como falha no
painel do Railway. Pior cenário passa a ser "uma etapa falhou e eu fiquei
sabendo", não "tudo parou e ninguém viu".

A ordem não é arbitrária:
  1. conferir pagamentos  — antes de tudo, pra não cobrar quem já pagou
  2. despesas fixas       — independente das demais
  3. gerar cobranças      — cria a mensalidade do ciclo
  4. lembretes            — depois de gerar, pra a cobrança nova já entrar na régua
  5. disparar avisos      — por último, manda o que as etapas acima enfileiraram
"""

import traceback

from django.core.management.base import BaseCommand

from apps.finance import services as finance_services
from apps.notifications import services as notifications_services


def _conferir():
    r = finance_services.reconciliar_pagamentos()
    return f"{r['consultadas']} conferida(s), {r['confirmadas']} confirmada(s) como paga(s)"


def _despesas_fixas():
    return f"{finance_services.generate_recurring_expenses()['geradas']} despesa(s) fixa(s) lançada(s)"


def _gerar_cobrancas():
    r = finance_services.generate_recurring_charges()
    return f"{r['geradas']} cobrança(s) gerada(s), {r['falhas_emissao']} sem link do Mercado Pago"


def _lembretes():
    return f"{finance_services.enviar_lembretes()['enviados']} lembrete(s) enviado(s)"


def _disparar():
    r = notifications_services.dispatch_pending()
    return f"{r['enviadas']} enviada(s), {r['falharam']} falharam"


ETAPAS = (
    ("Conferir pagamentos", _conferir),
    ("Despesas fixas", _despesas_fixas),
    ("Gerar mensalidades", _gerar_cobrancas),
    ("Lembretes de cobrança", _lembretes),
    ("Disparar avisos no WhatsApp", _disparar),
)


class Command(BaseCommand):
    help = "Rotina diária de cobrança: confere pagamentos, lança despesas, gera mensalidades, manda lembretes e dispara os avisos."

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
            # Saída diferente de zero pra a execução aparecer como falha no
            # Railway. As outras etapas já rodaram — isto é aviso, não parada.
            self.stderr.write(self.style.ERROR(f"\n{len(falhas)} etapa(s) falharam: {', '.join(falhas)}"))
            raise SystemExit(1)

        self.stdout.write(self.style.SUCCESS("\nRotina diária concluída sem falhas."))
