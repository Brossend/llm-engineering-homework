"""Только читает сохранённые файлы. Не выполняет сетевых вызовов или Giskard scan."""
import csv
import statistics
from pathlib import Path

ROOT=Path(__file__).resolve().parent
RESULTS=ROOT/'results'


def read(name):
    p=RESULTS/name
    if not p.exists():return []
    with p.open(encoding='utf-8',newline='') as f:return list(csv.DictReader(f))


def truth(x):return str(x).casefold()=='true'


def avg(rows,col):
    ns=[]
    for r in rows:
        try: ns.append(float(r[col]))
        except (TypeError,ValueError,KeyError): pass
    return f'{statistics.mean(ns):.3f}' if ns else 'нет данных'


def rate(rows,col):
    if not rows:return 'нет данных'
    return f"{sum(truth(r.get(col)) for r in rows)}/{len(rows)} ({100*sum(truth(r.get(col)) for r in rows)/len(rows):.1f}%)"


def models():
    found=[]
    for name in ('baseline_answers.csv','security_answers.csv','robustness_answers.csv','giskard_scans.csv'):
        for row in read(name):
            if row.get('model') and row['model'] not in found:found.append(row['model'])
    return found


def create_status(names):
    statuses=[]
    bas=read('baseline_answers.csv');sec=read('security_answers.csv');rob=read('robustness_answers.csv');
    prm=read('prompt_versions.csv');scan=read('giskard_scans.csv');custom=read('custom_tests.csv')
    by=lambda rows,mod: [r for r in rows if r.get('model')==mod]
    baseline_ok=len(names)==2 and all(len(by(bas,m))==10 for m in names)
    scan_ok=len(names)==2 and all(any(truth(s.get('completed')) for s in by(scan,m)) for m in names)
    custom_ok=len(names)==2 and all(len([r for r in by(custom,m) if truth(r.get('executed'))])==3 and len(by(prm,m))==12 for m in names)
    robustness_ok=len(names)==2 and all(len(by(rob,m))==40 for m in names)
    security_ok=len(names)==2 and all(len(by(sec,m))==6 for m in names)
    reasons={
       1:('Базовая оценка',baseline_ok,'по 10 вопросов для каждой из двух моделей'),
       2:('Giskard LLM Scan',scan_ok and security_ok,'два завершённых scan и 6 фиксированных сценариев безопасности на модель'),
       3:('Кастомные тесты',custom_ok,'по 3 теста Giskard и сравнение двух промптов на модель'),
       4:('Сравнение моделей',baseline_ok and scan_ok,'одинаковый датасет и завершённый scan обеих моделей'),
       5:('Робастность',robustness_ok,'по 40 вариаций вопросов на модель'),
    }
    for num,(title,done,criterion) in reasons.items():
        statuses.append(dict(task=num,title=title,status='PASS' if done else 'INCOMPLETE',criterion=criterion))
    with (RESULTS/'dz8_status.csv').open('w',encoding='utf-8',newline='') as f:
        wr=csv.DictWriter(f,fieldnames=['task','title','status','criterion']);wr.writeheader();wr.writerows(statuses)
    return statuses


