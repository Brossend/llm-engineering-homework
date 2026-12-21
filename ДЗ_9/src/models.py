"""Провайдеры LLM; учёт ключей только через переменные окружения."""
import os

PROVIDERS = ('openrouter', 'gemini', 'openai_direct')


def has_credentials(provider):
    key = {
        'openrouter': 'OPENROUTER_API_KEY',
        'gemini': 'GEMINI_API_KEY',
        'openai_direct': 'OPENAI_API_KEY',
    }[provider]
    return bool(os.getenv(key))


def make_student_lm(provider):
    import dspy
    if provider == 'openrouter':
        key = os.environ['OPENROUTER_API_KEY']
        model = os.getenv('GEPA_OPENROUTER_MODEL', 'openai/gpt-4o-mini')
        # Префикс openai/ является транспортом DSPy, после него полный ID OpenRouter.
        # model_type='chat' использует /v1/chat/completions, где OpenRouter корректно применяет max_tokens.
        # max_tokens=350 обеспечивает достаточный запас для ChainOfThought и гарантирует отсутствие 402 при строгом резервировании OpenRouter.
        return dspy.LM('openai/' + model, api_base='https://openrouter.ai/api/v1',
                       api_key=key, temperature=0.0, max_tokens=350, cache=False,
                       model_type='chat')
    if provider == 'gemini':
        model = os.getenv('GEPA_GEMINI_MODEL', 'gemini-3.5-flash-lite')
        return dspy.LM('gemini/' + model,
                       api_key=os.environ['GEMINI_API_KEY'],
                       temperature=0.0, max_tokens=1024, cache=False,
                       num_retries=8)
    if provider == 'openai_direct':
        return dspy.LM('openai/' + os.getenv('GEPA_OPENAI_MODEL', 'gpt-4o-mini'),
                       api_key=os.environ['OPENAI_API_KEY'],
                       temperature=0.0, max_tokens=2048, cache=False)
    raise ValueError(f'Неизвестный провайдер {provider}')


def make_reflection_lm(provider=None):
    import dspy
    # Если провайдер Gemini или явно задан в окружении - используем бесплатный Gemini API.
    if provider == 'gemini' or os.getenv('GEPA_REFLECTION_PROVIDER') == 'gemini':
        key = os.environ.get('GEMINI_API_KEY')
        if not key:
            raise RuntimeError('Для reflection LM на Gemini установи GEMINI_API_KEY')
        model = os.getenv('GEPA_GEMINI_REFLECTION_MODEL', 'gemini-3.5-flash-lite')
        return dspy.LM('gemini/' + model, api_key=key,
                       temperature=1.0, max_tokens=2048, cache=False,
                       num_retries=8)
    key = os.environ.get('OPENROUTER_API_KEY')
    if not key:
        raise RuntimeError('Для reflection LM установи OPENROUTER_API_KEY')
    # model_type='chat' исключает 402 ошибку бронирования токенов в OpenRouter для gpt-4.1-mini.
    return dspy.LM('openai/' + os.getenv('GEPA_REFLECTION_MODEL', 'openai/gpt-4.1-mini'),
                   api_base='https://openrouter.ai/api/v1', api_key=key,
                   temperature=1.0, max_tokens=4096, cache=False,
                   model_type='chat')
