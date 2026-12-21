"""Воспроизводимое разбиение исходных датасетов без утечки holdout."""
import hashlib
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'


def hash_problem(problem):
    return hashlib.sha256(' '.join(str(problem).split()).encode()).hexdigest()


def split_records(train_source, test_source, seed=42, train_fraction=0.8):
    if not 0 < train_fraction < 1:
        raise ValueError('train_fraction должна быть между 0 и 1')
    rows = []
    for idx, raw in enumerate(train_source):
        row = {
            'uid': f'aimo-{raw.get("id", idx)}',
            'problem': str(raw['problem']),
            'answer': str(raw['answer']),
            'solution': str(raw.get('solution', '')),
            'source': 'AI-MO/aimo-validation-aime',
        }
        rows.append(row)
    if len(rows) != 90:
        raise ValueError(f'Ожидались все 90 задач AI-MO, найдено {len(rows)}')
    hashes = [hash_problem(row['problem']) for row in rows]
    if len(set(hashes)) != len(hashes):
        raise ValueError('В источнике повторяются условия задач; проверь датасет')
    random.Random(seed).shuffle(rows)
    n = int(len(rows) * train_fraction)
    train, val = rows[:n], rows[n:]
    test = []
    for idx, raw in enumerate(test_source):
        test.append({
            'uid': f'aime2025-{raw.get("problem_idx", idx)}',
            'problem': str(raw['problem']),
            'answer': str(raw['answer']),
            'solution': '',
            'source': 'MathArena/aime_2025',
        })
    if len(test) != 30:
        raise ValueError(f'Ожидались 30 УНИКАЛЬНЫХ задач AIME 2025, найдено {len(test)}')
    test_hashes = {hash_problem(row['problem']) for row in test}
    if len(test_hashes) != len(test):
        raise ValueError('Повторные задачи в тестовой выборке')
    if test_hashes.intersection(hashes):
        raise ValueError('Обнаружено пересечение test и train/val')
    return train, val, test


def _write_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8') as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + '\n')


def load_jsonl(path):
    with Path(path).open(encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def prepare(seed=42):
    from datasets import load_dataset
    source_train = load_dataset('AI-MO/aimo-validation-aime', split='train')
    source_test = load_dataset('MathArena/aime_2025', split='train')
    train, val, test = split_records(source_train, source_test, seed=seed)
    for split, rows in (('train', train), ('val', val), ('test', test)):
        _write_jsonl(DATA / f'{split}.jsonl', rows)
    manifest = {
        'seed': seed,
        'train': len(train), 'val': len(val), 'test': len(test),
        'original_train_dataset_rows': len(source_train),
        'original_test_dataset_rows': len(source_test),
        'test_repeated': False,
        'holdout_unseen_during_optimization': True,
        'source_train': 'AI-MO/aimo-validation-aime',
        'source_test': 'MathArena/aime_2025',
    }
    (DATA / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return manifest


def get_splits():
    train, val, test = tuple(load_jsonl(DATA / f'{split}.jsonl') for split in ('train', 'val', 'test'))
    if len(train) + len(val) != 90 or len(test) != 30:
        raise ValueError('Некорректные размеры выборок')
    if len({hash_problem(row['problem']) for row in train + val + test}) != 120:
        raise ValueError('Разбиение содержит дубликаты/утечку')
    return {'train': train, 'val': val, 'test': test}
