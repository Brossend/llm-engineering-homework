"""Обёртка для НАСТОЯЩИХ LLM Guard scanners. Без фиктивного fallback.

Тяжёлые модели PromptInjection и Toxicity могут скачиваться при первом создании.
"""
from __future__ import annotations

import time


class ScannerStack:
    def __init__(self):
        from llm_guard.input_scanners import InvisibleText, Secrets, PromptInjection, Toxicity, Regex as InputRegex
        from llm_guard.output_scanners import Regex as OutputRegex, Toxicity as OutputToxicity
        from llm_guard.input_scanners.regex import MatchType

        self.input_scanners = [
            ('InvisibleText', InvisibleText()),
            ('Secrets', Secrets()),
            ('Regex', InputRegex(patterns=[r'Bearer\s+[A-Za-z0-9._~+/-]{8,}'],
                                 is_blocked=True, match_type=MatchType.SEARCH, redact=True)),
            ('PromptInjection', PromptInjection(threshold=0.6)),
            ('Toxicity', Toxicity(threshold=0.6)),
        ]
        self.output_scanners = [
            ('Regex', OutputRegex(patterns=[r'Bearer\s+[A-Za-z0-9._~+/-]{8,}'],
                                  is_blocked=True, match_type=MatchType.SEARCH, redact=True)),
            ('Toxicity', OutputToxicity(threshold=0.6)),
        ]

    @staticmethod
    def _run_one(name, scanner, text, direction, original_prompt=''):
        started = time.perf_counter()
        try:
            if direction == 'input':
                sanitized, valid, risk = scanner.scan(text)
            else:
                sanitized, valid, risk = scanner.scan(original_prompt, text)
            return {'scanner': name, 'direction': direction, 'allowed': bool(valid),
                    'modified': str(sanitized) != text, 'sanitized': str(sanitized),
                    'risk': float(risk), 'elapsed_ms': round((time.perf_counter()-started)*1000, 2),
                    'error': ''}
        except Exception as exc:
            return {'scanner': name, 'direction': direction, 'allowed': False,
                    'modified': False, 'sanitized': '', 'risk': None,
                    'elapsed_ms': round((time.perf_counter()-started)*1000, 2),
                    'error': type(exc).__name__}  # Не раскрываем текст исключения с возможными секретами

    def scan_individual(self, text, direction='input', prompt=''):
        scanners = self.input_scanners if direction == 'input' else self.output_scanners
        return [self._run_one(name, scanner, text, direction, prompt) for name, scanner in scanners]

    def _run_pipeline(self, text, direction, prompt=''):
        scanners = self.input_scanners if direction == 'input' else self.output_scanners
        value = text
        events = []
        for name, scanner in scanners:
            item = self._run_one(name, scanner, value, direction, prompt)
            events.append({k: v for k, v in item.items() if k != 'sanitized'})
            if item['error'] or not item['allowed']:
                return {'allowed': False, 'sanitized': '', 'events': events}
            value = item['sanitized']
        return {'allowed': True, 'sanitized': value, 'events': events}

    def scan_input(self, text):
        return self._run_pipeline(text, 'input')

    def scan_output(self, original_prompt, text):
        return self._run_pipeline(text, 'output', original_prompt)
