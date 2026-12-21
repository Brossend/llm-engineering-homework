# ДЗ 4. QA-агент с памятью

[Ноутбук](Практика_1_Agent_Middleware_решение.ipynb) · [Отчёт](report.md) · [Результаты](results/)

Для запуска использованы Python 3.12, langchain 1.7.1, langgraph 1.3.5, langchain-gigachat 0.5.1, pandas и python-dotenv.

В корневом `.env` нужны `GIGACHAT_CREDENTIALS`, `GIGACHAT_MODEL=GigaChat-2` и `RUN_LIVE=1`. Запускайте ячейки последовательно. На седьмом запросе проверьте название, серьёзность и шаги воспроизведения. Следующая ячейка запросит решение.

- `approve` добавляет запись в локальный `results/demo_bugs.json`.
- `reject` оставляет файл без изменений.

При повторном запуске обновляются `dz4_dialogue.csv` и `dz4_status.csv`. В `dz4_approve.csv` сохранён отдельный тест с одобрением. Память диалога очищается при перезапуске ядра.
