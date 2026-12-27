# MK Family: AI-гид в WhatsApp (первая версия)

## Запуск
    pip install -r requirements.txt
    uvicorn app:app --host 0.0.0.0 --port 8000
Веб-чат: `/`. Тесты диалогов: `python test.py`.

## Переменные окружения (не коммитить)
- `LLM_URL` (полный адрес /chat/completions, OpenAI-совместимый), `LLM_KEY`, `LLM_MODEL` — необязательно, без них работают правила.
- `OPERATOR_TOKEN` — заказы: `/operator?token=...`

## WhatsApp (песочница Twilio)
1. Разверните на хостинге (например Render): старт `uvicorn app:app --host 0.0.0.0 --port $PORT`.
2. Twilio → Messaging → Try WhatsApp → Sandbox settings → "When a message comes in": `https://ВАШ-АДРЕС/whatsapp`, метод POST.
3. Отправьте со своего телефона `join ...` на номер песочницы.

## Как устроено
Модель только извлекает параметры из текста. Ресторан, блюда, цены и суммы считает код по `menu.json`.

## Ограничения
Ответы пока только на русском. Сессии хранятся в памяти и теряются при перезапуске. Подпись запросов Twilio не проверяется.

## WhatsApp через Meta (тестовый номер)
Переменные на хостинге: `META_TOKEN` (токен из API Setup, временный действует около суток), `META_VERIFY` (любое своё слово).
В Meta → WhatsApp → Configuration: Callback URL `https://ВАШ-АДРЕС/meta`, Verify token = `META_VERIFY`, подписаться на поле `messages`.
Свой номер добавьте в получатели в API Setup. Жюри даётся ссылка на веб-чат `/`.
