# ДЗ 6. MCP Experiment Lab

[Форк с логом make agent](https://github.com/Brossend/agent_top_AI) · [Задание](https://github.com/Marakya/agent_top_AI) · [Ноутбук](Практика_MCP_решение.ipynb) · [Отчёт](report.md) · [Таблицы](results/)

Сервер FastMCP предоставляет шаблон `explain_topic`, три Markdown-ресурса и три инструмента. Клиент LangChain использует сервер через stdio. Для сравнения транспортов скрипт дополнительно запускает Streamable HTTP на свободном локальном порту.

## Запуск из папки ДЗ_6

Используйте окружение Python 3.11 или 3.12 на диске E.

```powershell
python -m pip install -r requirements_dz6.txt
python -m unittest discover -s tests -v
python run_experiments.py
```

Последняя команда проверяет сервер и обращается к Open-Meteo. Результаты записываются в `results/server_only/`. Для запуска с моделью задайте `OPENROUTER_API_KEY` в корневом `.env` и выполните `python run_experiments.py --live`. Этот режим обновляет основные CSV в `results/` и расходует токены.

По умолчанию ноутбук читает готовые таблицы. Для полного запуска из ноутбука задайте `RUN_LIVE=1` в окружении ядра.

## Сервер для MCP Inspector

В PowerShell выполните следующие команды и подключитесь к `http://127.0.0.1:8765/mcp` через Streamable HTTP.

```powershell
$env:MCP_TRANSPORT = "http"
python mcp-server.py
```

Для stdio используйте `MCP_TRANSPORT=stdio`. В этом режиме клиент сам запускает дочерний процесс.
