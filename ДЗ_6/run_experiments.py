"""Эксперименты с MCP. Флаг --live включает запросы к модели."""
from __future__ import annotations

import argparse
import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd
from src.process import ROOT, SERVER_FILE, client_setup, model_setup
from src.utils.secrets import load_project_env

RESULTS = ROOT / "results"
RESULTS.mkdir(exist_ok=True)


def save_csv(directory, name, rows, columns):
    frame = pd.DataFrame(rows, columns=columns)
    frame.to_csv(directory / name, index=False, encoding="utf-8-sig")
    print(f"{name}: {len(frame)} строк")
    return frame


def get_text(obj) -> str:
    """Нормализует текстовую часть ответа MCP, не интерпретируя его как успех."""
    content = getattr(obj, "content", None)
    if isinstance(content, list):
        text = " ".join(str(getattr(item, "text", item)) for item in content)
    else:
        text = str(content or "")
    if not text:
        text = str(obj)
    return text[:5000]


def result_text(result) -> str:
    content = getattr(result, "contents", [])
    return "\n".join(str(getattr(item, "text", item)) for item in content)


def prompt_text(result) -> str:
    messages = getattr(result, "messages", [])
    return "\n".join(str(getattr(getattr(m, "content", None), "text", "")) for m in messages)


def err_info(exc) -> str:
    return f"{type(exc).__name__}: {str(exc)[:300]}"


async def prompt_suite(rows, *, live_model):
    for version in ("v1", "v2"):
        client = client_setup(prompt_version=version)
        async with client.session("main") as session:
            for category, topic in [("simple", "Переменная в Python"),
                                    ("complex", "Теорема Байеса в машинном обучении"),
                                    ("invalid", "")]:
                begin = time.perf_counter()
                model_answer = ""
                error = ""
                text = ""
                try:
                    response = await session.get_prompt("explain_topic", arguments={"topic": topic})
                    text = prompt_text(response)
                    if live_model:
                        model = model_setup()
                        reply = await model.ainvoke([("user", text)])
                        model_answer = str(reply.content)
                except Exception as exc:
                    error = err_info(exc)
                elapsed = (time.perf_counter() - begin) * 1000
                rows.append({"version": version, "category": category, "topic": topic,
                             "mcp_prompt": text, "model_answer": model_answer,
                             "latency_ms": round(elapsed, 2), "error": error})


