"""Mascara dados pessoais antes de enviar texto a um serviço externo de IA (LGPD: minimização)."""

import re

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("[EMAIL]", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("[CNPJ]", re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")),
    ("[CPF]", re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")),
    # Cartão: blocos 4-4-4-(1 a 7) ou 4-6-5 (Amex). Assim um telefone com DDI não vira "cartão".
    ("[CARTAO]", re.compile(r"\b(?:\d{4}[ -]?){3}\d{1,7}\b|\b\d{4}[ -]?\d{6}[ -]?\d{5}\b")),
    ("[TELEFONE]", re.compile(r"(?:\+?55\s?)?(?:\(?\d{2}\)?\s?)?9?\d{4}[-\s]?\d{4}\b")),
]


def mask_pii(text: str) -> str:
    """Troca e-mail, CNPJ, CPF, número de cartão e telefone por marcadores."""
    for placeholder, pattern in _PATTERNS:
        text = pattern.sub(placeholder, text)
    return text
