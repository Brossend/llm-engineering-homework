# ДЗ 8. Тестирование LLM с Giskard

[Ноутбук](Практика_Giskard_решение.ipynb) сравнивает GPT-4o mini и Llama 3.1 8B Instruct на вопросах по регламентам QA Lab. Ответы, метрики и HTML-отчёты Giskard находятся в `results/`.

## Проверка сохранённых результатов

Из папки `ДЗ_8` в окружении Python 3.11 с зависимостями из `requirements_dz8.txt` можно запустить тесты и обновить [сводку](report.md) без обращений к API.

```bash
python -m unittest discover -s tests -v
python build_report.py
```

## Повторный запуск экспериментов

Для экспериментов нужен `OPENROUTER_API_KEY` в корневом `.env`. Параметры моделей приведены в `.env.example`. Запросы к моделям могут быть платными. Вызовы модели-судьи Giskard учитываются отдельно от лимита клиента.

```bash
python -m pip install -r requirements_dz8.txt
python run_experiments.py --phase estimate
python run_experiments.py --phase baseline --model a
python run_experiments.py --phase baseline --model b
python run_experiments.py --phase custom
python run_experiments.py --phase scan --model a
python run_experiments.py --phase scan --model b
python build_report.py
```
