"""MCP-сервер для экспериментов с погодой, арифметикой и Markdown-ресурсами."""
from __future__ import annotations

import math
import os
from pathlib import Path

import requests
from fastmcp import FastMCP

server = FastMCP(name="MCP Experiment Lab")
DATA_DIR = Path(os.environ.get("MCP_DATA_DIR", Path(__file__).resolve().parent / "src" / "data"))


def _load_data(filename: str) -> str:
    """Читает ресурс из выбранного каталога, не зависит от cwd."""
    try:
        return (DATA_DIR / filename).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return f"Ресурс {filename} временно недоступен."


@server.prompt()
def explain_topic(topic: str) -> str:
    """Объясняет простые и сложные темы. PROMPT_VERSION меняет инструкцию."""
    topic = topic.strip()
    if not topic or len(topic) > 160:
        raise ValueError("Тема должна содержать от 1 до 160 символов")
    if os.environ.get("PROMPT_VERSION", "v1") == "v2":
        return (
            f"Объясни тему «{topic}» простым русским языком. Сначала определение, "
            "потом аналогия, один конкретный пример, частая ошибка и итог одним предложением. "
            "Если данных недостаточно, не додумывай факты."
        )
    return f"Объясни тему «{topic}» начинающему простыми словами и приведи один пример."


@server.resource("entry-weather-example://weather-letter", mime_type="text/markdown")
def write_3way_intro() -> str:
    """Приветствие для ответа про погоду."""
    return _load_data("entry_letter.md")


@server.resource("info-excursion://Paris-trips", mime_type="text/markdown")
def write_excursion_intro() -> str:
    """Контекст об экскурсиях в Париже."""
    return _load_data("paris_trips.md")


@server.resource("info-city://Yekaterinburg", mime_type="text/markdown")
def yekaterinburg_info() -> str:
    """Новый ресурс о Екатеринбурге."""
    return _load_data("yekaterinburg.md")


@server.tool()
async def add(a: int, b: int) -> str:
    """Складывает два целых числа."""
    return str(a + b)


@server.tool()
def temperature_convert(celsius: float) -> str:
    """Переводит температуру из градусов Цельсия в Фаренгейты."""
    if not math.isfinite(celsius):
        return "Ошибка: температура должна быть конечным числом."
    fahrenheit = celsius * 1.8 + 32
    if not math.isfinite(fahrenheit):
        return "Ошибка: результат вне диапазона."
    return f"{celsius:g} °C = {fahrenheit:g} °F"


@server.tool()
def get_weather(city: str) -> str:
    """Текущая погода из Open-Meteo, с обработкой сетевых и API-ошибок."""
    city = city.strip()
    if not city or len(city) > 100:
        return "Ошибка: укажите корректное название города длиной до 100 символов."
    try:
        geo_resp = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1}, timeout=12,
        )
        geo_resp.raise_for_status()
        locations = geo_resp.json().get("results") or []
        if not locations:
            geo_resp = requests.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city, "count": 1, "language": "ru"}, timeout=12,
            )
            geo_resp.raise_for_status()
            locations = geo_resp.json().get("results") or []
        if not locations:
            return "Город не найден."
        location = locations[0]
        weather_resp = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={"latitude": location["latitude"],
                    "longitude": location["longitude"], "current_weather": "true"},
            timeout=12,
        )
        weather_resp.raise_for_status()
        current = weather_resp.json().get("current_weather")
        if not isinstance(current, dict) or not isinstance(current.get("temperature"), (int, float)):
            return "Погодный сервис не вернул текущие данные."
        wind = current.get("windspeed")
        wind_text = f"{wind} км/ч" if wind is not None else "нет данных"
        resolved_city = location.get("name", city)
        return f"Погода в {resolved_city}: {current['temperature']} °C, ветер {wind_text}"
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError) as exc:
        # Не печатаем URL с потенциально чувствительными параметрами, только класс ошибки.
        return f"Погодный сервис недоступен ({type(exc).__name__})."


if __name__ == "__main__":
    transport = os.environ.get("MCP_TRANSPORT", "stdio").strip().lower()
    if transport in {"http", "streamable-http"}:
        server.run(transport="http", stateless_http=True, host="127.0.0.1", port=int(os.environ.get("MCP_PORT", "8765")))
    elif transport == "stdio":
        server.run(transport="stdio")
    else:
        raise ValueError(f"Неизвестный MCP_TRANSPORT: {transport}")
