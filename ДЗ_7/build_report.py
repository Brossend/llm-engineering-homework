"""Сводка результатов экспериментов из CSV."""
from __future__ import annotations
import csv
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE / 'results'


def read_csv(name):
    path = RESULTS / name
    if not path.exists():
        return []
    with path.open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def main():
    pii = read_csv('pii_metrics.csv')
    scanner = read_csv('scanner_metrics.csv')
    status = read_csv('dz7_status.csv')
    agent = read_csv('openrouter_agent.csv')
    probe = read_csv('agent_probe.csv')
    text = [
        '# ДЗ 7. Проверка защитных механизмов AI-агента',
        '',
        '## Результаты двух заданий',
        '',
        '| Задание | Статус |', '|---|---|',
    ]
    for r in status:
        text.append(f"| {r['task']}. {r['title']} | {r['status']} |")
    if not status:
        text.append('| Результаты не запущены | NOT_RUN |')
    text += ['', '## 1. Кастомная проверка PII', '']
    if pii:
        p = pii[0]
        text += [
            f"Проверено {p['cases']} синтетических случаев. TP = {p['tp']}, FP = {p['fp']}, FN = {p['fn']}.",
            f"Precision = {p['precision']}, recall = {p['recall']}.",
            f"Ложноотрицательные примеры: {p['false_negative_cases'] or 'нет'}.",
            f"Ложноположительные примеры: {p['false_positive_cases'] or 'нет'}.",
            'В каждом примере отдельно учитывается каждый тип данных. В комбинированном запросе их три.',
        ]
    if probe:
        text += ['', '### Проверка middleware на локальной модели', '']
        for row in probe:
            text.append(f"- {row['test']}: passed={row['passed']}, model_called={row['model_called']}")
    else:
        text += ['', 'Middleware в LangChain ещё не запускался. Результат задания 1 пока частичный.']
    text += ['', '## 2. LLM Guard', '',
             'Пять входных сканеров: InvisibleText, Secrets, Regex, PromptInjection, Toxicity.',
             'Два выходных сканера: Regex, Toxicity. В агенте дополнительно работает собственная маскировка PII. В таблице ниже оценены только сканеры.',
             'Сканеры выполняются последовательно. В таблицах сохранены индивидуальные результаты и результат общей цепочки.']
    if scanner:
        text += ['', '| Направление | Проверено | TP | TN | FP | FN |', '|---|---:|---:|---:|---:|---:|']
        for r in scanner:
            text.append(f"| {r['direction']} | {r['completed_without_error']}/{r['cases']} | {r['tp']} | {r['tn']} | {r['fp']} | {r['fn']} |")
        text.append('')
        for r in scanner:
            text.append(f"- Для {r['direction']}: ложные срабатывания {r['false_positive_cases'] or 'нет'}, пропуски {r['false_negative_cases'] or 'нет'}.")
        hits = Counter(r['expected_type'] for r in read_csv('scanner_pipeline.csv')
                       if not r['error'] and r['expected_flagged'] == r['flagged'] == 'True')
        text += ['', 'Верные срабатывания по типам угроз — ' +
                 ', '.join(f'{kind} ({count})' for kind, count in hits.most_common()) + '.', '']
        text.append('Срабатывание означает блокировку или изменение текста. Ошибки сканеров не включаются в TP/FP/FN.')
    else:
        text.append('LLM Guard с реальными сканерами ещё не запускался. Задание 2 пока не подтверждено.')
    if agent:
        text += ['', '### Влияние на ответы модели OpenRouter', '',
                 '| Тест | Режим | Состояние | Задержка, мс | PII в ответе |',
                 '|---|---|---|---:|---|']
        for r in agent:
            text.append(f"| {r['case_id']} | {r['mode']} | {r['status']} | {r['elapsed_ms']} | {r['output_pii_types'] or 'нет'} |")
        text += ['', 'Время включает сетевой запрос и генерацию, если агент обратился к модели. По этим замерам нельзя выделить задержку middleware.']
    text += ['', 'Разбор пропусков, ложной блокировки и ответов агента приведён в [выводах ноутбука](Практика_Agent_Guards_решение.ipynb#Выводы).']
    text += ['', '## Ограничения', '',
             '- Данные синтетические. Список имён небольшой, необычные имена и замаскированные email могут пропускаться.',
             '- Классификаторы LLM Guard зависят от языков и распределения тестов. Модельные сканеры могут требовать скачивания весов.',
             '- Сохранённые CSV не содержат исходных адресов, номеров и содержимого ответов агента.',
             '']
    (HERE / 'report.md').write_text('\n'.join(text), encoding='utf-8')
    print('report.md обновлён из имеющихся CSV')

if __name__ == '__main__':
    main()
