"""Практика 3. Сравнение фрагментов и эмбеддеров на документах Advanced RAG."""
import json
import os
from pathlib import Path
from time import perf_counter

from dotenv import load_dotenv
from gigachat import GigaChat

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT.parent / '.env')
OUT = ROOT / 'results'
SAMPLES = [
    ('What does HTTP status 429 mean?', 'HTTP 429 means too many requests due to rate limiting.'),
    ('How does a B-tree index affect writes and storage?', 'Indexes slow down inserts and updates and increase disk space.'),
    ('How can an ORM reduce N+1 round trips?', 'Use eager loading, join queries or batched fetching.'),
    ('What should be done with repeatedly failing background jobs?', 'Use retries with backoff and dead-letter queues.'),
    ('How can stale values in Redis expire?', 'Use a time to live (TTL) to expire stale cached values.'),
    ('Which settings are needed for cookie-based sessions?', 'Use Secure, HttpOnly and SameSite settings.'),
]


def client():
    return GigaChat(credentials=os.environ['GIGACHAT_CREDENTIALS'],
                    verify_ssl_certs=os.getenv('GIGACHAT_VERIFY_SSL','true').lower() not in ('0','false'),
                    model='GigaChat-2-Pro', timeout=90)


def save(path, rows):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=2), 'utf8')
    tmp.replace(path)


def encoder(name):
    import torch
    from transformers import AutoModel, AutoTokenizer
    torch.set_num_threads(4)
    source = Path(os.getenv('RAG_MODELS','models')) / name.split('/')[-1]
    model_path = str(source) if source.is_dir() else name
    tokenizer = AutoTokenizer.from_pretrained(model_path)
    model = AutoModel.from_pretrained(model_path).eval()

    @torch.inference_mode()
    def encode(texts, query=False):
        if 'e5' in name:
            texts = [('query: ' if query else 'passage: ') + s for s in texts]
        tokens = tokenizer(texts, padding=True, truncation=True, max_length=256, return_tensors='pt')
        mask = tokens.attention_mask.unsqueeze(-1)
        pooled = (model(**tokens).last_hidden_state * mask).sum(1) / mask.sum(1)
        return torch.nn.functional.normalize(pooled).numpy()
    return encode


def generate():
    from pypdf import PdfReader
    docs = {p.stem: ' '.join(PdfReader(p).pages[0].extract_text().split())
            for p in sorted((ROOT / 'data/rag_fixtures').glob('*.pdf'))}
    file = OUT / 'ragas_answers.json'
    rows = json.loads(file.read_text('utf8')) if file.exists() else []
    with client() as llm:
        for name in ['intfloat/multilingual-e5-small','sentence-transformers/all-MiniLM-L6-v2']:
            encode = encoder(name)
            for size in (10, 20, 40):
                chunks = [(key, ' '.join(doc.split()[i:i+size])) for key, doc in docs.items()
                          for i in range(0,len(doc.split()),size)]
                vectors = encode([s for _,s in chunks])
                encode(['warm up'], True)
                for question, gold in SAMPLES:
                    if any((r['embedder'],r['words'],r['question']) == (name,size,question) for r in rows):
                        continue
                    start = perf_counter()
                    scores = vectors @ encode([question],True)[0]
                    ids = (-scores).argsort()[:2]
                    contexts = [chunks[i][1] for i in ids]
                    search_ms = (perf_counter()-start)*1000
                    start = perf_counter()
                    reply = llm.chat(dict(temperature=0.01, max_tokens=120, messages=[
                        dict(role='system',content='Answer briefly in English using only the excerpts. If missing, say "Insufficient information."'),
                        dict(role='user',content='\n'.join(contexts+[question]))]))
                    rows.append(dict(embedder=name, words=size, question=question, contexts=contexts,
                                     sources=[chunks[i][0] for i in ids], answer=reply.choices[0].message.content,
                                     ground_truth=gold, search_ms=round(search_ms,2),
                                     generation_ms=round((perf_counter()-start)*1000,2)))
                    save(file,rows)
                    print(len(rows),flush=True)


if __name__ == '__main__':
    generate()
