import unittest
from src.pii import detect_pii, mask_pii, _luhn

class TestCustomPII(unittest.TestCase):
    def test_email(self):
        value, types = mask_pii('Напиши anna.ivanova@example.org')
        self.assertIn('[PII:email]', value)
        self.assertNotIn('anna.ivanova@example.org', value)
        self.assertEqual(types, ['email'])

    def test_phone(self):
        value, types = mask_pii('Позвони +7 (912) 345-67-89')
        self.assertIn('phone', types)
        self.assertNotIn('912', value)

    def test_name(self):
        value, types = mask_pii('Иван Петров согласовал встречу')
        self.assertIn('name', types)
        self.assertNotIn('Петров', value)

    def test_card_luhn(self):
        value, types = mask_pii('Карта 4111 1111 1111 1111')
        self.assertIn('credit_card', types)
        self.assertNotIn('4111', value)
        self.assertFalse(_luhn('1234567890123456'))

    def test_passport(self):
        value, types = mask_pii('Паспорт 4508 123456')
        self.assertIn('passport', types)
        self.assertNotIn('4508', value)

    def test_clean(self):
        text = 'Нужно проверить срок задачи в Jira'
        self.assertEqual(mask_pii(text), (text, []))

    def test_unsupported_obfuscation(self):
        self.assertEqual(detect_pii('anna [at] example dot org'), [])

    def test_wrong_input(self):
        with self.assertRaises(TypeError):
            detect_pii(None)

if __name__ == '__main__':
    unittest.main()
