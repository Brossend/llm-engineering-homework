"""Оценка каждого ответа по четырём метрикам RAGAS."""
import asyncio
import json
import math
import time

import pandas as pd
from langchain_core.embeddings import Embeddings
from langchain_core.outputs import Generation, LLMResult
from ragas import SingleTurnSample
from ragas.llms import BaseRagasLLM
from ragas.metrics import Faithfulness, AnswerRelevancy, LLMContextPrecisionWithReference, LLMContextRecall

from ragas_dataset import dataset
from ragas_experiment import OUT, client, encoder, save


class Judge(BaseRagasLLM):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def generate_text(self, prompt, n=1, **kwargs):
        results = []
        for _ in range(n):
            response = self.model.chat(dict(temperature=0.01, max_tokens=1500, messages=[
                dict(role='system', content='Evaluate in English. Return only a valid JSON object matching the requested output schema.'),
                dict(role='user', content=prompt.to_string())]))
            text = response.choices[0].message.content
            results.append(Generation(text=text[text.find('{'):text.rfind('}')+1]))
        return LLMResult(generations=[results])

    async def agenerate_text(self, prompt, n=1, **kwargs):
        return self.generate_text(prompt, n)

    def is_finished(self, response):
        return True


class Similarity(Embeddings):
    def __init__(self):
        self.encode = encoder('sentence-transformers/all-MiniLM-L6-v2')

    def embed_query(self, text):
        return self.embed_documents([text])[0]

    def embed_documents(self, texts):
        return self.encode(texts).tolist()


async def score():
    ds, _ = dataset()
    path = OUT / 'ragas_scores.json'
    rows = json.loads(path.read_text('utf8')) if path.exists() else []
    with client() as model:
        judge = Judge(model)
        metrics = {
            'faithfulness': Faithfulness(llm=judge),
            'answer_relevancy': AnswerRelevancy(llm=judge, embeddings=Similarity(), strictness=1),
            'context_precision': LLMContextPrecisionWithReference(llm=judge),
            'context_recall': LLMContextRecall(llm=judge),
        }
        for i, row in enumerate(ds):
            if len(rows) <= i:
                rows.append(row)
            result = rows[i]
            assert all(result[k] == v for k,v in row.items())
            sample = SingleTurnSample(user_input=row['question'], response=row['answer'],
                                      retrieved_contexts=row['contexts'], reference=row['ground_truth'])
            for name, metric in metrics.items():
                if name in result:
                    continue
                for attempt in range(3):
                    try:
                        value = float(await metric.single_turn_ascore(sample))
                        if not math.isfinite(value):
                            raise ValueError(name)
                        break
                    except Exception:
                        if attempt == 2:
                            raise
                        time.sleep(2)
                result[name] = round(value,6)
                save(path,rows)
                print(i+1, name, value, flush=True)
        summary = pd.DataFrame(rows).groupby(['embedder','words'])[[*metrics,'search_ms','generation_ms']].mean()
        summary.round(4).to_csv(OUT / 'ragas_summary.csv')


if __name__ == '__main__':
    asyncio.run(score())
