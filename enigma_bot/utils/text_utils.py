import re
import unicodedata


def normalize_text(text: str) -> str:
    text = text.strip().lower()
    nfd  = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    text = re.sub(r"\s+", " ", text)
    return text


def answers_match(user_input: str, correct_answer: str) -> bool:
    return normalize_text(user_input) == normalize_text(correct_answer)


def _parse_answers(raw: str) -> list[str]:
    """Separa respostas alternativas delimitadas por |. Remove entradas vazias."""
    return [a.strip() for a in raw.split("|") if a.strip()]
