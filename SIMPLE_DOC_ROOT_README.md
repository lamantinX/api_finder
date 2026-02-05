# Simple Doc Root Finder

Упрощенный скрипт для поиска корня документации API сервисов через SerpAPI Google AI Mode с одним запросом на сервис.

## Описание

`SimpleDocRootFinder` - это облегченная версия `EnhancedAPIDocFinder`, которая фокусируется только на поиске корневых страниц документации API, а не конкретных методов. Использует только один запрос к SerpAPI Google AI Mode для каждого сервиса.

## Основные отличия от Enhanced версии

- **Один запрос**: Делает только один запрос к SerpAPI Google AI Mode вместо множественных fallback запросов
- **Только корень документации**: Ищет главную страницу документации API, а не конкретные методы
- **Синхронная обработка**: Обрабатывает сервисы последовательно, без асинхронности
- **Упрощенная логика**: Убраны сложные стратегии поиска OpenAPI спецификаций

## Установка

1. Установите зависимости:
```bash
pip install serpapi python-dotenv
```

2. Создайте файл `.env` с вашим ключом SerpAPI:
```
SERPAPI_KEY=your_serpapi_key_here
```

## Использование

### Базовое использование

```python
from simple_doc_root_finder import SimpleDocRootFinder

# Инициализация
finder = SimpleDocRootFinder()

# Поиск корня документации для одного сервиса
result = finder.find_doc_root("HubSpot")
if result:
    print(f"Найдена документация: {result['doc_root_url']}")
```

### Обработка списка сервисов

```python
# Список сервисов для поиска
services = ["HubSpot", "Slack", "Stripe", "GitHub"]

# Поиск и сохранение результатов
results = finder.process_services_list(services, "doc_roots.json")
```

### Извлечение сервисов из файла методов

```python
# Извлекает уникальные сервисы из файла с методами и ищет их документацию
results = finder.process_methods_file("api_methods.json", "doc_roots_from_methods.json")
```

## Запуск тестов

```bash
# Запуск основного скрипта с тестовыми данными
python simple_doc_root_finder.py

# Запуск тестового скрипта
python test_simple_doc_root.py
```

## Структура результатов

Результат для каждого сервиса:

```json
{
  "service": "HubSpot",
  "doc_root_url": "https://developers.hubspot.com",
  "type": "documentation_root",
  "description": "Корень документации для HubSpot API"
}
```

## Логирование

Скрипт создает лог-файл `simple_doc_root_finder.log` с подробной информацией о процессе поиска.

## Примеры ожидаемых результатов

- **HubSpot**: `https://developers.hubspot.com`
- **Slack**: `https://api.slack.com`
- **Stripe**: `https://docs.stripe.com/api`
- **GitHub**: `https://docs.github.com/en/rest`
- **Telegram Bot**: `https://core.telegram.org/bots/api`

## Ограничения

- Использует только Google AI Mode (один запрос на сервис)
- Не ищет конкретные методы API
- Синхронная обработка (медленнее для больших списков)
- Зависит от качества ответов SerpAPI Google AI Mode

## Преимущества

- Простота использования
- Минимальное потребление API квот SerpAPI
- Быстрая настройка и запуск
- Фокус на главных страницах документации
- Меньше ложных срабатываний

## Когда использовать

- Когда нужно найти только главные страницы документации API
- При ограниченной квоте SerpAPI
- Для быстрого обзора доступной документации сервисов
- Как первый шаг перед более детальным анализом методов