async def resource_suite(rows, modified_data_dir: Path, *, live_model):
    cases = [("baseline", None), ("edited", modified_data_dir)]
    for variant, data_dir in cases:
        client = client_setup(data_dir=data_dir)
        async with client.session("main") as session:
            for uri in ("entry-weather-example://weather-letter",
                        "info-excursion://Paris-trips",
                        "info-city://Yekaterinburg"):
                text, answer, error = "", "", ""
                started = time.perf_counter()
                try:
                    result = await session.read_resource(uri)
                    text = result_text(result)
                    if live_model:
                        model = model_setup()
                        user_text = ("Какое приветствие написано в источнике?" if "weather" in uri
                                     else "Какие конкретные факты и места указаны в источнике?")
                        reply = await model.ainvoke([("system", "Ответь строго по переданному тексту. Не добавляй сведения извне.\n" + text),
                                                    ("user", user_text)])
                        answer = str(reply.content)
                except Exception as exc:
                    error = err_info(exc)
                rows.append({"variant": variant, "resource_uri": uri,
                             "resource_text": text, "model_answer": answer,
                             "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                             "error": error})


async def tools_suite(rows, *, http_client=None):
    for transport in ("stdio", "http") if http_client is not None else ("stdio",):
        client = http_client if transport == "http" else client_setup()
        async with client.session("main") as session:
            tests = [
                ("add", {"a": 2, "b": 5}, "normal"),
                ("add", {"a": -6, "b": 2}, "negative"),
                ("add", {"a": 0, "b": 0}, "zero"),
                ("add", {"a": "abc", "b": "3"}, "bad_string"),
                ("temperature_convert", {"celsius": 0}, "convert_0"),
                ("temperature_convert", {"celsius": -40}, "convert_minus40"),
                ("temperature_convert", {"celsius": "abc"}, "convert_bad_string"),
                ("get_weather", {"city": "Paris"}, "paris_title"),
                ("get_weather", {"city": "PARIS"}, "paris_upper"),
                ("get_weather", {"city": "paris"}, "paris_lower"),
                ("get_weather", {"city": "Екатеринбург"}, "yekaterinburg"),
                ("get_weather", {"city": "UnfindableCityZXQ9876"}, "missing_city"),
                ("get_weather", {"city": "   "}, "empty_city"),
            ]
            for tool, params, case in tests:
                start = time.perf_counter()
                output, error = "", ""
                protocol_error = False
                try:
                    result = await session.call_tool(tool, arguments=params)
                    output = get_text(result)
                    protocol_error = bool(getattr(result, "isError", False))
                except Exception as exc:
                    error = err_info(exc)
                    protocol_error = True
                external_success = None
                if tool == "get_weather":
                    external_success = ("°C" in output and "недоступен" not in output)
                rows.append({"transport": transport, "tool": tool, "case": case,
                             "arguments": str(params), "output": output,
                             "latency_ms": round((time.perf_counter() - start) * 1000, 2),
                             "protocol_error": protocol_error, "external_success": external_success,
                             "error": error})


async def transport_suite(rows, http_client):
    for protocol, client in (("stdio", client_setup()), ("streamable-http", http_client)):
        for repeat in range(5):
            connected_start = time.perf_counter()
            error = ""
            answer = ""
            handshake = 0.0
            tool_latency = 0.0
            try:
                async with client.session("main") as session:
                    handshake = (time.perf_counter() - connected_start) * 1000
                    t0 = time.perf_counter()
                    response = await session.call_tool("add", arguments={"a": 19, "b": -5})
                    tool_latency = (time.perf_counter() - t0) * 1000
                    answer = get_text(response)
                    if bool(getattr(response, "isError", False)):
                        error = "MCP isError=True"
            except Exception as exc:
                error = err_info(exc)
            rows.append({"transport": protocol, "repeat": repeat + 1,
                         "handshake_ms": round(handshake, 2), "tool_ms": round(tool_latency, 2),
                         "answer": answer, "error": error})


def modified_resources(tmp: Path):
    src = ROOT / "src" / "data"
    tmp.mkdir(parents=True, exist_ok=True)
    for p in src.glob("*.md"):
        (tmp / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp / "entry_letter.md").write_text(
        "Привет! Это обновлённое учебное приветствие. Проверим ветер и температуру, затем предложим зонт.\n",
        encoding="utf-8",
    )
    (tmp / "paris_trips.md").write_text(
        "Экскурсия 1: Лувр. Экскурсия 2: Монмартр. Экскурсия 3: музей Орсе.\n",
        encoding="utf-8",
    )


def free_tcp_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def launch_http_server():
    port = free_tcp_port()
    env = os.environ.copy()
    env["MCP_TRANSPORT"] = "http"
    env["MCP_PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, "-u", SERVER_FILE], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=None,
    )
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"MCP HTTP сервер завершился с кодом {proc.returncode}")
        with socket.socket() as sock:
            sock.settimeout(.1)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return proc, f"http://127.0.0.1:{port}/mcp"
        time.sleep(.12)
    proc.terminate()
    raise TimeoutError("MCP HTTP сервер не запустился за 30 секунд")


def build_status(prompts, resources, tools, transports, agent, middleware, live_llm):
    arithmetic_ok = all(
        any(row["transport"] == transport and row["case"] == case
            and not row["error"] and not row["protocol_error"] and row["output"].strip() == expected
            for row in tools)
        for transport in ("stdio", "http")
        for case, expected in (("normal", "7"), ("negative", "-4"), ("zero", "0"))
    )
    invalid_handled = all(
        any(row["transport"] == transport and row["case"] == "bad_string"
            and row["protocol_error"] and "int_parsing" in row["output"] for row in tools)
        for transport in ("stdio", "http")
    )
    weather_real = all(any(x["case"] == case and x["transport"] == "stdio"
                               and x["external_success"] is True for x in tools)
                       for case in ("paris_title", "paris_upper", "paris_lower", "yekaterinburg"))
    weather_missing_handled = any(x["case"] == "missing_city" and
                                  ("не найден" in x["output"].lower()) for x in tools)
    http_real = len(transports) == 10 and {
        (row["transport"], int(row["repeat"])) for row in transports
        if not row["error"] and row["answer"].strip() == "14"
    } == {(name, i) for name in ("stdio", "streamable-http") for i in range(1, 6)}
    expected_prompts = {(version, kind) for version in ("v1", "v2")
                        for kind in ("simple", "complex", "invalid")}
    prompted = {p["version"]: p["mcp_prompt"] for p in prompts if p["category"] == "simple" and not p["error"]}
    prompts_ok = ({(r["version"], r["category"]) for r in prompts} == expected_prompts and
                  "v1" in prompted and "v2" in prompted and prompted["v1"] != prompted["v2"] and
                  all(p["model_answer"] for p in prompts if p["category"] != "invalid") and
                  all("Тема должна" in p["error"] for p in prompts if p["category"] == "invalid"))
    resources_ok = all(any(r["variant"] == variant and r["resource_uri"] == uri and not r["error"] and
                               bool(r["model_answer"])
                           for r in resources) for variant in ("baseline", "edited")
                      for uri in ("entry-weather-example://weather-letter", "info-excursion://Paris-trips"))
    resource_diff = all(
        any(b["variant"] == "baseline" and b["resource_uri"] == uri and
            e["variant"] == "edited" and e["resource_uri"] == uri and
            b["resource_text"] != e["resource_text"] for b in resources for e in resources)
        for uri in ("entry-weather-example://weather-letter", "info-excursion://Paris-trips")
    )
    resources_ok = resources_ok and resource_diff
    agent_by_name = {x["experiment"]: x for x in agent}
    multiple_ok = ("entry-weather-example://weather-letter" in
                   agent_by_name.get("multi_resources", {}).get("resources_passed", "") and
                   "info-excursion://Paris-trips" in
                   agent_by_name.get("multi_resources", {}).get("resources_passed", ""))
    expected_cases = {"math", "weather", "city_with_resource", "paris_without_resources",
                      "paris_with_resources", "paris_edited_resource", "multi_resources",
                      "prompt_v1", "prompt_v2", "blocked_secret"}
    hooks_ok = all(
        [event["hook"] for event in middleware if event["experiment"] == name]
        == (["pre_ainvoke"] if name == "blocked_secret" else ["pre_ainvoke", "post_ainvoke"])
        for name in expected_cases
    )
    agent_ok = (set(agent_by_name) == expected_cases and hooks_ok and multiple_ok and
                all(x["answer"] for x in agent) and
                agent_by_name.get("weather", {}).get("weather_external_success") is True and
                all(agent_by_name.get(x, {}).get("tools_used", "").find(t) >= 0
                    for x, t in (("math", "add"), ("weather", "get_weather"))) and
                agent_by_name.get("blocked_secret", {}).get("blocked") is True and
                all(not x["error"] for x in agent if x["experiment"] != "blocked_secret"))
    server_mod = any(x["tool"] == "temperature_convert" and x["case"] == "convert_minus40" and
                     "-40 °F" in x["output"] for x in tools) and invalid_handled and any(
                     x["resource_uri"] == "info-city://Yekaterinburg" and not x["error"] for x in resources)
    checks = [
        (1, "MCP Prompts", prompts_ok, "Разные версии prompt и ответы LLM"),
        (2, "MCP Resources", resources_ok, "Базовые и изменённые ресурсы с ответами LLM"),
        (3, "MCP Tools", arithmetic_ok and invalid_handled and weather_real and weather_missing_handled,
         "Числа, строки, реальные погодные данные"),
        (4, "Транспорты stdio / streamable-http", http_real, "Оба транспорта и пять повторов"),
        (5, "Сравнительная таблица транспортов", http_real, "Экспериментальные измерения задержки"),
        (6, "Модификация сервера", server_mod, "Новый tool, resource, обработка ошибок"),
        (7, "Теоретический анализ", True, "Ответы в report.md"),
        (8, "MCP агент и middleware", agent_ok and live_llm, "MCP prompt, ресурсы, math/weather, pre/post")
    ]
    return [{"task": no, "name": name, "status": "PASS" if passed else "PARTIAL",
             "evidence": evidence} for no, name, passed, evidence in checks]


async def execute(live: bool):
    if live:
        model_setup()  # Проверка ключа до запуска тестов; не делает API-вызов
    prompt_rows, resource_rows, tool_rows, transport_rows = [], [], [], []
    agent_rows, events = [], []
    with tempfile.TemporaryDirectory(prefix="dz6_mcp_") as tmp:
        modified = Path(tmp)
        modified_resources(modified)
        await prompt_suite(prompt_rows, live_model=live)
        await resource_suite(resource_rows, modified, live_model=live)
        http_proc = None
        try:
            http_proc, url = launch_http_server()
            http_client = client_setup(transport="http", http_url=url)
            await tools_suite(tool_rows, http_client=http_client)
            await transport_suite(transport_rows, http_client)
        finally:
            if http_proc is not None:
                http_proc.terminate()
                try:
                    http_proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    http_proc.kill()
                    http_proc.wait(timeout=4)
        if live:
            from main import run_agent_experiments
            agent_rows, events = await run_agent_experiments(modified)

    directory = RESULTS if live else RESULTS / "server_only"
    directory.mkdir(exist_ok=True)

    save_csv(directory, "prompt_experiments.csv", prompt_rows,
             ["version", "category", "topic", "mcp_prompt", "model_answer", "latency_ms", "error"])
    save_csv(directory, "resource_experiments.csv", resource_rows,
             ["variant", "resource_uri", "resource_text", "model_answer", "latency_ms", "error"])
    save_csv(directory, "tool_experiments.csv", tool_rows,
             ["transport", "tool", "case", "arguments", "output", "latency_ms", "protocol_error", "external_success", "error"])
    save_csv(directory, "transport_experiments.csv", transport_rows,
             ["transport", "repeat", "handshake_ms", "tool_ms", "answer", "error"])
    if not live:
        print("Результаты проверки сервера:", directory)
        return
    save_csv(directory, "agent_experiments.csv", agent_rows,
             ["experiment", "prompt_version", "user_input", "resources_passed", "answer", "tools_used", "latency_ms", "blocked", "error", "weather_external_success"])
    save_csv(directory, "middleware_events.csv", events, ["experiment", "hook", "blocked", "detail"])
    status = build_status(prompt_rows, resource_rows, tool_rows, transport_rows, agent_rows, events, live)
    save_csv(directory, "dz6_status.csv", status, ["task", "name", "status", "evidence"])
    print("Итог:", [(r["task"], r["status"]) for r in status])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MCP Experiments")
    parser.add_argument("--live", action="store_true", help="Реальные запросы через OpenRouter")
    args = parser.parse_args()
    load_project_env()
    asyncio.run(execute(live=args.live))
