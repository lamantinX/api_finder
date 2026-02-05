# Ultimate API Doc Finder (single-file)

Документация для `ultimate_api_doc_finder_single.py`.

Скрипт ищет ссылки на документацию API-методов и (опционально) валидирует найденные ссылки через LLM.
Поддерживает кэширование, `resume` после обрыва и финальный отчет.

## Что делает скрипт

1. Загружает список методов из JSON.
2. Находит doc root для каждого сервиса:
- `manual_doc_roots.json`
- встроенный список известных сервисов
- fallback из `method_link`
- fallback через Gemini (если есть `GEMINI_API_KEY`)
3. Ищет страницу метода через SerpAPI.
- Базовый query: `site:<root_url> "<method_name>" endpoint`
4. Ранжирует кандидатов и выбирает лучший URL.
5. Опционально валидирует URL через OpenRouter.
- Ответ валидатора: только `yes` или `no`.
6. Формирует итоговые JSON-файлы с метриками.

## Требования

- Python 3.10+
- Пакеты:
- `requests`
- `python-dotenv`
- `beautifulsoup4` (опционально, но желательно)
- `google-genai` (опционально, если используете Gemini doc-root)

Установка:

```bash
pip install requests python-dotenv beautifulsoup4 google-genai
```

## Ключи и ENV

Обязательный:

- `SERPAPI_KEY`

Опциональные:

- `GEMINI_API_KEY`
- `OPENROUTER_API_KEY`
- `API_FINDER_DB_PATH` (путь к SQLite БД, по умолчанию `ultimate_api_doc_finder.sqlite3`)

Лимиты/тюнинг:

- `SERPAPI_MAX_QUERIES_PER_METHOD`
- `SERPAPI_MAX_QUERIES_TOTAL`
- `SERPAPI_NUM_RESULTS`
- `SERPAPI_REQUEST_DELAY`
- `SERPAPI_MAX_RETRIES`
- `SERPAPI_CACHE_TTL_HOURS`
- `GEMINI_MAX_REQUESTS`
- `OPENROUTER_MAX_REQUESTS`
- `OPENROUTER_MAX_TOKENS`
- `OPENROUTER_MAX_CONTENT_CHARS`
- `OPENROUTER_REQUEST_DELAY`
- `MAX_METHODS`
- `MIN_SCORE_TO_VALIDATE`

## Входной формат

Файл методов (например `api_methods5.json`) должен быть массивом:

```json
[
  {
    "name": "MTS Link",
    "method": "Get participants",
    "method_link": "https://help.mts-link.ru/..."
  }
]
```

Поля:

- `name` - сервис
- `method` - название метода
- `method_link` - исходная ссылка/подсказка (может быть пустой)

## Запуск

Базовый:

```bash
python ultimate_api_doc_finder_single.py --methods-file api_methods5.json
```

Запуск без `resume`:

```bash
python ultimate_api_doc_finder_single.py --methods-file api_methods5.json --no-resume
```

Запуск без LLM-валидации:

```bash
python ultimate_api_doc_finder_single.py --methods-file api_methods5.json --no-validation
```

CLI параметры:

- `--methods-file` (default: `api_methods5.json`)
- `--doc-roots-output` (default: `ultimate_doc_roots.json`)
- `--search-output` (default: `ultimate_search_results2.json`)
- `--validation-output` (default: `ultimate_validated_results.json`)
- `--final-output` (default: `ultimate_final_report.json`)
- `--no-resume`
- `--no-validation`

## Кэш и resume

Используется SQLite:

- `serpapi_query_cache` - кэш выдачи SerpAPI по query
- `method_state` - статусы методов (`searching`, `done`, `failed_retryable`, `failed_final`)
- `validation_cache` - кэш LLM-валидации

Поведение:

- При `resume` скрипт пропускает уже обработанные `method_id`.
- Прогресс пишется по ходу выполнения, поэтому можно безопасно перезапускать.

## Валидация LLM

Валидация проверяет, является ли URL именно страницей документации метода.

Формат ответа модели:

- только `YES` или `NO` (в коде нормализуется к `yes/no`)

В `validated_results`:

- `validation_result`: `yes` или `no`
- `validation_yes_no`: дублирующее поле `yes/no` для удобства фильтрации

## Выходные файлы

- `ultimate_doc_roots.json` - найденные doc roots
- `ultimate_search_results2.json` - результаты поиска/ранжирования методов
- `ultimate_validated_results.json` - результаты LLM-валидации
- `ultimate_final_report.json` - итоговый объединенный отчет

Ключевые поля финального отчета:

- `summary.total_methods`
- `summary.found_by_search`
- `summary.validated_by_llm`
- `summary.confirmed_by_llm` (сколько `yes`)
- `summary.llm_yes_count`
- `summary.llm_no_count`
- `summary.final_success_rate`

## Ограничения

- Для JS-heavy страниц качество зависит от доступности fallback-извлечения текста.
- Валидация основана на тексте страницы и может требовать повторного прогона после изменения промпта/кэша.
- Для больших наборов (6000+) рекомендуется:
- включенный `resume`
- аккуратные лимиты `SERPAPI_*`/`OPENROUTER_*`
- хранение БД на быстром диске.

