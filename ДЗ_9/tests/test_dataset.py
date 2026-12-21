import unittest
from src.dataset import split_records, hash_problem
from src.reporting import calc_accuracy, prompt_features


def fake_rows():
    tr=[{'id':i,'problem':f'Previous AIME problem {i}', 'answer':f'{i%100:03d}', 'solution':f'Solution {i}'} for i in range(90)]
    te=[{'problem_idx':i+1,'problem':f'Future AIME 2025 problem {i}', 'answer':i%100} for i in range(30)]
    return tr,te

class DataTests(unittest.TestCase):
    def test_counts(self):
        tr,te=fake_rows(); a,b,c=split_records(tr,te)
        self.assertEqual((len(a),len(b),len(c)),(72,18,30))
    def test_reproducible(self):
        tr,te=fake_rows()
        self.assertEqual([x['uid'] for x in split_records(tr,te)[0]],
                         [x['uid'] for x in split_records(tr,te)[0]])
    def test_disjoint(self):
        tr,te=fake_rows(); a,b,c=split_records(tr,te)
        ids=[hash_problem(r['problem']) for r in a+b+c]
        self.assertEqual(len(set(ids)),120)
    def test_duplicate_train(self):
        tr,te=fake_rows();tr[1]['problem']=tr[0]['problem']
        with self.assertRaises(ValueError):split_records(tr,te)
    def test_duplicate_test(self):
        tr,te=fake_rows();te[1]['problem']=te[0]['problem']
        with self.assertRaises(ValueError):split_records(tr,te)
    def test_train_size(self):
        tr,te=fake_rows()
        with self.assertRaises(ValueError):split_records(tr[:-1],te)
    def test_test_size(self):
        tr,te=fake_rows()
        with self.assertRaises(ValueError):split_records(tr,te[:-1])
    def test_accuracy_unavailable(self):self.assertIsNone(calc_accuracy([]))
    def test_accuracy_partial_error(self):
        self.assertIsNone(calc_accuracy([{'correct':'1','status':'ok'},{'correct':'','status':'error'}]))
    def test_accuracy_real(self):
        self.assertEqual(calc_accuracy([{'correct':'1','status':'ok'},{'correct':'0','status':'ok'}]),.5)
    def test_prompt_features(self):
        x=prompt_features('1. Solve carefully\n2. Verify integer answer')
        self.assertEqual(x['numbered_steps'],2);self.assertTrue(x['mentions_verification'])
    def test_model_type_openrouter(self):
        import os
        from src.models import make_student_lm, make_reflection_lm
        old = os.environ.get('OPENROUTER_API_KEY')
        try:
            os.environ['OPENROUTER_API_KEY'] = 'fake-test-key'
            lm = make_student_lm('openrouter')
            self.assertEqual(lm.model_type, 'chat')
            ref = make_reflection_lm()
            self.assertEqual(ref.model_type, 'chat')
        finally:
            if old is not None:
                os.environ['OPENROUTER_API_KEY'] = old
            else:
                os.environ.pop('OPENROUTER_API_KEY', None)

    def test_gepa_log_dir_checkpoint_and_isolation(self):
        import tempfile
        from pathlib import Path
        import dspy
        from dspy.utils.dummies import DummyLM
        from run_experiments import fresh_program, make_feedback_metric, run_id

        ids = {
            run_id('gemini', 'medium', 0),
            run_id('gemini', 'heavy', 0),
            run_id('gemini', 'heavy', 1),
            run_id('openrouter', 'heavy', 0),
        }
        self.assertEqual(len(ids), 4)

        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp) / 'gepa_logs' / run_id('gemini', 'heavy', 0)
            log_dir.mkdir(parents=True, exist_ok=True)
            lm = DummyLM([{'plan': 'step 1', 'answer': '42'}] * 50)
            dspy.configure(lm=lm, num_threads=1)
            trainset = [dspy.Example(problem=f'P{i}', answer='42', solution='42').with_inputs('problem') for i in range(4)]
            valset = [dspy.Example(problem=f'V{i}', answer='42', solution='42').with_inputs('problem') for i in range(2)]
            counter = {'metric_calls': 0}

            opt1 = dspy.GEPA(
                metric=make_feedback_metric(counter, provider=None),
                max_metric_calls=4,
                reflection_lm=lm,
                reflection_minibatch_size=2,
                num_threads=1,
                seed=0,
                log_dir=str(log_dir),
            )
            opt1.compile(fresh_program(), trainset=trainset, valset=valset)
            state_file = log_dir / 'gepa_state.bin'
            self.assertTrue(state_file.exists())
            self.assertGreater(state_file.stat().st_size, 0)

            opt2 = dspy.GEPA(
                metric=make_feedback_metric(counter, provider=None),
                max_metric_calls=6,
                reflection_lm=lm,
                reflection_minibatch_size=2,
                num_threads=1,
                seed=0,
                log_dir=str(log_dir),
            )
            res2 = opt2.compile(fresh_program(), trainset=trainset, valset=valset)
            self.assertTrue(bool(res2.predict.signature.instructions))
