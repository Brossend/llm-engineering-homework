"""Оценивание точного целочисленного ответа AIME без сетевых вызовов."""
import re

_ONLY_INT = re.compile(r"^\s*([0-9]{1,3})\s*$")
_BOXED = re.compile(r"^\s*(?:\$+\s*)?\\boxed\s*\{\s*([0-9]{1,3})\s*\}(?:\s*\$+)?\s*$")


def parse_answer(value):
    """Принимает только целое 0..999 или ровно один LaTeX boxed integer."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 0 <= value <= 999 else None
    if value is None:
        return None
    value = str(value)
    matched = _ONLY_INT.fullmatch(value) or _BOXED.fullmatch(value)
    return int(matched.group(1)) if matched else None


def grade(expected, answer):
    ref = parse_answer(expected)
    got = parse_answer(answer)
    if ref is None:
        raise ValueError(f"Неверный эталонный ответ: {expected!r}")
    return int(got is not None and got == ref)


def feedback(expected, answer, solution=""):
    ref = parse_answer(expected)
    if ref is None:
        raise ValueError("Отсутствует корректный эталон")
    pred = parse_answer(answer)
    score = int(pred == ref) if pred is not None else 0
    if pred is None:
        reason = "Ответ не является единственным целым числом 0..999."
    elif pred == ref:
        reason = "Правильный числовой ответ."
    else:
        reason = "Неверный числовой ответ."
    explanation = str(solution or "").strip()
    # Только для train/validation. Ни один ответ теста не передаётся оптимизатору.
    extra = f" Эталонное решение: {explanation[:4000]}" if explanation else ""
    return score, f"{reason} Правильный ответ: {ref}." + extra
