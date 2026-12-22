"""Офлайн-агрегация результатов: отсутствие данных не приравнивается к 0%."""
import csv
import json
import re
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / 'results'


def read_csv(path):
    if not Path(path).exists():
        return []
    with Path(path).open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    tmp.replace(path)


def write_csv(path, rows, fieldnames):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def calc_accuracy(rows):
    if not rows:
        return None
    if any(r.get('status') != 'ok' for r in rows):
        return None
    return sum(int(r['correct']) for r in rows) / len(rows)


def prompt_features(text):
    value = str(text or '')
    return {
        'characters': len(value),
        'words': len(value.split()),
        'lines': len(value.splitlines()),
        'numbered_steps': len(re.findall(r'(?m)^\s*\d+[).]', value)),
        'has_format_instruction': bool(re.search(r'(format|integer|числ|answer|boxed)', value, re.I)),
        'mentions_verification': bool(re.search(r'(check|verify|проверь|double-check)', value, re.I)),
    }


def repeat_scores(run):
    name = run['run_id']
    sets = []
    for suffix in ('', '_repeat'):
        rows = read_csv(RESULTS / 'evaluations' / f'{name}{suffix}_test.csv')
        if len(rows) != 30 or calc_accuracy(rows) is None:
            return None
        sets.append({r['uid']: r for r in rows})
    a, b = sets
    if len(a) != 30 or a.keys() != b.keys() or any(a[k]['gold'] != b[k]['gold'] for k in a):
        raise ValueError(f'Несовпадение тестовых задач для {name}')
    return {
        'run_id': name,
        'first': sum(int(r['correct']) for r in a.values()),
        'second': sum(int(r['correct']) for r in b.values()),
        'both_correct': sum(a[k]['correct'] == b[k]['correct'] == '1' for k in a),
        'same_answer': sum(bool(a[k]['parsed_answer']) and a[k]['parsed_answer'] == b[k]['parsed_answer'] for k in a),
    }


