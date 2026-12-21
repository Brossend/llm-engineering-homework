"""Эксперименты из восьми разделов README_условия.md.

Запуск из ~/DZ/ДЗ_6: python run_experiments.py --live
Не создаёт заранее придуманные метрики и PASS. Данные появляются лишь после выполнения.
"""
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
from statistics import mean

import pandas as pd
from src.process import ROOT, SERVER_FILE, client_setup, model_setup
from src.utils.secrets import load_project_env

RESULTS = ROOT / "results"
RESULTS.mkdir(exist_ok=True)


def save_csv(name, rows, columns):
    frame = pd.DataFrame(rows, columns=columns)
    frame.to_csv(RESULTS / name, index=False, encoding="utf-8-sig")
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
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    for _ in range(100):
        if proc.poll() is not None:
            detail = proc.stderr.read().decode("utf-8", errors="replace")[-500:]
            raise RuntimeError("MCP HTTP сервер завершился: " + detail)
        with socket.socket() as sock:
            sock.settimeout(.1)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return proc, f"http://127.0.0.1:{port}/mcp"
        time.sleep(.12)
    proc.terminate()
    raise TimeoutError("MCP HTTP сервер не запустился за 12 секунд")


def build_status(prompts, resources, tools, transports, agent, middleware, live_llm):
    def good(rows):
        return any(not x.get("error") for x in rows)
    has_stdiotools = all(any(x["case"] == c and x["transport"] == "stdio" and not x["error"]
                             for x in tools) for c in ("normal", "negative", "zero"))
    invalid_handled = any(x["case"] == "bad_string" and (x["protocol_error"] or x["error"])
                          for x in tools)
    weather_real = all(any(x["case"] == case and x["transport"] == "stdio"
                               and x["external_success"] is True for x in tools)
                       for case in ("paris_title", "paris_upper", "paris_lower"))
    weather_missing_handled = any(x["case"] == "missing_city" and
                                  ("не найден" in x["output"].lower()) for x in tools)
    http_real = all(any(x["transport"] == t and not x["error"] and "14" in x["answer"]
                        for x in transports) for t in ("stdio", "streamable-http"))
    prompted = {p["version"]: p["mcp_prompt"] for p in prompts if p["category"] == "simple" and not p["error"]}
    prompts_ok = ("v1" in prompted and "v2" in prompted and prompted["v1"] != prompted["v2"] and
                  all(p["model_answer"] for p in prompts if p["category"] != "invalid") and
                  all(p["error"] for p in prompts if p["category"] == "invalid"))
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
    agent_ok = (multiple_ok and
                agent_by_name.get("weather", {}).get("weather_external_success") is True and
                all(agent_by_name.get(x, {}).get("tools_used", "").find(t) >= 0
                    for x, t in (("math", "add"), ("weather", "get_weather"))) and
                all(any(e["hook"] == h for e in middleware) for h in ("pre_ainvoke", "post_ainvoke")) and
                agent_by_name.get("blocked_secret", {}).get("blocked") is True and
                all(not x["error"] for x in agent if x["experiment"] != "blocked_secret"))
    server_mod = any(x["tool"] == "temperature_convert" and x["case"] == "convert_minus40" and
                     "-40" in x["output"] for x in tools) and invalid_handled and any(
                     x["resource_uri"] == "info-city://Yekaterinburg" and not x["error"] for x in resources)
    checks = [
        (1, "MCP Prompts", prompts_ok, "Разные версии prompt и ответы LLM"),
        (2, "MCP Resources", resources_ok, "Базовые и изменённые ресурсы с ответами LLM"),
        (3, "MCP Tools", has_stdiotools and invalid_handled and weather_real and weather_missing_handled,
         "Числа, строки, реальные погодные данные"),
        (4, "Транспорты stdio / streamable-http", http_real, "Оба транспорта и пять повторов"),
        (5, "Сравнительная таблица транспортов", http_real, "Экспериментальные измерения задержки"),
        (6, "Модификация сервера", server_mod, "Новый tool, resource, обработка ошибок"),
        (7, "Теоретический анализ", True, "Ответы в report.md"),
        (8, "MCP агент и middleware", agent_ok and live_llm, "MCP prompt, ресурсы, math/weather, pre/post")
    ]
    return [{"task": no, "name": name, "status": "PASS" if passed else "PARTIAL",
             "evidence": evidence} for no, name, passed, evidence in checks]


