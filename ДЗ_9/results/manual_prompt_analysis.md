# Ручной сравнительный анализ математических промптов GEPA

В данном документе я провожу детальный качественный и количественный разбор инструкций, полученных в ходе экспериментов с алгоритмом GEPA (Generative Prompt Adaptation) в DSPy на задачах математических олимпиад AIME.

## 1. Сравниваемые инструкции

### Базовый промпт (Baseline)
```text
Solve the AIME math problem accurately. End with ONE integer from 0 to 999, without extra formatting.
```
- Длина: 101 символ, 17 слов, 1 строка.
- Нумерованные шаги: 0.
- Требование к формату: присутствует (целое число от 0 до 999).
- Требование к самопроверке: отсутствует.

### Промпт OpenRouter (GEPA medium, seed 0, модель openai/gpt-4o-mini)
```text
Solve the AIME math problem accurately. End with ONE integer from 0 to 999, without extra formatting.
```
- Длина: 101 символ, 17 слов, 1 строка.
- Нумерованные шаги: 0.
- Требование к формату: присутствует.
- Требование к самопроверке: отсутствует.

### Промпт Gemini (GEPA medium, seed 0, модель gemini-3.5-flash-lite, Парето-программа 1)
```text
Carefully read and solve the given AIME math problem. Apply rigorous mathematical reasoning, appropriate formulas (such as volume formulas for geometric solids, algebraic manipulation, or modular arithmetic), and double-check all calculations to ensure absolute accuracy. End your response with ONE integer from 0 to 999 representing the final answer, without any extra formatting or text.
```
- Длина: 389 символов, 55 слов, 1 строка.
- Нумерованные шаги: 0.
- Требование к формату: присутствует (целое число от 0 до 999, строго без лишнего текста).
- Требование к самопроверке: присутствует ("double-check all calculations to ensure absolute accuracy").

### Кандидат Парето Gemini (Итерация 14, расширенная предметная специализация)
```text
Carefully read and solve the given advanced mathematics competition problem (such as AIME). Apply rigorous mathematical reasoning, appropriate geometric, algebraic, and number-theoretic theorems and formulas (such as volume formulas, Law of Cosines, vector dot products and determinants, properties of symmedians, and polynomial equations), and double-check all calculations to ensure absolute accuracy. End your response with ONE integer from 0 to 999 representing the final answer, without any extra formatting or text.
```
- Длина: 462 символа, 59 слов, 1 строка.
- Предметные указания: теорема косинусов, симедианы, векторные определители, формулы объема, многочлены.

### Кандидат Парето Gemini (Итерация 15, олимпиадная геометрия)
```text
Carefully read and solve the given AIME math problem. Apply rigorous mathematical reasoning, appropriate geometric and algebraic theorems (such as similar triangles, power of a point, Euler's formula $OI^2 = R(R-2r)$, trigonometric identities, complex numbers, and coordinate geometry), and double-check all calculations to ensure absolute accuracy. End your response with ONE integer from 0 to 999 representing the final answer, without any extra formatting or text.
```
- Длина: 472 символа, 60 слов, 1 строка.
- Предметные указания: степень точки, формула Эйлера для расстояния между центрами вписанной и описанной окружностей, подобие треугольников, тригонометрия.

---

## 2. Структурный и семантический анализ

### Длина и лаконичность
1. Базовый промпт предельно краток (101 символ). Он задает только цель и ограничение на формат ответа.
2. Оптимизация на Gemini привела к существенному удлинению инструкции (с 101 до 389 символов в основной Парето-программе и до 462-472 символов в отдельных кандидатах, рост почти в 4 раза). При этом удлинение произошло не за счет пустых вводных слов, а за счет перечисления конкретных олимпиадных методов.
3. Оптимизация на OpenRouter сохранила базовую краткость. Причина кроется в поведении модели `gpt-4o-mini`: при попытке рефлексии добавить развернутые рассуждения модель часто выводила объяснения вокруг ответа (например, "The answer is 123"), что приводило к провалу строгого парсера `parse_answer()`. Поэтому в Парето-наборе OpenRouter сохранилась максимально строгая и сжатая формулировка.

### Детализация и олимпиадные подсказки (Domain Hints)
В ходе эволюции промптов для Gemini модель-рефлексия явно выделила типичные ошибки на валидационной выборке:
- Геометрические стереометрические задачи: добавлены явные упоминания формул объемов и теоремы косинусов.
- Планиметрия повышенной сложности: добавлены свойства симедиан, степень точки и формула Эйлера $OI^2 = R(R-2r)$.
- Теория чисел и алгебра: добавлены указания на модулярную арифметику, свойства многочленов и периодичность последовательностей.

Такие специфические термины выступают в роли триггеров внимания (attention primers) для декодера LLM. Они активируют релевантные контексты олимпиадной математики в весах модели до генерации основного хода решения.

### Проверка ответа (Verification)
Ключевое качественное отличие оптимизированного промпта Gemini от базового заключается в добавлении явной директивы верификации:
`double-check all calculations to ensure absolute accuracy`.
В математических соревнованиях AIME арифметические ошибки на последних шагах вычислений составляют до половины всех неверных ответов. Прямой призыв к перепроверке вычислений стимулирует модель проводить проверку промежуточных результатов в блоке `Reasoning`.

### Форматирование выходных данных (Formatting Constraints)
Все успешные варианты промптов сохраняют жесткое требование:
`End your response with ONE integer from 0 to 999 representing the final answer, without any extra formatting or text.`
Это требование критически важно, так как оценивание в ДЗ 9 построено на строгом парсере:
- Ответ должен быть строго целым числом в диапазоне 0..999.
- Наличие LaTeX-оберток вроде `\boxed{}` в блоке `Answer:` или постороннего текста трактуется тестовой системой как ошибка, если число не удается изолировать однозначно.

---

## 3. Риски переобучения (Overfitting) против генерализации

1. **Риск специфических триггеров:** Добавление узких терминов (например, формулы Эйлера или симедиан) помогает на задачах, где эти концепции нужны, но может сбивать модель на комбинаторных или теоретико-числовых задачах, подталкивая ее искать геометрию там, где ее нет.
2. **Баланс между универсальностью и специализацией:** Парето-программа 1 (389 символов, 55 слов) предлагает сбалансированный набор подсказок (объемы, алгебра, модулярная арифметика). После завершения независимой итоговой оценки на всех 120 задачах она подтвердила рост точности на `val` с 11.1% (2/18) до 16.7% (3/18) и на независимом `test` AIME 2025 с 13.3% (4/30) до 20.0% (6/30). Более узкие варианты (итерации 14 и 15) демонстрируют локальные эвристики для конкретных разделов математики.
3. **Различия архитектур:** Модель `gemini-3.5-flash-lite` благодаря развитому механизму reasoning способна эффективно воспринимать длинные концептуальные инструкции, тогда как `gpt-4o-mini` более чувствительна к строгости формулировок и требует минималистичного промпта во избежание сбоев форматирования.
