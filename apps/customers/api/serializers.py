from rest_framework import serializers

from datetime import date

from django.db.models import Sum

from apps.customers.models import BillingType, Customer, CustomerContact, CustomerKind
from apps.finance.models import ChargeType, SubscriptionStatus
from apps.finance.models.recurring import RecurrenceType
from apps.customers.validators import somente_digitos, validar_cnpj, validar_cpf
from apps.leads.validators import telefone_valido


class CustomerContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerContact
        fields = ("id", "customer", "name", "role", "email", "phone", "created_at")
        read_only_fields = ("id", "created_at")


class CustomerSerializer(serializers.ModelSerializer):
    contacts = CustomerContactSerializer(many=True, read_only=True)
    # Campo declarado explicitamente (não deixado para o ModelSerializer
    # gerar sozinho) por dois motivos: o `max_length=14` do model é sobre o
    # valor já normalizado (só dígitos) — um CNPJ formatado de entrada
    # ("11.222.333/0001-81", 18 caracteres) seria rejeitado por tamanho antes
    # mesmo de `validate()` tirar a pontuação; e o `UniqueValidator`
    # automático do DRF roda sobre esse mesmo valor bruto, então nunca
    # detecta duplicata de verdade (ver `validate()` abaixo).
    document = serializers.CharField(max_length=32)

    # Config da recorrência — só faz sentido quando billing_type=RECURRING.
    # Write-only: entram pra criar/atualizar a Assinatura; a leitura volta pelo
    # campo `recurring` (o estado atual da assinatura ativa).
    recurring_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, write_only=True, required=False, allow_null=True
    )
    recurring_due_date = serializers.DateField(write_only=True, required=False, allow_null=True)
    recurrence_type = serializers.ChoiceField(
        choices=RecurrenceType.choices, write_only=True, required=False
    )
    fixed_total_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, write_only=True, required=False, allow_null=True
    )
    recurring = serializers.SerializerMethodField()

    def get_recurring(self, obj):
        """Resumo da assinatura ativa, pro frontend mostrar e pré-preencher a
        edição. `None` quando o cliente não é recorrente."""
        # Inclui a pausada de propósito: "cobrança desativada" continua sendo
        # uma recorrência do cliente — some só quando é cancelada.
        sub = (
            obj.subscriptions.exclude(status=SubscriptionStatus.CANCELLED)
            .order_by("-created_at")
            .first()
        )
        if not sub:
            return None
        return {
            "id": str(sub.id),
            "status": sub.status,
            "amount": str(sub.amount),
            "next_billing_date": sub.next_billing_date.isoformat(),
            "recurrence_type": sub.recurrence_type,
        }

    class Meta:
        model = Customer
        fields = (
            "id", "kind", "legal_name", "document", "email", "phone",
            "preferred_payment_method", "billing_type", "project_type", "project_notes", "reminders_paused",
            "recurring_amount", "recurring_due_date", "recurrence_type", "recurring",
            "fixed_total_amount",
            "created_by", "contacts", "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_by", "created_at", "updated_at")

    def validate(self, attrs):
        """CPF/CNPJ de verdade, unicidade e trava de edição.

        Na **edição** (cliente já existe) o documento e o tipo PF/PJ são a
        identidade do cliente e ficam travados — qualquer valor enviado pra
        eles é ignorado. O resto continua editável (telefone, forma de
        pagamento, tipo de cobrança, projeto): é o "editar tudo, menos o CPF".

        No **cadastro** valida o dígito verificador e a unicidade. A checagem
        de unicidade é manual (não o `UniqueValidator` do DRF) porque aquele
        roda sobre o valor bruto com pontuação e o banco guarda só dígitos —
        nunca bateria, deixando passar duplicado.
        """
        if self.instance is not None:
            attrs.pop("document", None)
            attrs.pop("kind", None)
            # A recorrência também é validada aqui: transformar um cliente fixo
            # em recorrente pela edição precisa de valor e vencimento igual ao
            # cadastro. Sem isso a assinatura nascia sem valor e estourava 500.
            self._validar_recorrencia(attrs)
            return attrs

        kind = attrs.get("kind")
        documento = somente_digitos(attrs.get("document", ""))
        attrs["document"] = documento
        if kind == CustomerKind.INDIVIDUAL and not validar_cpf(documento):
            raise serializers.ValidationError({"document": "CPF inválido."})
        if kind == CustomerKind.COMPANY and not validar_cnpj(documento):
            raise serializers.ValidationError({"document": "CNPJ inválido."})
        if Customer.objects.filter(document=documento).exists():
            raise serializers.ValidationError({"document": "Já existe um cliente com este documento."})

        self._validar_recorrencia(attrs)
        return attrs

    def validate_phone(self, valor):
        """Telefone é por onde a cobrança sai. Número mal digitado aqui vira
        cobrança que nunca chega — e o erro só apareceria semanas depois,
        quando ninguém pagou. Reaproveita o mesmo validador que o formulário
        do site usa nos leads (DDD real, celular começando com 9)."""
        if valor and not telefone_valido(valor):
            raise serializers.ValidationError(
                "Telefone inválido. Use DDD + número, como (69) 99226-4398."
            )
        return valor

    def _validar_recorrencia(self, attrs):
        """Cliente recorrente precisa de valor e vencimento — mas só cobra isso
        quando a config ainda não existe (cadastro novo, ou virando recorrente
        sem assinatura). Editar telefone de um recorrente que já tem assinatura
        não deve exigir reenviar valor/data."""
        billing = attrs.get("billing_type") or getattr(self.instance, "billing_type", None)
        if billing != BillingType.RECURRING:
            return
        ja_tem = (
            self.instance is not None
            and self.instance.subscriptions.exclude(status=SubscriptionStatus.CANCELLED).exists()
        )
        falta_valor = attrs.get("recurring_amount") is None and not ja_tem
        falta_data = attrs.get("recurring_due_date") is None and not ja_tem
        erros = {}
        if falta_valor:
            erros["recurring_amount"] = "Informe o valor da mensalidade."
        if falta_data:
            erros["recurring_due_date"] = "Informe a data de vencimento."
        if erros:
            raise serializers.ValidationError(erros)

    def _assinatura_viva(self, customer):
        """A assinatura que ainda conta pro cliente: ativa **ou pausada**.

        Pausada é "cobrança desativada", não "não existe" — é o mesmo critério
        que `get_recurring` usa pra mostrar na tela. Olhar só pra ACTIVE fazia
        a edição de um cliente desativado criar uma segunda assinatura e
        religar a cobrança sem ninguém pedir.
        """
        return (
            customer.subscriptions.exclude(status=SubscriptionStatus.CANCELLED)
            .order_by("-created_at")
            .first()
        )

    def _sync_assinatura(self, customer, recorrencia):
        """Cria/atualiza a assinatura do cliente recorrente — é ela que a
        `generate_recurring_charges` usa pra gerar a cobrança no vencimento."""
        if customer.billing_type != BillingType.RECURRING:
            # Deixou de ser recorrente: a assinatura precisa parar junto. Sem
            # isso o cliente virava "Fixo" na tela e continuava sendo cobrado
            # todo mês pela assinatura esquecida rodando por trás.
            viva = self._assinatura_viva(customer)
            if viva is not None:
                from apps.finance.services import cancel_subscription

                cancel_subscription(viva, getattr(self.context.get("request"), "user", None))
            return
        valor = recorrencia.get("recurring_amount")
        vencimento = recorrencia.get("recurring_due_date")
        tipo = recorrencia.get("recurrence_type")
        sub = self._assinatura_viva(customer)
        if sub is None:
            # Sempre pelo serviço, nunca `objects.create()` direto: é ele que
            # fixa `next_billing_date` num lugar só e registra a criação.
            from apps.finance.services import create_subscription

            ator = getattr(self.context.get("request"), "user", None)
            create_subscription(
                customer,
                ator,
                service_description="",
                amount=valor,
                start_date=vencimento or date.today(),
                recurrence_type=tipo or RecurrenceType.SITE_SYSTEM,
            )
            return
        # já existe: atualiza só o que veio
        if valor is not None:
            sub.amount = valor
        if vencimento is not None:
            sub.next_billing_date = vencimento
        if tipo:
            sub.recurrence_type = tipo
        sub.save()

    def _extrair_recorrencia(self, validated_data):
        return {
            "recurring_amount": validated_data.pop("recurring_amount", None),
            "recurring_due_date": validated_data.pop("recurring_due_date", None),
            "recurrence_type": validated_data.pop("recurrence_type", None),
        }

    def _sync_cobrancas_fixas(self, customer, total):
        """Cliente FIXO com valor total → cria as cobranças 30/70 (sinal e
        saldo). Só cria se ainda não houver cobrança pra este cliente — editar
        não duplica. Cada uma é disparada no WhatsApp por botão na tela."""
        if customer.billing_type != BillingType.FIXED or total is None:
            return
        if customer.charges.exists():
            return
        from apps.finance.services import create_customer_fixed_charges

        create_customer_fixed_charges(customer, total)

    def _valor_existente(self, customer):
        """Valor que o cliente já tem registrado, quando a requisição não mandou um.

        Cobre o caminho em que o valor foi definido num cadastro sem tipo de
        projeto (as cobranças 30/70 existem, mas o Projeto não), e só depois o
        tipo é escolhido na edição sem reenviar o número. Antes disso o cliente
        ficava sem Projeto até o valor ser digitado de novo.
        """
        if customer.billing_type == BillingType.FIXED:
            total = customer.charges.filter(
                charge_type__in=[ChargeType.INITIAL, ChargeType.FINAL]
            ).aggregate(total=Sum("amount"))["total"]
            return total
        # RECURRING: o valor do projeto é o da assinatura ativa/pausada.
        sub = (
            customer.subscriptions.exclude(status=SubscriptionStatus.CANCELLED)
            .order_by("-created_at")
            .first()
        )
        return sub.amount if sub else None

    def _sync_projeto(self, customer, valor):
        """Cliente com projeto definido vira um Projeto de verdade, pra aparecer
        na aba Projetos com status e histórico — antes o projeto ficava só como
        texto no cadastro e não existia em lugar nenhum.

        Só cria quando há um valor: `Project.amount` é obrigatório. Quando a
        requisição não mandou o valor (editar só o tipo do projeto), ele é
        resolvido do que o cliente já tem — cobranças 30/70 ou assinatura.
        Um projeto por cliente — reabrir o cadastro não duplica.
        """
        if not customer.project_type:
            return
        if valor is None:
            valor = self._valor_existente(customer)
        if valor is None:
            return
        from apps.projects.models import Project

        if Project.objects.filter(customer=customer).exists():
            return

        ator = getattr(self.context.get("request"), "user", None) or customer.created_by
        nome = customer.project_notes.strip() or customer.get_project_type_display()
        Project.objects.create(
            customer=customer,
            name=nome[:200],
            project_type=customer.project_type,
            description=customer.project_notes,
            responsible=ator,
            amount=valor,
        )

    def create(self, validated_data):
        recorrencia = self._extrair_recorrencia(validated_data)
        total_fixo = validated_data.pop("fixed_total_amount", None)
        customer = super().create(validated_data)
        self._sync_assinatura(customer, recorrencia)
        self._sync_cobrancas_fixas(customer, total_fixo)
        self._sync_projeto(customer, total_fixo or recorrencia.get("recurring_amount"))
        return customer

    def update(self, instance, validated_data):
        recorrencia = self._extrair_recorrencia(validated_data)
        total_fixo = validated_data.pop("fixed_total_amount", None)
        customer = super().update(instance, validated_data)
        self._sync_assinatura(customer, recorrencia)
        self._sync_cobrancas_fixas(customer, total_fixo)
        self._sync_projeto(customer, total_fixo or recorrencia.get("recurring_amount"))
        return customer
