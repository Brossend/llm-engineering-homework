"""Локальная логика MCP-сервера, без API и без FastMCP в системе.

Запуск: python -m unittest discover -s tests -v
Stub используется только для unit-теста, не для реальных MCP-экспериментов.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class FakeFastMCP:
    def __init__(self, *args, **kwargs):
        pass

    def tool(self):
        return lambda f: f

    def prompt(self):
        return lambda f: f

    def resource(self, *args, **kwargs):
        return lambda f: f


spec = importlib.util.spec_from_file_location("dz6_mcpserver_logic", ROOT / "mcp-server.py")
server = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {"fastmcp": types.SimpleNamespace(FastMCP=FakeFastMCP)}):
    spec.loader.exec_module(server)


class ServerLogicTests(unittest.TestCase):
    def test_temperature(self):
        self.assertIn("32", server.temperature_convert(0))
        self.assertIn("-40", server.temperature_convert(-40))

    def test_reject_nan(self):
        self.assertIn("Ошибка", server.temperature_convert(float("nan")))

    def test_empty_city(self):
        with patch.object(server.requests, "get") as req:
            self.assertIn("Ошибка", server.get_weather("  "))
            req.assert_not_called()

    def test_missing_city(self):
        with patch.object(server.requests, "get") as req:
            req.return_value.json.return_value = {}
            self.assertEqual(server.get_weather("ZxqUnknownCity123"), "Город не найден.")

    def test_network_error(self):
        with patch.object(server.requests, "get", side_effect=server.requests.Timeout):
            self.assertIn("недоступен", server.get_weather("Paris"))

    def test_invalid_weather_payload(self):
        with patch.object(server.requests, "get") as req:
            req.return_value.json.return_value = []
            self.assertIn("недоступен", server.get_weather("Paris"))

    def test_no_temperature(self):
        with patch.object(server.requests, "get") as req:
            req.return_value.json.side_effect = [
                {"results": [{"latitude": 48.86, "longitude": 2.35}]},
                {"current_weather": {"temperature": None}},
            ]
            self.assertIn("не вернул", server.get_weather("Paris"))

    def test_prompt_switch(self):
        with patch.dict(os.environ, {"PROMPT_VERSION": "v1"}):
            v1 = server.explain_topic("Python")
        with patch.dict(os.environ, {"PROMPT_VERSION": "v2"}):
            v2 = server.explain_topic("Python")
        self.assertNotEqual(v1, v2)

    def test_invalid_topic(self):
        with self.assertRaises(ValueError):
            server.explain_topic("   ")

    def test_resource_exists(self):
        self.assertIn("Лувр", server.write_excursion_intro())
        self.assertIn("Екатеринбург", server.yekaterinburg_info())


if __name__ == "__main__":
    unittest.main()
