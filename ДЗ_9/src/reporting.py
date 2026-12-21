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
        writer = csv.DictWriter(f, fieldnames=fieldnames)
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
                             'train_accuracy': accuracy['train'],
                             'val_accuracy': accuracy['val'],
                             'test_accuracy': accuracy['test'],
                             'train_test_gap': (accuracy['train'] - accuracy['test']) if accuracy['train'] is not None and accuracy['test'] is not None else None,
                             **features})
    summary_fields = ['run_id','provider','student_model','strategy','seed','complete',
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
    result_count = sum(1 for p in providers for strategy in ('medium','heavy') for seed in seeds
                       if any(r['run_id']==f'{p}_{strategy}_seed{seed}' and r['test_accuracy'] is not None for r in runs))
    expected = len(providers)*2*len(seeds)
    providers_distinct = len(set(providers)) >= 2 and 'openrouter' in providers and any(p in providers for p in ('gemini','openai_direct'))
    baseline = []
    for provider in providers:
        for split, count in (('train',72),('val',18),('test',30)):
            rows = read_csv(RESULTS / 'evaluations' / f'baseline_{provider}_{split}.csv')
            baseline.append({'provider':provider,'split':split,'accuracy':calc_accuracy(rows) if len(rows)==count else None,'questions':len(rows)})
    manual_path = RESULTS / 'manual_prompt_analysis.md'
    manual_ready = manual_path.exists() and len(manual_path.read_text(encoding='utf-8').strip()) >= 300
    baseline_done = all(b['accuracy'] is not None for b in baseline)
    has_second_provider_eval = any(r['provider'] != 'openrouter' and r['test_accuracy'] is not None for r in runs)
    has_stability = any(s['stability_supported'] for s in stability)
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
      '3_prompt_analysis': len({r['provider'] for r in runs}) >= 2 and all(r['characters'] > 0 for r in runs) and manual_ready,
      '4_holdout_generalization': has_holdout_eval,
    }
    write_csv(RESULTS/'dz9_status.csv', [
        {'task':task,'status':'PASS' if ok else 'INCOMPLETE'} for task,ok in criteria.items()],
        ['task','status'])
    lines = ['# ДЗ 9. GEPA: анализ реальных экспериментов', '',
             'Оптимизировал математические промпты на AI-MO AIME 2022-2024 (72 train, 18 val).',
             'Для независимой проверки использовал 30 уникальных задач MathArena AIME 2025.',
             'Тестовый набор не передавался GEPA при подборе промпта.', '',
             '## Статус заданий', '',
             '| Задание | Статус |', '|---|---|']
    lines += [f'| {k} | {"PASS" if v else "INCOMPLETE"} |' for k,v in criteria.items()]
    lines += ['', '## Базовая модель без оптимизации', '',
              '| Провайдер | Выборка | Вопросов записано | Точность |', '|---|---|---:|---:|']
    for b in baseline:
        lines.append(f'| {b["provider"]} | {b["split"]} | {b["questions"]} | {b["accuracy"] if b["accuracy"] is not None else "нет данных"} |')
    lines += ['', '## Эксперименты', '',
              '| Провайдер | Стратегия | Seed | Train | Val | Test | Время обучения, с | Вызовов метрики |',
              '|---|---|---:|---:|---:|---:|---:|---:|']
    def fmt(v): return f'{v:.1%}' if isinstance(v,float) else 'нет данных'
    for r in runs:
        lines.append(f'| {r["provider"]} | {r["strategy"]} | {r["seed"]} | {fmt(r["train_accuracy"])} | {fmt(r["val_accuracy"])} | {fmt(r["test_accuracy"])} | {float(r["training_seconds"]):.1f} | {r["metric_calls"]} |')
    if not runs: lines.append('| - | - | - | - | - | - | - | - |')
    lines += ['', '## Стабильность (разные seed)', '',
              '| Провайдер | Стратегия | Прогонов | Средняя точность Test | Стандартное отклонение |',
              '|---|---|---:|---:|---:|']
    for s in stability:
        lines.append(f'| {s["provider"]} | {s["strategy"]} | {s["repetitions"]} | {fmt(s["test_mean"])} | {s["test_stdev"] if s["test_stdev"] is not None else "недостаточно повторов"} |')
    if not stability: lines.append('| - | - | - | - | - |')
    lines += ['', '## Полученные инструкции', '',
              'Полные тексты сохранены в `results/prompts/`. Ниже приведены измеримые свойства.',
              'Ручной сравнительный анализ требуется в `results/manual_prompt_analysis.md` (отсутствие считается INCOMPLETE).', '',
              '| Провайдер | Стратегия | Seed | Символов | Слов | Нумерованных шагов | Проверка ответа |',
              '|---|---|---:|---:|---:|---:|---|']
    for r in runs:
        lines.append(f'| {r["provider"]} | {r["strategy"]} | {r["seed"]} | {r["characters"]} | {r["words"]} | {r["numbered_steps"]} | {"да" if r["mentions_verification"] else "нет"} |')
    if not runs: lines.append('| - | - | - | - | - | - | - |')
    lines += ['', '## Выводы и ограничения', '',
              'Результаты приведены только для завершённых прогонов. Отсутствующие эксперименты не оцениваются как 0%.',
              'Train/val используются в оптимизации и отборе промпта, Test не использовался.',
              'Успешность на тесте может отражать знание публичных задач из предобучения модели, а не только качество инструкций.',
              'Разные модели имеют разную скорость и стоимость: сравнение провайдеров не изолирует влияние одной только формулировки.',
              'Число вызовов метрики не равно числу всех API-запросов, включая reflection LM и дополнительные оценки.',
              'Задание по стабильности требует повторных независимых запусков с разными seed; один прогон не достаточен.', '']
    report_path = ROOT / 'report.md'
    manual_marker = '## Итоговые выводы студента'
    preserved_tail = None
    if report_path.exists():
        existing_text = report_path.read_text(encoding='utf-8')
        if manual_marker in existing_text:
            preserved_tail = existing_text[existing_text.index(manual_marker):]

    if preserved_tail is not None:
        lines += [preserved_tail.rstrip(), '']
    else:
        lines += ['## Что нужно дописать после экспериментов', '',
                  'Добавить краткую ручную оценку стиля инструкций: детализация, формат, примеры, универсальность и признаки переобучения.',
                  'Не делать выводов о превосходстве модели, если данных для сравнения недостаточно.', '']
    report_path.write_text('\n'.join(lines), encoding='utf-8')
    return {'runs':len(runs),'expected':expected,'status':criteria}