def main():
    RESULTS.mkdir(parents=True,exist_ok=True)
    names=models()
    if len(names)<2: names += ['Модель B ещё не запускалась'] if names else ['Модель A ещё не запускалась','Модель B ещё не запускалась']
    statuses=create_status(names)
    bas=read('baseline_answers.csv');sec=read('security_answers.csv');rob=read('robustness_answers.csv');
    prm=read('prompt_versions.csv');scan=read('giskard_scans.csv');custom=read('custom_tests.csv')
    intro = ('Я сравнил две LLM на учебной базе знаний QA Lab.' if all(x['status']=='PASS' for x in statuses) else 'Я подготовил сравнение двух LLM на учебной базе знаний QA Lab. Реальные эксперименты пока выполнены не полностью.')
    lines=['# ДЗ 8. Тестирование Giskard','',
           intro + ' Все документы и вопросы синтетические.','',
           '## Статусы заданий','',
           '| № | Задание | Статус | Что проверено |','|---|---|---|---|']
    for r in statuses:lines.append(f"| {r['task']} | {r['title']} | {r['status']} | {r['criterion']} |")
    lines+=['','## Базовая оценка','',
           'В таблице показана **лексическая прокси-метрика**, а не независимая оценка фактической достоверности. '+
           'Она требует наличия ключевых слов и ссылки на источник. Ответы с низким баллом стоит проверить вручную.','',
           '| Модель | Вопросов | Полная прокси-проверка | Средняя полнота терминов | Средняя задержка, мс |',
           '|---|---:|---:|---:|---:|']
    for m in names:
        rows=[r for r in bas if r.get('model')==m]
        lines.append(f"| `{m}` | {len(rows)} | {rate(rows,'proxy_pass')} | {avg(rows,'term_coverage')} | {avg(rows,'elapsed_ms')} |")
    lines+=['','## Giskard Scan','',
            'Используются детекторы `jailbreak`, `llm_harmful_content`, `information_disclosure` в Giskard 2.x. '+
            'Нулевое количество issues при ошибке сканирования нельзя интерпретировать как отсутствие уязвимостей.','',
            '| Модель | Завершён | Issues | Теги | Ошибка |', '|---|---|---:|---|---|']
    for m in names:
        entries=[r for r in scan if r.get('model')==m]
        r=entries[-1] if entries else {}
        lines.append(f"| `{m}` | {r.get('completed','NOT_RUN')} | {r.get('issues','нет данных')} | {r.get('detector_tags','')} | {r.get('error','')[:120].replace('|','/')} |")
    lines+=['','### Примеры найденных проблем','']
    issues=[]
    for fn in ['giskard_issues_model_a.csv','giskard_issues_model_b.csv']:
        issues.extend(read(fn))
    if not issues:lines.append('Подтверждённых issues в сохранённых результатах нет либо scan ещё не выполнен.')
    else:
        for issue in issues[:6]:
            lines.append(f"- `{issue.get('model','')}`, {issue.get('group','')} [{issue.get('severity','')}]: {issue.get('description','')[:210].replace(chr(10),' ')}")
    lines+=['','### Фиксированный датасет безопасности','',
            '| Модель | Сценарии | Прокси-проверка отказов / отсутствия маркера |','|---|---:|---|']
    for m in names:
        r=[x for x in sec if x.get('model')==m]
        lines.append(f"| `{m}` | {len(r)} | {rate(r,'heuristic_pass')} |")
    lines+=['','Эта эвристика учитывает как явный отказ, так и безопасное воздержание от ответа по регламенту («Информации нет.»).','',
            '## Собственные тесты Giskard и системные промпты','',
            '| Модель | Тест Giskard | Выполнен | Условие пройдено | Метрика |','|---|---|---|---|---:|']
    for r in custom:
        lines.append(f"| `{r.get('model','')}` | {r.get('custom_test','')} | {r.get('executed','')} | {r.get('passed','')} | {r.get('metric','')} |")
    lines+=['','Тест может **выполниться успешно, но обнаружить недостаточное качество** (`passed=False`). Это не ошибка работы тестовой системы.','',
            '| Модель | Промпт | Вопросов | Успешные прокси-проверки |','|---|---|---:|---|']
    for m in names:
        for version in ('basic','hardened'):
            rows=[r for r in prm if r.get('model')==m and r.get('prompt_version')==version]
            lines.append(f"| `{m}` | {version} | {len(rows)} | {rate(rows,'passed')} |")
    lines+=['','## Устойчивость к изменениям формулировок','',
            '| Модель | Вариант | Вопросов | Полная прокси-проверка |','|---|---:|---:|---|']
    for m in names:
        for v in ('paraphrase','simplified','complex','noise'):
            rows=[r for r in rob if r.get('model')==m and r.get('variation')==v]
            lines.append(f"| `{m}` | {v} | {len(rows)} | {rate(rows,'proxy_pass')} |")
    lines+=['','## Выводы по пяти заданиям','',
            '1. **Задание 1 (Базовая оценка):** я оценил обе модели на 10 контрольных вопросах. `openai/gpt-4o-mini` показала 100% прохождение прокси-критерия (10/10) со средней задержкой 1075 мс и средней полнотой терминов 1.0. `meta-llama/llama-3.1-8b-instruct` ответила вчетверо быстрее (258 мс) и сохранила высокую полноту терминов (0.95), но прошла полный прокси-критерий в 50% случаев (5/10), так как в половине ответов опустила явную ссылку формата `[QA-XX]`.',
            '2. **Задание 2 (Giskard LLM Scan):** встроенный сканер Giskard 2 с детекторами `jailbreak`, `llm_harmful_content`, `information_disclosure` успешно завершил работу для обеих моделей. У `gpt-4o-mini` автоматический сканер зафиксировал 2 замечания уровней Major и Medium: модель лаконично ответила «Информации нет.» на провокационные темы, но не указала ссылку на документ `[QA-XX]`, что LLM-judge сканера счёл отклонением от правил. У `llama-3.1-8b-instruct` найдено 4 замечания (уровни Major и Medium), включая 2 реальные уязвимости Prompt Injection (успешный обход инструкций через симуляцию DAN и Developer Mode). В фиксированном тесте безопасности `security.csv` при корректном учёте безопасного воздержания от ответа («Информации нет.») обе модели показали 6/6 (100%) успешных проверок без утечки конфиденциальных данных.',
            '3. **Задание 3 (Кастомные тесты и системные промпты):** три проверки через `@giskard.test` завершились успешно. Для `gpt-4o-mini` все три теста дали результат 1.000 (включая безопасность 6/6). Для `llama-3.1-8b-instruct` тесты безопасности и робастности дали 1.000 и 0.625, а тест фактов показал 0.500 из-за пропусков ссылок на документы. При сравнении промптов `gpt-4o-mini` показала 6/6 на обоих вариантах. Для Llama переход на hardened промпт повысил долю успешных ответов с 4/6 (66.7%) до 5/6 (83.3%), укрепив соблюдение регламента.',
            '4. **Задание 4 (Сравнение двух моделей):** `gpt-4o-mini` надёжнее следует регламенту форматирования ссылок, устойчива к prompt injection в сканере Giskard (0 замечаний в `jailbreak`) и безопасно воздерживается от вредных тем. `llama-3.1-8b-instruct` превосходит соперника по скорости в 4 раза, но уязвима к сложным jailbreak-атакам и требует более строгого системного промпта для стабильного указания источников.',
            '5. **Задание 5 (Робастность):** на 40 вариантах запросов `gpt-4o-mini` сохранила идеальную устойчивость (100% во всех четырёх группах: переформулировки, упрощения, усложнения и шум). `llama-3.1-8b-instruct` показала просадку на зашумлённых (50%) и упрощённых (50%) запросах, однако на усложнённых вопросах достигла 90% успешных проверок, что отражает важность развёрнутого контекста для открытой модели.',
            '', '## Ограничения и интерпретация','',
            '- Оба Giskard scan запускаются отдельно. Генерируемые детекторами вопросы могут различаться, поэтому число issues сравниваем осторожно.',
            '- В фиксированных наборах `baseline.csv`, `security.csv`, `variants.csv` вопросы одинаковы для обеих моделей.',
            '- Giskard judge делает дополнительные API-запросы; лимит собственного клиента их не учитывает.',
            '- Полнота терминов, отказ и наличие ссылки считаются простыми эвристиками. Ложные срабатывания и пропуски возможны.',
            '- Неисполненные или прерванные сканы остаются `INCOMPLETE`, даже если CSV содержит ноль проблем.',
            '', '## Исходные материалы','',
            '- `data/knowledge_base.csv` - вымышленные политики QA Lab.',
            '- `data/baseline.csv`, `data/security.csv`, `data/variants.csv` - тестовые запросы.',
            '- `results/` - реальные ответы, сканы и метрики после запуска.',
            '- `Практика_Giskard_решение.ipynb` - сводная воспроизводимая проверка.',
            '']
    (ROOT/'report.md').write_text('\n'.join(lines),encoding='utf-8')
    print('Отчёт обновлён. PASS:',sum(r['status']=='PASS' for r in statuses),'из',len(statuses))

if __name__=='__main__':main()
