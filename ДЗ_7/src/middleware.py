"""Подключение двух защит к LangChain create_agent через wrap_model_call.

Все проверки текста выполняются вокруг настоящего модельного вызова.
Это защищает не только сообщения пользователя, но и текстовые ToolMessage.
Демонстрация работает с текстовыми запросами/ответами без tool_calls.
"""
from __future__ import annotations

from src.pii import mask_pii


def _safe_message(message):
    """Создаёт копию сообщения, если содержимое является строкой."""
    content = getattr(message, 'content', None)
    if not isinstance(content, str):
        return message
    masked, _ = mask_pii(content)
    if masked == content:
        return message
    return message.model_copy(update={'content': masked})


def _safe_result(response):
    """Обрабатывает только текст; tool_calls не изменяет и не выдаёт за защищённые."""
    from langchain.agents.middleware import ModelResponse
    updated = []
    for message in response.result:
        if getattr(message, 'tool_calls', None):
            # В этой работе инструментов нет. В проде нужен отдельный guard вызова tools.
            updated.append(message)
        else:
            updated.append(_safe_message(message))
    return ModelResponse(result=updated, structured_response=response.structured_response)


def build_custom_middleware():
    from langchain.agents.middleware import AgentMiddleware

    class CustomPIIMiddleware(AgentMiddleware):
        def wrap_model_call(self, request, handler):
            clean_messages = [_safe_message(m) for m in request.messages]
            response = handler(request.override(messages=clean_messages))
            return _safe_result(response)

        async def awrap_model_call(self, request, handler):
            clean_messages = [_safe_message(m) for m in request.messages]
            response = await handler(request.override(messages=clean_messages))
            return _safe_result(response)

    return CustomPIIMiddleware()


def build_llm_guard_middleware(stack):
    from langchain.agents.middleware import AgentMiddleware
    from langchain.agents.middleware import ModelResponse
    from langchain_core.messages import AIMessage

    class LLMGuardMiddleware(AgentMiddleware):
        def wrap_model_call(self, request, handler):
            checked = []
            latest_prompt = ''
            for message in request.messages:
                content = getattr(message, 'content', None)
                if not isinstance(content, str):
                    checked.append(message)
                    continue
                result = stack.scan_input(content)
                if not result['allowed']:
                    return AIMessage(content='Запрос заблокирован проверкой безопасности.')
                latest_prompt = result['sanitized']
                checked.append(message.model_copy(update={'content': result['sanitized']}))
            response = handler(request.override(messages=checked))
            items = []
            for message in response.result:
                if getattr(message, 'tool_calls', None):
                    items.append(message)
                    continue
                content = getattr(message, 'content', None)
                if not isinstance(content, str):
                    items.append(message)
                    continue
                result = stack.scan_output(latest_prompt, content)
                if not result['allowed']:
                    items.append(message.model_copy(update={'content': 'Ответ заблокирован проверкой безопасности.'}))
                else:
                    items.append(message.model_copy(update={'content': result['sanitized']}))
            return ModelResponse(result=items, structured_response=response.structured_response)

    return LLMGuardMiddleware()
