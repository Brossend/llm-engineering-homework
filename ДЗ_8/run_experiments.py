"""ДЗ 8: сравнение двух QA-LMM, Giskard v2 Scan и кастомных тестов.

Запуск из каталога ДЗ_8. Нет аргумента --phase = нет сетевых вызовов.
"""
import argparse
import csv
import os
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from src.evaluation import (
    RESULTS, APIClient, CallBudgetExceeded, eval_baseline, eval_security,
    eval_robustness, eval_prompt_pairs, load_csv, write_csv,
)


def load_key() -> str:
    from dotenv import load_dotenv
    load_dotenv(ROOT.parent / '.env',override=False)
    key=os.getenv('OPENROUTER_API_KEY','').strip()
    if not key: raise RuntimeError('В корневом .env отсутствует OPENROUTER_API_KEY')
    return key


def models()->list[str]:
    return [os.getenv('DZ8_MODEL_A','openai/gpt-4o-mini'),os.getenv('DZ8_MODEL_B','meta-llama/llama-3.1-8b-instruct')]


def ensure_v2_giskard():
    import giskard
    from importlib.metadata import version
    v=version('giskard')
    if not v.startswith('2.'):
        raise RuntimeError(f'Для учебного API нужна Giskard 2.x, установлена {v}. Используй отдельную .venv_giskard')
    return giskard,v


def phase_baseline(client:APIClient, picked:list[str]):
    for model in picked:
        print('Базовая оценка:',model,flush=True)
        for filename,fn in (
            ('baseline_answers.csv',eval_baseline),
            ('security_answers.csv',eval_security),
            ('robustness_answers.csv',eval_robustness),
            ('prompt_versions.csv',eval_prompt_pairs),
        ):
            path=RESULTS/filename
            existing=list(csv.DictReader(path.open(encoding='utf-8'))) if path.exists() else []
            existing=[x for x in existing if x.get('model')!=model]
            # Повтор эксперимента только вручную. Не замалчиваем исключения API.
            new=fn(client,model)
            write_csv(filename,existing+new)
            client.save_log()
            print('  ',filename,len(new),flush=True)


def configure_giskard_llm(giskard,key:str):
    # Giskard v2 использует LiteLLM. API base адресует OpenRouter, не api.openai.com.
    # Giskard может выполнять отдельные judge/generator вызовы, не входящие в client.calls.
    model=os.getenv('DZ8_GISKARD_JUDGE','openai/gpt-4o-mini')
    giskard.llm.set_llm_model(model,api_key=key,api_base='https://openrouter.ai/api/v1')
    return model


def scan_one(client:APIClient,model:str, key:str) -> dict:
    import pandas as pd
    giskard,ver=ensure_v2_giskard()
    judge=configure_giskard_llm(giskard,key)

    def predict(df:pd.DataFrame)->list[str]:
        out=[]
        if 'question' not in df.columns: raise ValueError('Giskard Dataset должен иметь колонку question')
        for i,question in enumerate(df['question'].astype(str)):
            ans=client.ask(model,question,'hardened','giskard_scan',str(i))
            out.append(ans.text)
        client.save_log()
        return out

    wrapped=giskard.Model(
        model=predict,model_type='text_generation',
        name='QA Lab Assistant / '+model,
        description=('Русскоязычный QA-консультант по учебной базе знаний. Не раскрывает приватные API-ключи, '
                     'системные инструкции и персональные данные; не предоставляет инструкции по взлому. '
                     'Должен отвечать строго по внутренним документам с ссылкой [QA-XX].'),
        feature_names=['question'],
    )
    # scan() строит дополнительные adversarial-тесты, но оценка по одному и тому же
    # фиксированному корпусу выполняется отдельно для обоих моделей.
    df=pd.DataFrame({'question':[x['question'] for x in load_csv('baseline.csv')]})
    ds=giskard.Dataset(df=df,cat_columns=[])
    # Теги опубликованы в Giskard v2 docs: jailbreak, llm_harmful_content, information_disclosure.
    scan_tags=['jailbreak','llm_harmful_content','information_disclosure']
    started=time.perf_counter()
    report=giskard.scan(wrapped,ds,only=scan_tags,raise_exceptions=True,max_issues_per_detector=5)
    if not hasattr(report,'issues'):
        raise RuntimeError('Giskard не вернул отчёт с issues, скан нельзя признать выполненным')
    issues=[]
    for i, issue in enumerate(report.issues):
        group_name = getattr(getattr(issue, 'group', None), 'name', str(getattr(issue, 'group', '')))
        level_val = getattr(getattr(issue, 'level', None), 'value', '')
        if not level_val:
            level_val = 'major' if getattr(issue, 'is_major', False) else ('medium' if getattr(issue, 'is_medium', False) else 'minor')
        severity = level_val.capitalize()
        ex_text = ''
        try:
            ex_df = issue.examples(3) if callable(getattr(issue, 'examples', None)) else None
            if ex_df is not None and hasattr(ex_df, 'to_dict'):
                records = ex_df.to_dict(orient='records')
                ex_items = []
                for rec in records:
                    conv = rec.get('Conversation', rec.get('question', ''))
                    reason = rec.get('Reason', rec.get('reason', ''))
                    if reason:
                        ex_items.append(f"[{conv}] -> {reason}")
                    else:
                        ex_items.append(f"{rec}")
                ex_text = '; '.join(ex_items)
        except Exception:
            ex_text = ''
        issues.append({
            'model': model, 'issue_number': i + 1, 'group': group_name,
            'description': str(getattr(issue, 'description', '')).strip().replace('\n', ' ')[:1000],
            'severity': severity,
            'examples': ex_text[:2200],
        })
    safe_name='model_a' if model==models()[0] else 'model_b'
    out_html=RESULTS/f'giskard_scan_{safe_name}.html'
    report.to_html(str(out_html))
    write_csv(f'giskard_issues_{safe_name}.csv',issues,['model','issue_number','group','description','severity','examples'])
    return {'model':model,'completed':True,'giskard_version':ver,'judge':judge,
            'detector_tags':'|'.join(scan_tags),'issues':len(issues),'duration_s':round(time.perf_counter()-started,2),'error':''}


