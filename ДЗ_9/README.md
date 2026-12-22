# ДЗ 9. Оптимизация промптов с GEPA

[Ноутбук](Практика_GEPA_решение.ipynb) и [отчёт](report.md) сравнивают Gemini и OpenRouter на задачах AIME. В `data/` лежат 72 задачи для поиска инструкции, 18 для отбора кандидатов и 30 для независимого теста. Проверка засчитывает совпадение целого ответа с эталоном.

## Проверка без API

Из папки `ДЗ_9` в окружении с зависимостями из `requirements_dz9.txt` выполните

```bash
python -m pytest -q
python run_experiments.py --mode report
```

Метрики строятся по ответам в `results/evaluations/`. Тексты инструкций находятся в `results/prompts/`. Для Gemini heavy использован [кандидат № 8](results/gepa_logs/gemini_heavy_seed0/candidate_tree.html), помеченный GEPA как Best на момент остановки. Статистика четырёх сессий сохранена в [session_stats.json](results/gepa_logs/gemini_heavy_seed0/session_stats.json).

## Запуск с API

Ключи `GEMINI_API_KEY` и `OPENROUTER_API_KEY` читаются из корневого `.env`. Для новой оптимизации нужен свободный номер seed. Количество запросов зависит от стратегии и числа повторных попыток.

```bash
python run_experiments.py --mode plan
python run_experiments.py --mode optimize --provider gemini --strategy medium --seed 1 --confirm-api --confirm-high-cost
```

Для второй стратегии укажите `--strategy heavy`. Режим `resume` продолжает оценку сохранённого промпта с первой незавершённой задачи. Режим `repeat` повторяет тест фиксированной инструкции без нового подбора. Оба режима используют уже записанные ответы соответствующего запуска.

```bash
python run_experiments.py --mode repeat --provider gemini --strategy medium --seed 0 --confirm-api
python run_experiments.py --mode report
```
