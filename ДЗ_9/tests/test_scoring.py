import unittest
from src.scoring import parse_answer, grade, feedback

class ScoringTests(unittest.TestCase):
    def test_integer(self): self.assertEqual(parse_answer('42'),42)
    def test_leading_zero(self): self.assertEqual(parse_answer('007'),7)
    def test_boxed(self): self.assertEqual(parse_answer(r'\boxed{042}'),42)
    def test_boxed_math(self): self.assertEqual(parse_answer(r'$\boxed{42}$'),42)
    def test_empty(self): self.assertIsNone(parse_answer(''))
    def test_reject_reasoning_numbers(self): self.assertIsNone(parse_answer('I calculated 2+2 = 4'))
    def test_reject_unsafe_extraction(self): self.assertIsNone(parse_answer('42 or 43'))
    def test_reject_negative(self): self.assertIsNone(parse_answer('-1'))
    def test_reject_out_of_range(self): self.assertIsNone(parse_answer('1000'))
    def test_correct(self): self.assertEqual(grade('042',42),1)
    def test_wrong(self): self.assertEqual(grade('042','41'),0)
    def test_invalid_gold(self):
        with self.assertRaises(ValueError): grade('wat','42')
    def test_feedback_correct(self):
        score,text=feedback('42','42','use algebra')
        self.assertEqual(score,1); self.assertIn('use algebra',text)
    def test_feedback_unparseable(self):
        score,text=feedback('42','Answer: 42')
        self.assertEqual(score,0); self.assertIn('не является',text)