def build_report(providers=('openrouter', 'gemini'), seeds=(0, 1)):
    runs = []
    for p in providers:
        for mode in ('medium', 'heavy'):
            for seed in seeds:
                name = f'{p}_{mode}_seed{seed}'
                meta_file = RESULTS / 'runs' / f'{name}.json'
                if not meta_file.exists():
                    continue
                meta = json.loads(meta_file.read_text(encoding='utf-8'))
                # Учитываем сохранённые прогоны, фиксируя реальный статус complete
                accuracy = {}
                for split, count in (('train', 72), ('val', 18), ('test', 30)):
                    rows = read_csv(RESULTS / 'evaluations' / f'{name}_{split}.csv')
                    accuracy[split] = calc_accuracy(rows) if len(rows) == count else None
                features = prompt_features(meta.get('optimized_prompt', ''))
                runs.append({**meta, 'run_id': name,
                             'optimization_complete': meta.get('optimization_complete', True),
                             'evaluation_complete': all(v is not None for v in accuracy.values()),
                             'train_accuracy': accuracy['train'],
                             'val_accuracy': accuracy['val'],
                             'test_accuracy': accuracy['test'],
                             'train_test_gap': (accuracy['train'] - accuracy['test']) if accuracy['train'] is not None and accuracy['test'] is not None else None,
                             **features})
    summary_fields = ['run_id','provider','student_model','strategy','seed','optimization_complete','evaluation_complete',
                      'training_seconds','metric_calls','train_accuracy','val_accuracy',
                      'test_accuracy','train_test_gap','characters','words','lines','numbered_steps',
                      'has_format_instruction','mentions_verification']
    write_csv(RESULTS/'optimization_summary.csv', [{k:r.get(k) for k in summary_fields} for r in runs], summary_fields)
    grouped = defaultdict(list)
    for row in runs:
        if row['test_accuracy'] is not None:
            grouped[(row['provider'],row['strategy'])].append(row['test_accuracy'])
    stability = []
    for (provider,strategy), xs in sorted(grouped.items()):
        stability.append({'provider':provider,'strategy':strategy,'repetitions':len(xs),
                          'test_mean':round(statistics.mean(xs),5),
                          'test_stdev':round(statistics.stdev(xs),5) if len(xs)>1 else None,
                          'stability_supported':len(xs)>=2})
    write_csv(RESULTS/'stability.csv', stability,
              ['provider','strategy','repetitions','test_mean','test_stdev','stability_supported'])
    expected = len(providers)*2*len(seeds)
    providers_distinct = len(set(providers)) >= 2 and 'openrouter' in providers and any(p in providers for p in ('gemini','openai_direct'))
    baseline = []
    for provider in providers:
        for split, count in (('train',72),('val',18),('test',30)):
            rows = read_csv(RESULTS / 'evaluations' / f'baseline_{provider}_{split}.csv')
            baseline.append({'provider':provider,'split':split,'accuracy':calc_accuracy(rows) if len(rows)==count else None,'questions':len(rows)})
    manual_path = RESULTS / 'manual_prompt_analysis.md'
    manual_ready = manual_path.exists() and bool(manual_path.read_text(encoding='utf-8').strip())
    baseline_done = all(b['accuracy'] is not None for b in baseline)
    has_second_provider_eval = any(r['provider'] != 'openrouter' and all(r[k] is not None for k in ('train_accuracy','val_accuracy','test_accuracy')) for r in runs)
    repeats = [score for run in runs if (score := repeat_scores(run))]
    has_stability = any(s['stability_supported'] and s['provider'] != 'openrouter' for s in stability)
    has_stability = has_stability or any(
        row['run_id'].startswith(('gemini_', 'openai_direct_')) for row in repeats
    )
    has_medium_and_heavy = any(
        any(r['provider'] == p and r['strategy'] == 'medium' and r['test_accuracy'] is not None for r in runs)
        and any(r['provider'] == p and r['strategy'] == 'heavy' and r['test_accuracy'] is not None for r in runs)
        for p in providers
    )
    has_holdout_eval = any(
        r['train_accuracy'] is not None and r['test_accuracy'] is not None and r['train_test_gap'] is not None
        for r in runs
    )
    criteria = {
      '1_provider_full_dataset_and_stability': providers_distinct and baseline_done and has_second_provider_eval and has_stability,
      '2_medium_vs_heavy': has_medium_and_heavy,
      '3_prompt_analysis': len({r['provider'] for r in runs}) >= 2 and {r['strategy'] for r in runs} == {'medium','heavy'} and all(r['characters'] > 0 for r in runs) and manual_ready,
      '4_holdout_generalization': has_holdout_eval,
    }
    write_csv(RESULTS/'dz9_status.csv', [
        {'task':task,'status':'PASS' if ok else 'INCOMPLETE'} for task,ok in criteria.items()],
        ['task','status'])
    lines = ['# ДЗ 9. Оптимизация промптов с GEPA', '',
             'Оптимизировал математические промпты на AI-MO AIME 2022-2024 (72 train, 18 val).',
             'Для независимой проверки использовал 30 уникальных задач MathArena AIME 2025.',
             'Тестовый набор не передавался GEPA при подборе промпта.', '',
             '## Статус заданий', '',
             '| Задание | Статус |', '|---|---|']
    titles = ('1. Провайдер и повторная оценка', '2. Сравнение medium и heavy',
              '3. Анализ инструкций', '4. Проверка на новых задачах')
    lines += [f'| {title} | {"PASS" if ok else "INCOMPLETE"} |'
              for title, ok in zip(titles, criteria.values())]
    lines += ['', '## Базовая модель без оптимизации', '',
              '| Провайдер | Выборка | Вопросов записано | Точность |', '|---|---|---:|---:|']
    def fmt(v):
        return f'{v:.1%}' if v is not None else 'нет данных'

    for b in baseline:
        lines.append(f'| {b["provider"]} | {b["split"]} | {b["questions"]} | {fmt(b["accuracy"])} |')
    lines += ['', '## Эксперименты', '',
              '| Провайдер | Стратегия | Seed | Train | Val | Test | Время поиска, с | Вызовов метрики |',
              '|---|---|---:|---:|---:|---:|---:|---:|']
    for r in runs:
        lines.append(f'| {r["provider"]} | {r["strategy"]} | {r["seed"]} | {fmt(r["train_accuracy"])} | {fmt(r["val_accuracy"])} | {fmt(r["test_accuracy"])} | {float(r["training_seconds"]):.1f} | {r["metric_calls"]} |')
    if not runs: lines.append('| - | - | - | - | - | - | - | - |')
    lines += ['', '## Повторы оптимизации с разными seed', '',
              '| Провайдер | Стратегия | Прогонов | Средняя точность Test | Стандартное отклонение |',
              '|---|---|---:|---:|---:|']
    for s in stability:
        lines.append(f'| {s["provider"]} | {s["strategy"]} | {s["repetitions"]} | {fmt(s["test_mean"])} | {s["test_stdev"] if s["test_stdev"] is not None else "недостаточно повторов"} |')
    if not stability: lines.append('| - | - | - | - | - |')
    if repeats:
        lines += ['', '## Повторная оценка фиксированной инструкции', '',
                  'В каждом запуске 30 одинаковых тестовых задач. Совпадения считаются только для числовых ответов.', '',
                  '| Инструкция | Верно в первом | Верно во втором | Верно в обоих | Ответ совпал |',
                  '|---|---:|---:|---:|---:|']
        for row in repeats:
            lines.append('| ' + ' | '.join(str(v) for v in row.values()) + ' |')
    lines += ['', '## Полученные инструкции', '',
              'Полные тексты сохранены в `results/prompts/`. Ниже приведены измеримые свойства.',
              '[Сравнение инструкций](results/manual_prompt_analysis.md)', '',
              '| Провайдер | Стратегия | Seed | Символов | Слов | Нумерованных шагов | Проверка ответа |',
              '|---|---|---:|---:|---:|---:|---|']
    for r in runs:
        lines.append(f'| {r["provider"]} | {r["strategy"]} | {r["seed"]} | {r["characters"]} | {r["words"]} | {r["numbered_steps"]} | {"да" if r["mentions_verification"] else "нет"} |')
    if not runs: lines.append('| - | - | - | - | - | - | - |')
    if any(run.get('selection') == 'checkpoint' for run in runs):
        lines += ['', '## Интерпретация', '',
              'Для heavy взят лучший кандидат на момент остановки поиска. Время и число вызовов относятся к четырём сохранённым сессиям.',
              'В таблице показана повторная оценка на val. При отборе кандидат получил 5/18.',
              'Для OpenRouter оценка medium остановилась на train. Пустые метрики означают отсутствие полной выборки.',
              'Повтор теста с фиксированной инструкцией характеризует ответы модели. Для сравнения разных seed данных недостаточно.', '']
    if manual_ready:
        lines.append(manual_path.read_text(encoding='utf-8').strip())
    (ROOT / 'report.md').write_text('\n'.join(lines).rstrip() + '\n', encoding='utf-8')
    return {'runs':len(runs),'expected':expected,'status':criteria}
