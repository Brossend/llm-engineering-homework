#!/usr/bin/env python3
"""GEPA: подготовка, оценка, оптимизация и отчёт. Без --confirm-api сеть LLM не вызывается."""
import argparse
import csv
import json
import math
import os
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from src.dataset import DATA, get_splits, prepare
from src.models import make_student_lm, make_reflection_lm, has_credentials
from src.scoring import feedback, grade, parse_answer
from src.reporting import RESULTS, read_csv, write_csv, atomic_json, build_report


def init_env():
    from dotenv import load_dotenv
    # Внешний корневой .env никогда не копируем в проект.
    load_dotenv(ROOT.parent / '.env', override=False)
    load_dotenv(ROOT / '.env', override=False)


def auto_budget_estimate(strategy, val_size=18, num_predictors=1):
    """Приближённая формула текущей реализации GEPA. Не жёсткий предел API."""
    candidates = {'light':6,'medium':12,'heavy':18}[strategy]
    trials = int(max(2 * (num_predictors * 2) * math.log2(candidates), 1.5 * candidates))
    V = val_size
    initial = V
    bootstrap = candidates * 5
    minibatches = trials * 35
    periodic = ((trials+1)//5 + 1 + int(trials < 5)) * V
    return {'strategy':strategy,'candidates':candidates,'approx_metric_calls':initial+bootstrap+minibatches+periodic,
            'note':'Приближение. Вызовы модели-рефлексии, ошибки, повторные попытки и тестирование сюда не включены.'}


def run_id(provider, strategy, seed):
    return f'{provider}_{strategy}_seed{seed}'


def confirm_args(args):
    if not args.confirm_api:
        raise SystemExit('STOP: добавь --confirm-api для разрешения реальных платных LLM-вызовов')
    if args.mode == 'optimize' and not args.confirm_high_cost:
        raise SystemExit('STOP: GEPA medium/heavy может сделать >1000 вызовов. Добавь --confirm-high-cost после оценки бюджета')
    if not has_credentials(args.provider):
        raise SystemExit(f'STOP: не задан API-ключ для провайдера {args.provider}; см. .env.example')


def fresh_program():
    import dspy
    class GenerateResponse(dspy.Signature):
        """Solve the AIME math problem accurately. End with ONE integer from 0 to 999, without extra formatting."""
        problem: str = dspy.InputField(desc='AIME competition mathematics problem')
        answer: str = dspy.OutputField(desc='Only a single integer from 0 to 999')
    return dspy.ChainOfThought(GenerateResponse)


def evaluate_rows(program, split, records, provider, name, lm):
    """Записывает ответы по мере выполнения. Ошибки API не маскируются нулями точности."""
    import dspy
    path = RESULTS / 'evaluations' / f'{name}_{split}.csv'
    columns = ['run_id','provider','split','uid','gold','answer_raw','parsed_answer','correct',
               'latency_ms','status','error_type']
    done = {r['uid']:r for r in read_csv(path)}
    source_ids = {r['uid'] for r in records}
    if set(done) - source_ids:
        raise RuntimeError(f'CSV {path} содержит чужие uid, проверь или удали его')
    for record in records:
        uid = record['uid']
        if uid in done and done[uid].get('status') == 'ok':
            continue
        row = None
        for attempt in range(10):
            t0 = time.perf_counter()
            try:
                with dspy.context(lm=lm):
                    pred = program(problem=record['problem'])
                raw = str(pred.answer)
                value = parse_answer(raw)
                row = {'run_id':name,'provider':provider,'split':split,'uid':uid,
                       'gold':str(record['answer']),'answer_raw':raw,
                       'parsed_answer':'' if value is None else value,
                       'correct':grade(record['answer'],raw),
                       'latency_ms':round((time.perf_counter()-t0)*1000,2),
                       'status':'ok','error_type':''}
                break
            except Exception as exc:
                if attempt < 9:
                    err_str = str(exc).lower()
                    if '402' in err_str or 'billing' in err_str or 'perday' in err_str:
                        raise RuntimeError(f'{provider}: исчерпана квота на задаче {uid}') from None
                    if 'in-flight' in err_str:
                        wait_s = 70
                    elif '429' in err_str or 'resource_exhausted' in err_str or 'quota' in err_str or 'rate' in err_str:
                        wait_s = 25 * (attempt + 1)
                    else:
                        wait_s = 5 * (attempt + 1)
                    print(f"[{uid}] Retry {attempt+1}/10: waiting {wait_s}s (error: {type(exc).__name__})", flush=True)
                    time.sleep(wait_s)
                    continue
                row = {'run_id':name,'provider':provider,'split':split,'uid':uid,
                       'gold':str(record['answer']),'answer_raw':'','parsed_answer':'',
                       'correct':'','latency_ms':round((time.perf_counter()-t0)*1000,2),
                       'status':'error','error_type':type(exc).__name__}
        done[uid] = row
        write_csv(path, [done[rec['uid']] for rec in records if rec['uid'] in done], columns)
        if row['status'] != 'ok':
            raise RuntimeError(f'Оценка остановлена на {uid}: {row["error_type"]}. Данные уже сохранены.')
        time.sleep(4.2 if provider == 'gemini' else 2.0)
    return {'split':split,'complete':len(done)==len(records) and all(r['status']=='ok' for r in done.values()),
            'accuracy':sum(int(r['correct']) for r in done.values())/len(records) if len(done)==len(records) else None}


def build_dspy_examples(rows):
    import dspy
    return [dspy.Example(problem=r['problem'],answer=r['answer'], solution=r.get('solution','')).with_inputs('problem') for r in rows]


def make_feedback_metric(counter, provider=None):
    import dspy
    def metric(example, prediction, trace=None, pred_name=None, pred_trace=None):
        counter['metric_calls'] += 1
        score, note = feedback(example.answer, getattr(prediction,'answer',None), example.get('solution',''))
        if provider == 'gemini':
            time.sleep(4.0)
        return dspy.Prediction(score=score,feedback=note)
    return metric


def run_baseline(args):
    import dspy
    confirm_args(args)
    splits = get_splits()
    lm = make_student_lm(args.provider)
    dspy.configure(lm=lm, num_threads=1, track_usage=True)
    name = f'baseline_{args.provider}'
    program = fresh_program()
    scores = [evaluate_rows(program, split, rows, args.provider, name, lm)
              for split,rows in splits.items()]
    atomic_json(RESULTS/'runs'/f'{name}.json',
                {'provider':args.provider,'student_model':str(lm.model),'mode':'baseline',
                 'complete':all(s['complete'] for s in scores),'scores':scores})
    print(json.dumps(scores, ensure_ascii=False, indent=2))


def run_optimize(args):
    import dspy
    confirm_args(args)
    splits = get_splits()
    lm = make_student_lm(args.provider)
    reflection = make_reflection_lm(provider=args.provider)
    # Один поток для контроля rate limits. Seed влияет на стохастический поиск GEPA.
    dspy.configure(lm=lm, num_threads=1, track_usage=True)
    random.seed(args.seed)
    name = run_id(args.provider,args.strategy,args.seed)
    meta_file = RESULTS/'runs'/f'{name}.json'
    state_file = RESULTS/'prompts'/f'{name}.json'
    prompt_file = RESULTS/'prompts'/f'{name}.txt'
    if meta_file.exists() or state_file.exists():
        raise RuntimeError(f'Результаты {name} уже существуют. Для продолжения оценки: --mode resume --provider {args.provider} --strategy {args.strategy} --seed {args.seed}')
    log_dir = RESULTS / 'gepa_logs' / name
    log_dir.mkdir(parents=True, exist_ok=True)
    stats_file = log_dir / 'session_stats.json'
    prior_stats = json.loads(stats_file.read_text(encoding='utf-8')) if stats_file.exists() else {}
    prior_seconds = float(prior_stats.get('cumulative_seconds', 0.0))
    prior_calls = int(prior_stats.get('cumulative_metric_calls', 0))
    prior_sessions = int(prior_stats.get('sessions', 0))
    counter = {'metric_calls':0}
    optimizer = dspy.GEPA(metric=make_feedback_metric(counter, provider=args.provider),
                          auto=args.strategy,
                          reflection_lm=reflection,
                          reflection_minibatch_size=3,
                          num_threads=1, track_stats=True, seed=args.seed,
                          log_dir=str(log_dir),
                          gepa_kwargs={'cache_evaluation': True, 'use_cloudpickle': True})
    started = time.perf_counter()
    orig_lm_call = dspy.LM.__call__
    if args.provider == 'gemini':
        def _guarded_lm_call(self, *c_args, **c_kwargs):
            try:
                return orig_lm_call(self, *c_args, **c_kwargs)
            except Exception as exc:
                msg = str(exc)
                if 'perday' in msg.lower() or 'per day' in msg.lower():
                    print(f'\n[QUOTA_429] Дневная квота исчерпана. Чекпоинт сохранён в {log_dir}', flush=True)
                    raise SystemExit(42) from exc
                raise
        dspy.LM.__call__ = _guarded_lm_call
    try:
        optimized = optimizer.compile(fresh_program(),
                                      trainset=build_dspy_examples(splits['train']),
                                      valset=build_dspy_examples(splits['val']))
    finally:
        dspy.LM.__call__ = orig_lm_call
        session_elapsed = round(time.perf_counter() - started, 3)
        cumulative_seconds = round(prior_seconds + session_elapsed, 3)
        cumulative_calls = prior_calls + counter['metric_calls']
        atomic_json(stats_file, {
            'cumulative_seconds': cumulative_seconds,
            'cumulative_metric_calls': cumulative_calls,
            'sessions': prior_sessions + 1,
        })
    training_seconds = cumulative_seconds
    state_file.parent.mkdir(parents=True, exist_ok=True)
    optimized.save(str(state_file))
    prompt = str(optimized.predict.signature.instructions)
    prompt_file.write_text(prompt, encoding='utf-8')
    meta = {'provider':args.provider,'student_model':str(lm.model),
            'reflection_model':str(reflection.model),'strategy':args.strategy,'seed':args.seed,
            'training_seconds':training_seconds, 'metric_calls':cumulative_calls,
            'optimized_prompt':prompt,'complete':False,
            'estimated_budget':auto_budget_estimate(args.strategy),
            'train_count':len(splits['train']),'val_count':len(splits['val']),
            'test_count':len(splits['test'])}
    atomic_json(meta_file,meta)
    print(f'GEPA завершён для {name}; обучение {training_seconds} с. Состояние сохранено.')
    finalize_evaluation(meta_file, optimized, lm, splits, name, args.provider)


def finalize_evaluation(meta_file, program, lm, splits, name, provider):
    scores = []
    for split in ('train','val','test'):
        scores.append(evaluate_rows(program, split, splits[split], provider, name, lm))
    meta = json.loads(meta_file.read_text(encoding='utf-8'))
    meta['scores'] = scores
    meta['complete'] = all(row['complete'] for row in scores)
    atomic_json(meta_file, meta)
    print(json.dumps({'run_id':name,'complete':meta['complete'],'scores':scores}, ensure_ascii=False, indent=2))


def resume_evaluation(args):
    import dspy
    confirm_args(args)
    splits = get_splits()
    lm = make_student_lm(args.provider)
    dspy.configure(lm=lm, num_threads=1, track_usage=True)
    name=run_id(args.provider,args.strategy,args.seed)
    meta=RESULTS/'runs'/f'{name}.json'
    state=RESULTS/'prompts'/f'{name}.json'
    if not meta.exists() or not state.exists():
        raise FileNotFoundError('Нет завершённого сохранённого GEPA; оптимизацию нужно запускать заново')
    program=fresh_program()
    program.load(str(state))
    if args.mode == 'repeat':
        repeat = f'{name}_repeat'
        print(evaluate_rows(program, 'test', splits['test'], args.provider, repeat, lm))
        return
    finalize_evaluation(meta,program,lm,splits,name,args.provider)


def plan(args):
    try:
        splits=get_splits()
        sizes={k:len(v) for k,v in splits.items()}
    except (FileNotFoundError,ValueError):
        sizes={'train':72,'val':18,'test':30}
    print('ДЗ 9. План: полный AI-MO датасет 90 (train 72 / val 18), holdout AIME 2025 30')
    print('По умолчанию: сравни OpenRouter и прямой Gemini API, стратегии medium/heavy, 2 seed')
    sum_calls=0
    for strategy in ('medium','heavy'):
        budget=auto_budget_estimate(strategy,val_size=sizes['val'])
        print(strategy, ': приблизительно',budget['approx_metric_calls'],'вызовов метрики на ОДИН прогон, плюс reflection, оценка и ретраи')
        sum_calls+=budget['approx_metric_calls']*2*2
    print(f'Примерный порядок: {sum_calls} вызовов метрики на 8 оптимизаций + ~{sizes["train"]+sizes["val"]+sizes["test"]} ответов на каждую итоговую оценку.')
    print('Это НЕ оценка стоимости в долларах и НЕ жёсткий лимит. Реальная цена зависит от модели, токенов и тарифов.')
    print('Ни один платный эксперимент не стартует без явных флагов --confirm-api --confirm-high-cost.')
    init_env()
    print('Учётные данные (только наличие, значения не выводятся):',
          {p:has_credentials(p) for p in ('openrouter','gemini','openai_direct')})


def main():
    parser=argparse.ArgumentParser(description='ДЗ 9. Оптимизация промптов GEPA')
    parser.add_argument('--mode',required=True,choices=['prepare','plan','baseline','optimize','resume','repeat','report'])
    parser.add_argument('--provider',choices=['openrouter','gemini','openai_direct'],default='openrouter')
    parser.add_argument('--strategy',choices=['medium','heavy'],default='medium')
    parser.add_argument('--seed',type=int,default=0)
    parser.add_argument('--confirm-api',action='store_true',help='Разрешить реальные вызовы API')
    parser.add_argument('--confirm-high-cost',action='store_true',help='Подтвердить высокую стоимость GEPA medium/heavy')
    parser.add_argument('--report-providers',nargs='+',choices=['openrouter','gemini','openai_direct'],default=['openrouter','gemini'])
    args=parser.parse_args()
    if args.mode=='prepare':
        print(json.dumps(prepare(),ensure_ascii=False,indent=2))
    elif args.mode=='plan':
        plan(args)
    elif args.mode=='report':
        print(json.dumps(build_report(tuple(args.report_providers)),ensure_ascii=False,indent=2))
    else:
        init_env()
        if args.mode=='baseline': run_baseline(args)
        elif args.mode=='optimize': run_optimize(args)
        else: resume_evaluation(args)


if __name__=='__main__':
    main()
