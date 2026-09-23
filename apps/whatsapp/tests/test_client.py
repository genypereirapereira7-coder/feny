from unittest.mock import Mock, patch

import requests
from django.test import TestCase, override_settings

from apps.whatsapp import client
from apps.whatsapp.exceptions import EvolutionApiError

_CONFIGURADO = {
    "EVOLUTION_API_BASE_URL": "https://evo.teste",
    "EVOLUTION_API_KEY": "chave-de-teste",
    "EVOLUTION_API_INSTANCE": "feny",
}


@override_settings(**_CONFIGURADO)
class SendTextTests(TestCase):
    @patch("apps.whatsapp.client.requests.post")
    def test_monta_requisicao_correta(self, mock_post):
        mock_post.return_value = Mock(ok=True, json=lambda: {"status": "sent"})

        client.send_text("(11) 99999-9999", "Olá!")

        url_chamada, kwargs = mock_post.call_args[0][0], mock_post.call_args[1]
        self.assertEqual(url_chamada, "https://evo.teste/message/sendText/feny")
        self.assertEqual(kwargs["headers"]["apikey"], "chave-de-teste")
        # Com o DDI: é assim que o WhatsApp resolve o destinatário.
        self.assertEqual(kwargs["json"]["number"], "5511999999999")
        self.assertEqual(kwargs["json"]["text"], "Olá!")

    @patch("apps.whatsapp.client.requests.post")
    def test_http_nao_ok_vira_evolutionapierror(self, mock_post):
        mock_post.return_value = Mock(ok=False, status_code=500, text="erro interno")
        with self.assertRaises(EvolutionApiError):
            client.send_text("11999999999", "x")

    @patch("apps.whatsapp.client.requests.post", side_effect=requests.exceptions.ConnectionError("timeout"))
    def test_falha_de_rede_vira_evolutionapierror(self, mock_post):
        with self.assertRaises(EvolutionApiError):
            client.send_text("11999999999", "x")


@override_settings(EVOLUTION_API_BASE_URL="", EVOLUTION_API_KEY="", EVOLUTION_API_INSTANCE="")
class SemConfiguracaoTests(TestCase):
    def test_recusa_sem_configuracao(self):
        with self.assertRaises(EvolutionApiError):
            client.send_text("11999999999", "x")


class NormalizarNumeroTests(TestCase):
    """O telefone é guardado como a pessoa digitou; o WhatsApp exige o número
    com código do país. Sem o 55 a mensagem não chega e a Evolution não acusa
    erro — some em silêncio, que é o pior tipo de falha."""

    def test_numero_brasileiro_ganha_o_ddi(self):
        self.assertEqual(client.normalizar_numero("(69) 99226-4398"), "5569992264398")
        self.assertEqual(client.normalizar_numero("69992264398"), "5569992264398")

    def test_fixo_com_ddd_tambem_ganha(self):
        self.assertEqual(client.normalizar_numero("6992264398"), "556992264398")

    def test_numero_ja_internacional_fica_como_esta(self):
        self.assertEqual(client.normalizar_numero("5569992264398"), "5569992264398")
        self.assertEqual(client.normalizar_numero("+55 69 99226-4398"), "5569992264398")

    def test_tamanho_fora_do_padrao_nao_inventa_prefixo(self):
        """Pode ser número de fora do Brasil — pôr 55 na frente estragaria."""
        self.assertEqual(client.normalizar_numero("12345"), "12345")
        self.assertEqual(client.normalizar_numero("447911123456"), "447911123456")
