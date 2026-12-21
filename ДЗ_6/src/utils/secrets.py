"""Загружает секреты из общего ~/DZ/.env или локального файла без их вывода."""
from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv


def load_project_env() -> None:
    root = Path(__file__).resolve().parents[2]
    paths = [root.parent / ".env", root / ".env"]
    for path in paths:
        if path.is_file():
            load_dotenv(path, override=False)


load_project_env()


def openrouter_key() -> str:
    key = os.getenv("OPENROUTER_API_KEY", "")
    if not key:
        raise RuntimeError("Нет OPENROUTER_API_KEY в переменных окружения")
    return key
