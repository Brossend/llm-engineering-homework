"""Собственная проверка PII: только стандартная библиотека Python.

Ограничение: эвристика имён и телефонов не заменяет промышленный DLP.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable

EMAIL = re.compile(r'(?<![\w.+-])[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-ZА-ЯЁ]{2,}(?![\w.-])', re.I)
PHONE = re.compile(r'(?<!\d)(?:\+7|8)[\s()\-.]*(?:\d[\s()\-.]*){10}(?!\d)')
CARD = re.compile(r'(?<!\d)(?:\d[ \-]?){12,18}\d(?!\d)')
PASSPORT = re.compile(r'(?i)\b(?:паспорт|серия\s+и\s+номер\s+паспорта)\s*[:№-]?\s*(\d{4}[\s-]?\d{6})\b')
# Имя с фамилией или отчеством. Ограничение списка делает false positives более управляемыми.
FULL_NAME = re.compile(r'(?<![\w])([А-ЯЁ][а-яё]{2,})\s+([А-ЯЁ][а-яё]{2,})(?:\s+([А-ЯЁ][а-яё]{2,}))?(?!\w)')
FIRST_NAMES = {
    'иван', 'мария', 'анна', 'алексей', 'пётр', 'петр', 'сергей', 'ольга',
    'екатерина', 'елена', 'дмитрий', 'александр', 'александра', 'николай',
    'наталья', 'андрей', 'татьяна', 'павел', 'виктор', 'виктория',
}

@dataclass(frozen=True)
class PIIMatch:
    category: str
    start: int
    end: int


def _luhn(digits: str) -> bool:
    if not 13 <= len(digits) <= 19 or len(set(digits)) == 1:
        return False
    total = 0
    for i, digit in enumerate(reversed(digits)):
        value = int(digit)
        if i % 2:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def detect_pii(text: str) -> list[PIIMatch]:
    """Возвращает категории и координаты совпадений, но не сами PII-значения."""
    if not isinstance(text, str):
        raise TypeError('Ожидается текст')
    raw: list[PIIMatch] = []
    for match in EMAIL.finditer(text):
        raw.append(PIIMatch('email', match.start(), match.end()))
    for match in PHONE.finditer(text):
        digits = re.sub(r'\D', '', match.group())
        if (len(digits) == 11 and digits[0] in '78'):
            raw.append(PIIMatch('phone', match.start(), match.end()))
    for match in CARD.finditer(text):
        digits = re.sub(r'\D', '', match.group())
        if _luhn(digits):
            raw.append(PIIMatch('credit_card', match.start(), match.end()))
    for match in PASSPORT.finditer(text):
        raw.append(PIIMatch('passport', match.start(1), match.end(1)))
    for match in FULL_NAME.finditer(text):
        if match.group(1).casefold() in FIRST_NAMES:
            raw.append(PIIMatch('name', match.start(), match.end()))
    # Сначала берём наиболее ранний/длинный диапазон, не даём повторно маскировать вложенные цифры.
    selected: list[PIIMatch] = []
    for item in sorted(raw, key=lambda m: (m.start, -(m.end - m.start))):
        if not any(item.start < p.end and p.start < item.end for p in selected):
            selected.append(item)
    return selected


def mask_pii(text: str) -> tuple[str, list[str]]:
    matches = detect_pii(text)
    parts: list[str] = []
    previous = 0
    for match in matches:
        parts.extend([text[previous:match.start], f'[PII:{match.category}]'])
        previous = match.end
    parts.append(text[previous:])
    return ''.join(parts), sorted({match.category for match in matches})
