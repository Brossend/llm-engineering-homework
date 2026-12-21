# ДЗ 7. Защита агента

В [ноутбуке](Практика_Agent_Guards_решение.ipynb) разобраны два эксперимента на синтетических данных. [Сводка](report.md) строится по CSV из `results/`.

1. Функция `mask_pii` в `src/pii.py` маскирует имена, email, телефоны, номера карт и паспортов. В `src/middleware.py` она вызывается до передачи сообщений модели и после получения ответа.
2. LLM Guard проверяет запрос пятью сканерами и ответ двумя. При блокировке цепочка останавливается. В `scanner_pipeline.csv` сохранены результаты цепочки без собственной маскировки, в `openrouter_agent.csv` сравниваются обычный агент и агент с обоими видами защиты.

## Запуск из папки ДЗ_7

```bash
python -m unittest discover -s tests -v
python run_experiments.py --offline
```

Эти команды проверяют правила PII и обновляют только `pii_cases.csv` и `pii_metrics.csv`.

```bash
python -m pip install -r requirements_dz7.txt
python run_experiments.py --live
python build_report.py
```

Режим `--live` запускает LLM Guard и тесты middleware на локальной модели LangChain. При первом запуске сканеры загружают веса моделей. Если `results/openrouter_agent.csv` уже существует, скрипт читает его без запросов к API. Для нового сравнения нужно переместить этот файл и указать `OPENROUTER_API_KEY` в корневом `.env`. По умолчанию используется `openai/gpt-4o-mini`.
