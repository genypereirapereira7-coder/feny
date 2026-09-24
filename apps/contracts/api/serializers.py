from rest_framework import serializers

from apps.contracts.models import Contract


class ContractSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.legal_name", read_only=True)
    customer_document = serializers.CharField(source="customer.document", read_only=True)
    signing_url = serializers.SerializerMethodField()

    class Meta:
        model = Contract
        fields = (
            "id", "number", "status", "customer", "customer_name", "customer_document", "project",
            "objeto", "total_amount", "condicoes_pagamento",
            "prazo_dias", "garantia_dias", "multa_atraso_percent", "juros_mes_percent",
            "suspensao_dias", "propriedade_codigo",
            "body", "signing_url", "sent_at",
            "signed_at", "signer_name", "signer_document", "signer_ip", "content_hash",
            "created_at",
        )
        # Tudo que é prova é só leitura pela API: assinatura não se digita.
        read_only_fields = (
            "id", "number", "status", "body", "sent_at", "signed_at", "signer_name",
            "signer_document", "signer_ip", "content_hash", "created_at",
        )

    def get_signing_url(self, obj) -> str:
        """URL absoluta, porque ela vai ser copiada e mandada no WhatsApp —
        caminho relativo não serve pra nada fora do navegador."""
        pedido = self.context.get("request")
        caminho = f"/contrato/{obj.signing_token}/"
        return pedido.build_absolute_uri(caminho) if pedido else caminho


class ContractCreateSerializer(serializers.Serializer):
    customer = serializers.UUIDField()
    objeto = serializers.CharField(required=False, allow_blank=True)
