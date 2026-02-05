# SerpAPI Doc Root Finder

Скрипт для поиска корня документации API через SerpAPI Google Search.

## Особенности

- **Фокус на корне документации**: Ищет только основные домены документации (docs.platform.com, developer.platform.com, api.platform.com)
- **Использует SerpAPI**: Более стабильный и надежный поиск через Google Search API
- **Отслеживание прогресса**: Автоматически сохраняет прогресс и пропускает уже обработанные платформы
- **Валидация URL**: Опциональная проверка доступности найденных доменов
- **Кэширование**: Избегает повторных запросов для одинаковых платформ
- **Умная фильтрация**: Исключает нерелевантные сайты (GitHub репозитории, StackOverflow, блоги)

## Установка

1. Установите зависимости:
```bash
pip install -r requirements.txt
```

2. Настройте API ключ SerpAPI в файле `.env`:
```
SERPAPI_KEY=your_serpapi_key_here
```

## Использование

### Базовый запуск
```bash
python serpapi_doc_root_finder.py --input api_methods.json --output doc_roots.json
```

### С валидацией URL
```bash
python serpapi_doc_root_finder.py --input api_methods.json --output doc_roots.json --validate
```

### С увеличенной задержкой между запросами
```bash
python serpapi_doc_root_finder.py --input api_methods.json --output doc_roots.json --delay 2.0
```

## Формат входных данных

Входной JSON файл должен содержать массив объектов с полем `name`:

```json
[
  {
    "name": "Todoist API - Create Task",
    "url": "https://developer.todoist.com/rest/v2/#create-a-new-task"
  },
  {
    "name": "GitHub API - Create Repository", 
    "url": "https://docs.github.com/en/rest/repos/repos#create-a-repository"
  }
]
```

## Формат выходных данных

Выходной JSON файл содержит информацию о найденных доменах документации:

```json
[
  {
    "platform": "Todoist",
    "documentation_domain": "developer.todoist.com",
    "score": 15,
    "sample_urls": [
      "https://developer.todoist.com/rest/v2/",
      "https://developer.todoist.com/guides/"
    ],
    "sample_titles": [
      "Todoist API Documentation",
      "Developer Guides - Todoist"
    ],
    "domain_valid": true,
    "error": null
  }
]
```

### Поля результата

- **platform**: Название платформы (извлекается из поля `name`)
- **documentation_domain**: Найденный домен документации
- **score**: Оценка релевантности (чем выше, тем лучше)
- **sample_urls**: Примеры найденных URL на этом домене
- **sample_titles**: Примеры заголовков страниц
- **domain_valid**: Результат валидации домена (если включена)
- **error**: Описание ошибки (если произошла)

## Алгоритм работы

1. **Извлечение платформ**: Из входного файла извлекаются уникальные названия платформ
2. **Множественный поиск**: Для каждой платформы выполняется несколько поисковых запросов:
   - `{Platform} API documentation`
   - `{Platform} developer documentation`
   - `{Platform} API reference`
   - `site:docs.{platform}.com`
   - `site:developer.{platform}.com`
   - `site:api.{platform}.com`

3. **Фильтрация результатов**: Исключаются нерелевантные сайты (GitHub, StackOverflow, блоги)
4. **Оценка доменов**: Каждый найденный домен получает оценку на основе:
   - Ключевых слов в домене (`docs`, `developer`, `api`)
   - Ключевых слов в заголовке страницы
   - Соответствия названию платформы
5. **Выбор лучшего**: Возвращается домен с наивысшей оценкой

## Паттерны документации

Скрипт ищет домены, соответствующие следующим паттернам:

- `developer.*.com` (например, developer.todoist.com)
- `docs.*.com` (например, docs.github.com)
- `api.*.com` (например, api.slack.com)
- `*.com/docs` (например, stripe.com/docs)
- `*.com/api` (например, example.com/api)
- `*.com/developer` (например, example.com/developer)
- `apidoc.*` (например, apidoc.planfact.io)
- `*.github.io` (GitHub Pages документация)
- `*.readme.io` (ReadMe.io документация)

## Исключения

Автоматически исключаются следующие типы сайтов:

- GitHub репозитории (кроме GitHub Pages)
- StackOverflow
- Социальные сети (Twitter, Facebook, LinkedIn)
- Блоги и новостные сайты
- Сайты поддержки

## Тестирование

Запустите тесты:

```bash
python test_serpapi_root_finder.py
```

Тесты проверяют:
- Парсинг названий платформ
- Определение URL документации
- Извлечение доменов
- Поиск документации (требует API ключ)

## Ограничения

- **Требует SerpAPI ключ**: Бесплатный план предоставляет 100 запросов в месяц
- **Задержки между запросами**: Рекомендуется минимум 1 секунда для избежания rate limiting
- **Языковые ограничения**: Оптимизирован для англоязычной документации

## Сравнение с другими скриптами

| Особенность | SerpAPI Root Finder | Grounding API Finder | Enhanced API Finder |
|-------------|-------------------|---------------------|-------------------|
| Поиск корня документации | ✅ Основная цель | ❌ Ищет конкретные методы | ❌ Ищет конкретные методы |
| Стабильность поиска | ✅ SerpAPI | ⚠️ Google Grounding | ⚠️ Зависит от парсинга |
| Скорость | ⚠️ Медленнее | ✅ Быстрее | ✅ Быстрее |
| Точность для корня | ✅ Высокая | ❌ Низкая | ❌ Низкая |
| Стоимость | 💰 Платный API | 🆓 Бесплатный | 🆓 Бесплатный |

## Примеры использования

### Поиск доменов для популярных API
```bash
# Создать тестовый файл с популярными API
echo '[
  {"name": "GitHub API - Get User"},
  {"name": "Slack API - Send Message"},
  {"name": "Stripe API - Create Payment"}
]' > popular_apis.json

# Найти домены документации
python serpapi_doc_root_finder.py --input popular_apis.json --output api_domains.json --validate
```

### Обработка большого файла с прогрессом
```bash
# Запуск с сохранением прогресса
python serpapi_doc_root_finder.py --input large_api_list.json --output domains_progress.json --delay 1.5

# При прерывании можно безопасно перезапустить - уже обработанные платформы будут пропущены
```

## Получение SerpAPI ключа

1. Зарегистрируйтесь на [serpapi.com](https://serpapi.com/)
2. Получите бесплатный API ключ (100 запросов/месяц)
3. Добавьте ключ в файл `.env`:
   ```
   SERPAPI_KEY=your_api_key_here
   ```

## Устранение неполадок

### Ошибка "SERPAPI_KEY не найден"
Убедитесь, что файл `.env` содержит корректный API ключ.

### Медленная работа
Увеличьте задержку между запросами параметром `--delay`.

### Не найдены домены
Проверьте правильность названий платформ во входном файле.

### Rate limiting
SerpAPI имеет ограничения на количество запросов. При превышении увеличьте задержку или используйте платный план.