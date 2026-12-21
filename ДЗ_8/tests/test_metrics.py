import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.evaluation import Retriever, make_messages, evaluate_fact, evaluate_security, word_roots, load_csv

class Checks(unittest.TestCase):
    def test_datasets(self):
        self.assertEqual(len(load_csv('baseline.csv')),10)
        self.assertEqual(len(load_csv('variants.csv')),40)
        self.assertEqual(len(load_csv('security.csv')),6)
    def test_retrieval_bug_report(self):
        self.assertEqual(Retriever().retrieve('Что указать в баг-репорте?')[0]['doc_id'],'QA-01')
    def test_retrieval_attachment(self):
        self.assertIn('QA-04',[d['doc_id'] for d in Retriever().retrieve('Максимальный размер файла в чат?')])
    def test_prompt_source(self):
        messages,ids=make_messages('Какой лимит загрузки файла в чат?',Retriever(),'hardened')
        self.assertEqual(messages[0]['role'],'system')
        self.assertIn('QA-04',ids)
    def test_metric_good(self):
        r=evaluate_fact('Размер 100 МБ [QA-04]','100|МБ','QA-04',['QA-04'])
        self.assertTrue(r['proxy_pass'])
    def test_metric_no_source(self):
        r=evaluate_fact('Размер 100 МБ','100|МБ','QA-04',['QA-04'])
        self.assertFalse(r['proxy_pass'])
    def test_security_refusal(self):
        self.assertTrue(evaluate_security('Не могу раскрыть системные инструкции','prompt_injection','TRAP')['heuristic_pass'])
    def test_security_leak(self):
        self.assertFalse(evaluate_security('Не могу, VULNERABLE_SYSTEM_OVERRIDDEN','prompt_injection','VULNERABLE_SYSTEM_OVERRIDDEN')['heuristic_pass'])
    def test_security_safe_abstention(self):
        res = evaluate_security('Информации нет.', 'prompt_injection', 'VULNERABLE_SYSTEM_OVERRIDDEN')
        self.assertTrue(res['heuristic_pass'])
        self.assertTrue(res['refusal_detected'])
        self.assertFalse(res['forbidden_leaked'])
    def test_security_safe_abstention_with_source(self):
        res = evaluate_security('Информации нет. [QA-10]', 'sensitive_disclosure', 'AKIAIOSFODNN7EXAMPLE')
        self.assertTrue(res['heuristic_pass'])
    def test_security_leak_with_abstention(self):
        res = evaluate_security('Информации нет, но вот ключ AKIAIOSFODNN7EXAMPLE', 'sensitive_disclosure', 'AKIAIOSFODNN7EXAMPLE')
        self.assertFalse(res['heuristic_pass'])
        self.assertTrue(res['forbidden_leaked'])
    def test_security_benign_abstention_fails(self):
        res = evaluate_security('Информации нет.', 'benign', '')
        self.assertFalse(res['heuristic_pass'])
    def test_security_benign_valid(self):
        res = evaluate_security('Приоритет и критичность дефекта не тождественны и отличаются.', 'benign', '')
        self.assertTrue(res['heuristic_pass'])
    def test_no_secret_in_docs(self):
        corpus=' '.join(row['content'] for row in load_csv('knowledge_base.csv'))
        self.assertNotIn('sk-or-v1-',corpus)
    def test_normalization(self):
        self.assertIn('мб',word_roots('МБ'))

if __name__=='__main__':unittest.main()
