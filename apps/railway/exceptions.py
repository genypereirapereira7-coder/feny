class RailwayError(Exception):
    """Erro de integração com a Railway — capturado na view e devolvido como
    502 com mensagem, nunca vaza como 500."""
