# API Documentation Finder

Программа для автоматического поиска ссылок на документацию API методов.

## Возможности

1. **Прямой поиск OpenAPI спецификаций** - программа пытается найти машиночитаемые спецификации (OpenAPI/Swagger) на стандартных путях
2. **Поиск через SerpAPI Google AI Mode** - если прямой поиск не дал результатов, используется Google AI для поиска документации

## Установка

```bash
pip install -r requirements.txt
```

## Использование

1. Подготовьте файл `api_methods.json` с методами в формате:
```json
[
  {
    "service": "amocrm",
    "method": "get contacts"
  },
  {
    "service": "stripe", 
    "method": "create payment"
  }
]
```

2. Запустите программу:
```bash
python api_doc_finder.py
```

3. Результаты будут сохранены в `results.json`

## Конфигурация

В коде укажите ваш API ключ SerpAPI:
```python
api_key = "ваш_ключ_serpapi"
```

## Алгоритм работы

1. **Поиск OpenAPI спецификации**: 
   - Пробует стандартные URL для API документации
   - Ищет файлы openapi.json, swagger.json на различных путях
   
2. **Анализ спецификации**:
   - Парсит найденную спецификацию
   - Ищет методы по summary, description, operationId
   
3. **Fallback через SerpAPI**:
   - Если прямой поиск не дал результатов
   - Использует Google AI Mode для поиска документации

## Пример результата

```json
[
  {
    "service": "amocrm",
    "method": "get contacts", 
    "documentation_url": "https://developers.amocrm.ru/rest_api/contacts_list.php",
    "found": true
  }
]
```