def write_report(prompts, resources, tools, transports, agent, status, *, live_llm):
    lines = [
        "# ДЗ 6. MCP Experiment Lab", "",
        "Проверил MCP-сервер, промпты, ресурсы, инструменты, транспорты и агента. "
        "Все числовые результаты взяты из созданных CSV, а не рассчитаны заранее.", "",
        "## Проверки", "",
        "| № | Задание | Статус |", "|---|---|---|",
    ]
    for row in status:
        lines.append(f"| {row['task']} | {row['name']} | {row['status']} |")
    lines += ["", "## Prompts и Resources", "",
              "Изменение инструкции задаётся через `PROMPT_VERSION=v1/v2`. "
              "Для ресурсов использованы исходные и изменённые Markdown-файлы из временного каталога.", ""]
    for variant in ("v1", "v2"):
        p = next((x for x in prompts if x["version"] == variant and x["category"] == "simple"), None)
        if p:
            lines.append(f"- {variant}: {'получен ответ модели' if p['model_answer'] else 'нет ответа модели'}; "
                         f"задержка {p['latency_ms']} мс")
    lines += ["", "## Инструменты", ""]
    ws = [x for x in tools if x["tool"] == "get_weather" and x["transport"] == "stdio"]
    lines.append(f"Проверил погоду для {len(ws)} вариантов города. "
                 f"Успешных внешних ответов: {sum(x['external_success'] is True for x in ws)}.")
    lines.append("Некорректные типы аргументов проверены на уровне MCP-схемы. "
                 "Ошибка валидации является ожидаемым результатом, а не успешным вычислением.")
    lines += ["", "## Транспорты", "",
              "| Критерий | stdio | streamable-http |", "|---|---|---|",
              "| Способ соединения | Локальные stdin/stdout дочернего процесса | HTTP-запросы на MCP endpoint |",
              "| Где используется | Локальный клиент и subprocess | Отдельный сервер, подключаемый по URL |",
              "| Масштабируемость | Привязан к жизненному циклу процессов | Можно размещать как отдельный сетевой сервис |"]
    for metric, label in (("handshake_ms", "Замер соединения, среднее, мс"),
                          ("tool_ms", "Замер вызова add, среднее, мс")):
        values = {}
        for transport in ("stdio", "streamable-http"):
            v = [r[metric] for r in transports if r["transport"] == transport and not r["error"]]
            values[transport] = f"{mean(v):.2f}" if v else "не измерено"
        lines.append(f"| {label} | {values['stdio']} | {values['streamable-http']} |")
    lines += ["", "Эти цифры относятся только к локальному Mac и конкретным пяти повторам. "
              "Они не подтверждают масштабируемость под нагрузкой.", "",
              "## MCP-агент", "",
              "| Эксперимент | Инструменты | Ресурсы в контексте | Итог |",
              "|---|---|---|---|"]
    for r in agent:
        answer = "заблокировано" if r["blocked"] else "ошибка" if r["error"] else "ответ получен"
        lines.append(f"| {r['experiment']} | {r['tools_used'] or '-'} | "
                     f"{r['resources_passed'] or '-'} | {answer} |")
    lines += ["", "## Теория", "",
              "**Prompt** возвращает готовые инструкции для модели. Я использую его, когда нужно менять способ объяснения, "
              "не добавляя процедурный код.", "",
              "**Resource** отдаёт данные по URI. Я использую его для подмешивания фактов из Markdown, "
              "например списка экскурсий, который можно изменить без изменения агента.", "",
              "**Tool** выполняет действие или вычисление со схемой аргументов. В моей работе это сложение, "
              "перевод температуры и запрос погоды.", "",
              "**stdio** удобен для локального процесса с одним клиентом. "
              "**streamable-http** полезен для отдельно работающего сервиса и сетевых клиентов. "
              "При этом удалённая публикация требует отдельной аутентификации и защиты.", "",
              "**MCP и обычный API:** MCP предоставляет единый способ обнаружить инструменты, ресурсы и промпты "
              "и описывает схемы вызовов. Обычный REST API может делать те же действия, но клиенту обычно "
              "нужно вручную описывать каждую интеграцию. MCP не заменяет проверку ошибок и прав доступа.", "",
              "## Ограничения", "",
              "Запуски с ошибками перечислены в CSV. Наличие `PASS` зависит от реальных результатов. "
              "Я не подменяю сетевые вызовы заготовленными ответами.", "",
              f"Выполнялись вызовы LLM: **{'да' if live_llm else 'нет'}**.", ""]
    (ROOT / "report.md").write_text("\n".join(lines), encoding="utf-8")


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

    save_csv("prompt_experiments.csv", prompt_rows,
             ["version", "category", "topic", "mcp_prompt", "model_answer", "latency_ms", "error"])
    save_csv("resource_experiments.csv", resource_rows,
             ["variant", "resource_uri", "resource_text", "model_answer", "latency_ms", "error"])
    save_csv("tool_experiments.csv", tool_rows,
             ["transport", "tool", "case", "arguments", "output", "latency_ms", "protocol_error", "external_success", "error"])
    save_csv("transport_experiments.csv", transport_rows,
             ["transport", "repeat", "handshake_ms", "tool_ms", "answer", "error"])
    save_csv("agent_experiments.csv", agent_rows,
             ["experiment", "prompt_version", "user_input", "resources_passed", "answer", "tools_used", "latency_ms", "blocked", "error", "weather_external_success"])
    save_csv("middleware_events.csv", events, ["experiment", "hook", "blocked", "detail"])
    status = build_status(prompt_rows, resource_rows, tool_rows, transport_rows, agent_rows, events, live)
    save_csv("dz6_status.csv", status, ["task", "name", "status", "evidence"])
    write_report(prompt_rows, resource_rows, tool_rows, transport_rows, agent_rows, status, live_llm=live)
    print("Итог:", [(r["task"], r["status"]) for r in status])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MCP Experiments")
    parser.add_argument("--live", action="store_true", help="Реальные запросы через OpenRouter")
    args = parser.parse_args()
    load_project_env()
    asyncio.run(execute(live=args.live))
