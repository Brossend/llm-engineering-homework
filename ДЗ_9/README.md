# ДЗ 9. Оптимизация математических промптов GEPA

Решение на базе ноутбука преподавателя «Улучшение промптов-Gepa.ipynb».

Структура: `run_experiments.py` (CLI), `src/` (датасеты, модели, оценивание, отчёт), `tests/`, `Практика_GEPA_решение.ipynb` (открывается без API), `results/` (появляются **только после выполнения**).

## Данные

- `AI-MO/aimo-validation-aime`: все **90** математических задач. Детерминированное разбиение: **72 train + 18 validation**. Это весь исходный набор, ни одна задача не выброшена.
- `MathArena/aime_2025`: **30** отдельных задач только для финальной оценки. Без множителей `*5`. Задачи test не передаются оптимизатору.
- Разбиение фиксируется в `data/manifest.json`, сохраняются локальные JSONL. Подготовка скачивает датасеты с Hugging Face, но **не вызывает платные LLM**.

Datasets and attribution: https://huggingface.co/datasets/AI-MO/aimo-validation-aime (Apache-2.0); https://huggingface.co/datasets/MathArena/aime_2025 (CC BY-NC-SA-4.0).

## Окружение macOS, Python 3.11

```bash
cd ~/DZ/ДЗ_9
/opt/homebrew/bin/python3.11 -m venv .venv_gepa
source .venv_gepa/bin/activate
python -m pip install -r requirements_dz9.txt
python -m pytest -q
python run_experiments.py --mode prepare
python run_experiments.py --mode plan
python run_experiments.py --mode report
```

Ключи: корневой `~/DZ/.env` (`OPENROUTER_API_KEY`, `GEMINI_API_KEY`). В `.env.example` только названия. Можно заменить прямой Google API на прямой OpenAI (`OPENAI_API_KEY`). Нельзя считать двумя разными провайдерами два модельных ID, если оба идут через OpenRouter.

## Эксперименты: один за раз

Перед любыми затратами проверь **реальную цену моделей, баланс и квоты** у провайдеров. `plan` выводит приблизительную нагрузку, НЕ гарантированный бюджет. GEPA `auto=medium/heavy` может делать тысячи дорогостоящих вызовов. Флаги подтверждения защищают от **случайного запуска**, но НЕ ограничивают расход в долларах.

```bash
# Базовая оценка (не обучение):
python run_experiments.py --mode baseline --provider openrouter --confirm-api
python run_experiments.py --mode baseline --provider gemini --confirm-api

# GEPA: стратегия medium, первый независимый seed для OpenRouter:
python run_experiments.py --mode optimize --provider openrouter --strategy medium --seed 0 --confirm-api --confirm-high-cost
# Затем при наличии бюджета: heavy, второй provider, seed=1 для оценки стабильности.
# Каждая комбинация provider × strategy × seed - отдельный запуск.

# Пересобрать сводку офлайн:
python run_experiments.py --mode report --report-providers openrouter gemini
```

Поддерживаются провайдеры: `openrouter`, `gemini`, `openai_direct`.

**Повторный запуск:** результаты GEPA сохраняются в `results/prompts/` сразу после обучения. Если обучение завершилось, но оценка была прервана, используй `--mode resume` с теми же `--provider`, `--strategy`, `--seed`, `--confirm-api`. Кеш ответов пишется на каждую задачу в `results/evaluations/`, повторные успешные ответы пропускаются. Если оборвалась сама оптимизация GEPA до сохранения программы, полностью автоматического возобновления нет: проверь бюджет перед новым запуском.

**Итоговый статус:** `results/dz9_status.csv` имеет 4 `INCOMPLETE`, пока не собраны реальные эксперименты. Не присваивать PASS вручную. `report.md` создаётся офлайн из данных. Для PASS задания 3 добавь отдельный файл `results/manual_prompt_analysis.md` (не менее 300 символов конкретного разбора реальных промптов).

## Честность сравнения

- Используется точное совпадение конечного целого ответа 0..999; строка с дополнительным текстом не проходит строгий парсер. Это **строгая метрика формата и правильности**, а не семантическая оценка рассуждений.
- GEPA получает rich feedback с правильным ответом и эталонным решением только для train/val.
- Train accuracy показывает качество на встречавшихся задачах, test accuracy на невидимых для оптимизатора задачах.
- Стабильность сравниваем минимум на двух независимых seed. Если бюджет не позволяет, честно пишем `INCOMPLETE`.
- Стратегии `auto=medium` и `auto=heavy` используют реальные пресеты DSPy. Не подменять их искусственными бюджетами и не занижать обучающую выборку ради PASS.
- Записанное число вызовов метрики и время обучения не включают последующие оценки; вызовы reflection LM считать отдельно по логам провайдера при наличии.
- Публичные задачи AIME могли быть в предобучении моделей, поэтому «невидимый для оптимизатора» не равно «никогда не встречавшийся модели».

## Источники API

- https://dspy.ai/api/optimizers/GEPA/overview/
- https://github.com/stanfordnlp/dspy/blob/main/docs/docs/diving-deeper/gepa-in-depth.md
- https://dspy.ai/getting-started/installation/
