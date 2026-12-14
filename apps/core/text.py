import unicodedata


def normalize_search(text: str) -> str:
    """Texto para busca: minúsculas, sem acentos e sem espaços repetidos.

    "Óptica  Geométrica" → "optica geometrica"
    """
    decomposed = unicodedata.normalize("NFKD", str(text or ""))
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(without_accents.lower().split())
