"""Regras de domínio de clientes que não cabem no model nem no serializer."""

from django.db import transaction


def excluir_com_vinculos(customer) -> dict:
    """Remove o cliente junto com tudo que o prende no banco.

    O padrão do sistema é proteger: cliente com cobrança não some, porque o
    histórico financeiro não deve evaporar junto com um cadastro — por isso as
    chaves estrangeiras são `PROTECT`. Mas quem está limpando base de teste
    precisa de uma saída, e ela só existe aqui, atrás de uma segunda
    confirmação na tela e do parâmetro `?force=true` na API.

    A ordem importa: receita depende de pagamento, que depende de cobrança;
    comissão depende de projeto. Fora de ordem o banco recusa no meio e deixa
    lixo pela metade. Tudo numa transação — ou sai inteiro, ou não sai nada.

    Devolve a contagem do que saiu, pra tela poder dizer o que sumiu em vez de
    um "pronto" vago.
    """
    from apps.finance.models import Charge, Payment, RecurringSubscription, Revenue

    contagem: dict[str, int] = {}

    with transaction.atomic():
        contagem["receitas"] = Revenue.objects.filter(payment__charge__customer=customer).delete()[0]
        contagem["pagamentos"] = Payment.objects.filter(charge__customer=customer).delete()[0]
        contagem["cobranças"] = Charge.objects.filter(customer=customer).delete()[0]
        contagem["recorrências"] = RecurringSubscription.objects.filter(customer=customer).delete()[0]

        # Módulos que ainda existem no backend e também prendem o cliente. O
        # import é local e tolerante porque eles estão em vias de sair do
        # sistema — quando saírem, isto continua funcionando sem edição.
        try:
            from apps.finance.models import Commission
            from apps.projects.models import Project

            contagem["comissões"] = Commission.objects.filter(project__customer=customer).delete()[0]
            contagem["projetos"] = Project.objects.filter(customer=customer).delete()[0]
        except ImportError:  # pragma: no cover
            pass

        try:
            from apps.quotations.models import Quotation

            contagem["orçamentos"] = Quotation.objects.filter(customer=customer).delete()[0]
        except ImportError:  # pragma: no cover
            pass

        try:
            from apps.support.models import Ticket

            contagem["chamados"] = Ticket.objects.filter(customer=customer).delete()[0]
        except ImportError:  # pragma: no cover
            pass

        customer.delete()

    return {chave: total for chave, total in contagem.items() if total}
