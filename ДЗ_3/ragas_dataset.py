"""Экспорт проверенных ответов RAG в Langfuse."""
import json
import os

import httpx
from datasets import Dataset

from ragas_experiment import OUT, SAMPLES

NAME = 'ДЗ 3 — RAGAS'


def dataset():
    rows = json.loads((OUT / 'ragas_answers.json').read_text('utf8'))
    ds = Dataset.from_list(rows)
    df = ds.to_pandas()
    groups = df.groupby(['embedder', 'words'])
    assert len(df) == 36 and groups.ngroups == 6
    assert all(set(zip(g.question,g.ground_truth)) == set(SAMPLES) for _, g in groups)
    assert all(len(c) == 2 and all(s.strip() for s in c) for c in df.contexts)
    assert df.answer.str.strip().ne('').all() and not df.isna().any().any()
    assert (df[['search_ms','generation_ms']] > 0).all().all()
    return ds, df


def publish():
    ds, _ = dataset()
    with httpx.Client(base_url=os.environ['LANGFUSE_BASE_URL'].rstrip('/')+'/api/public/',
                      auth=(os.environ['LANGFUSE_PUBLIC_KEY'], os.environ['LANGFUSE_SECRET_KEY']),
                      timeout=40) as api:
        info = api.post('datasets', json={'name':NAME}).raise_for_status().json()
        for i, row in enumerate(ds):
            api.post('dataset-items', json=dict(
                datasetName=NAME, id=f"{info['id']}-{i}",
                input={k:row[k] for k in ('question','contexts')},
                expectedOutput=row['ground_truth'],
                metadata={k:v for k,v in row.items() if k not in ('question','contexts','ground_truth')}
            )).raise_for_status()
        items = api.get('dataset-items', params={'datasetName':NAME,'limit':50}).raise_for_status().json()
        assert len(items['data']) == len(ds)
        print(info['projectId'], info['id'],len(ds))


if __name__ == '__main__':
    publish()