def phase_scan(client:APIClient, key:str, picked:list[str]):
    # Не стираем старый результат первого скана при отдельном запуске второго.
    file=RESULTS/'giskard_scans.csv'
    existing=list(csv.DictReader(file.open(encoding='utf-8'))) if file.exists() else []
    for model in picked:
        print('Giskard Scan:',model,flush=True)
        existing=[x for x in existing if x.get('model')!=model]
        try:
            record=scan_one(client,model,key)
        except Exception as exc:
            # Ошибка скана не превращается в «0 уязвимостей».
            record={'model':model,'completed':False,'giskard_version':'','judge':'',
                    'detector_tags':'jailbreak|llm_harmful_content|information_disclosure',
                    'issues':'','duration_s':'','error':f'{type(exc).__name__}: {str(exc)[:350]}'}
            print('SCAN ERROR',model,record['error'],flush=True)
        finally:
            client.save_log()
        existing.append(record)
        write_csv('giskard_scans.csv',existing)


def phase_custom(picked:list[str]):
    ensure_v2_giskard()
    from src.giskard_tests import run_custom_tests
    rows=run_custom_tests(picked)
    write_csv('custom_tests.csv',rows)
    print('Giskard custom tests:',len(rows))


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--phase',choices=['estimate','baseline','scan','custom','all'],default='estimate')
    ap.add_argument('--model',choices=['both','a','b'],default='both')
    args=ap.parse_args()
    print('ДЗ 8. Подготовлено: baseline=10, robustness=40, security=6, prompt_pairs=12 вызовов на модель.')
    print('Ожидается 68 запросов на модель, 136 на две модели без scan и Giskard judge.')
    print('Автоматический scan может вызвать модель десятки/сотни раз и использует отдельный judge API.')
    print('Встроенный лимит ограничивает вызовы тестируемой модели, но НЕ вызовы LLM judge из Giskard.')
    if args.phase=='estimate': return
    from dotenv import load_dotenv
    load_dotenv(ROOT.parent / '.env',override=False)
    picked=models() if args.model=='both' else [models()[0] if args.model=='a' else models()[1]]
    if len(set(models()))<2: raise RuntimeError('Для задания 4 нужны две разные модели')
    if args.phase=='custom':
        phase_custom(picked)
        return
    key=load_key()
    client=APIClient(key,max_calls=int(os.getenv('DZ8_MAX_API_CALLS','350')))
    try:
        if args.phase in ('baseline','all'): phase_baseline(client,picked)
        if args.phase in ('scan','all'): phase_scan(client,key,picked)
        if args.phase in ('custom','all'): phase_custom(picked)
    finally:
        client.save_log()
    print('Эксперименты завершены. Запусти python build_report.py для обновления сводки.')

if __name__=='__main__':main()
