# Grounding API Doc Finder

Скрипты для поиска документации API с использованием Google Search Grounding и отслеживанием прогресса.

## Файлы

- `grounding_api_doc_finder.py` - Синхронная версия (медленнее, но стабильнее)
- `async_grounding_api_doc_finder.py` - **Асинхронная версия (рекомендуется, в 5-10 раз быстрее)**

## Формат входного JSON

```json
[
  {
    "name": "Todoist",
    "method": "Reopen a task",
    "method_link": "https://api.todoist.com/rest/v2/tasks/{{data.id}}/reopen"
  },
  {
    "name": "Todoist",
    "method": "Create a new comment to task",
    "method_link": "https://api.todoist.com/rest/v2/comments"
  }
]
```

## Формат выходного JSON (прогресс)

```json
[
  {
    "name": "Todoist",
    "method": "Reopen a task",
    "method_link": "https://api.todoist.com/rest/v2/tasks/{{data.id}}/reopen",
    "found_url": "https://developer.todoist.com/rest/v2/#reopen-task",
    "all_urls": ["https://developer.todoist.com/rest/v2/#reopen-task", "..."],
    "domain": "developer.todoist.com",
    "url_valid": true,
    "error": null
  }
]
```

## Быстрый старт (Асинхронная версия - РЕКОМЕНДУЕТСЯ)

### 1. Базовый запуск

```bash
python async_grounding_api_doc_finder.py -i api_methods.json -o api_methods_progress.json
```

### 2. Быстрый режим (10 параллельных запросов)

```bash
python async_grounding_api_doc_finder.py -i api_methods.json -o api_methods_progress.json --max-concurrent 10
```

### 3. С валидацией URL

```bash
python async_grounding_api_doc_finder.py -i api_methods.json -o api_methods_progress.json --validate
```

### 4. Максимальная скорость (для 5000+ записей)

```bash
python async_grounding_api_doc_finder.py -i api_methods.json -o api_methods_progress.json --max-concurrent 10 --batch-size 20
```

## Параметры асинхронной версии

| Параметр | Описание | По умолчанию |
|----------|----------|--------------|
| `-i, --input` | Входной JSON файл | Обязательный |
| `-o, --output` | Файл прогресса (результаты) | Обязательный |
| `-m, --model` | Модель Gemini | gemini-2.0-flash-exp |
| `--validate` | Валидировать URL через HTTP | false |
| `--max-concurrent` | Параллельных запросов | 5 |
| `--batch-size` | Размер батча для сохранения | 10 |

## Синхронная версия (если нужна стабильность)

```bash
python grounding_api_doc_finder.py -i api_methods.json -o api_methods_progress.json
```

Параметры:
- `-i, --input` - Входной JSON файл
- `-o, --output` - Файл прогресса
- `-m, --model` - Модель Gemini (по умолчанию: gemini-2.0-flash-exp)
- `--validate` - Валидировать URL
- `-d, --delay` - Задержка между запросами в секундах (по умолчанию: 0.5)

## Ключевые особенности

### ✅ Отслеживание прогресса
- Создает второй JSON файл с результатами
- Сохраняет прогресс после каждого батча (async) или записи (sync)
- При перезапуске автоматически пропускает обработанные записи

### ✅ Безопасный перезапуск
- Можно прерывать в любой момент (Ctrl+C)
- При повторном запуске продолжит с места остановки
- Не теряет уже обработанные данные

### ✅ Асинхронная обработка (async версия)
- Обрабатывает несколько записей параллельно
- В 5-10 раз быстрее синхронной версии
- Контроль нагрузки через `--max-concurrent`

### ✅ Двухэтапный поиск
1. Находит домен документации API (кэшируется)
2. Ищет конкретный метод на этом домене

### ✅ Множественные запросы
- Использует разные формулировки запроса
- Ищет синонимы методов (create → add, new, post)
- Повышает точность поиска

### ✅ Валидация URL (опционально)
- Проверяет доступность найденных ссылок
- Следует редиректам
- Сохраняет финальный URL

## Примеры использования

### Обработка 5000 записей

```bash
# Быстрый режим (займет ~15-20 минут)
python async_grounding_api_doc_finder.py \
  -i api_methods.json \
  -o api_methods_progress.json \
  --max-concurrent 10 \
  --batch-size 20
```

### Продолжение после прерывания

```bash
# Просто запустите ту же команду снова
python async_grounding_api_doc_finder.py -i api_methods.json -o api_methods_progress.json

# Скрипт автоматически:
# 1. Загрузит api_methods_progress.json
# 2. Определит что уже обработано
# 3. Продолжит с необработанных записей
```

### Проверка прогресса

```bash
# Посмотреть сколько записей обработано
python -c "import json; data=json.load(open('api_methods_progress.json')); print(f'Обработано: {len(data)}')"

# Посмотреть сколько успешных
python -c "import json; data=json.load(open('api_methods_progress.json')); success=[x for x in data if x.get('found_url')]; print(f'Найдено: {len(success)}/{len(data)} ({len(success)/len(data)*100:.1f}%)')"
```

## Производительность

### Асинхронная версия (рекомендуется)
- **5 параллельных запросов**: ~1000 записей за 30-40 минут
- **10 параллельных запросов**: ~1000 записей за 15-20 минут
- **5000 записей**: ~1.5-2 часа (max-concurrent=10)

### Синхронная версия
- **1000 записей**: ~2-3 часа
- **5000 записей**: ~10-15 часов

## Устранение проблем

### Ошибка "GEMINI_API_KEY не найден"
Создайте файл `.env` с вашим API ключом:
```
GEMINI_API_KEY=your_api_key_here
```

### Слишком много ошибок API
Уменьшите `--max-concurrent`:
```bash
python async_grounding_api_doc_finder.py -i input.json -o output.json --max-concurrent 3
```

### Файл прогресса поврежден
Переименуйте старый файл и начните заново:
```bash
mv api_methods_progress.json api_methods_progress_backup.json
python async_grounding_api_doc_finder.py -i api_methods.json -o api_methods_progress.json
```

### Нужно начать с нуля
Просто удалите файл прогресса:
```bash
del api_methods_progress.json  # Windows
rm api_methods_progress.json   # Linux/Mac
```

## Рекомендации

1. **Для больших файлов (1000+ записей)** - используйте асинхронную версию
2. **Начните с малого** - протестируйте на 10-20 записях
3. **Используйте валидацию** только если нужна, она замедляет процесс
4. **Сохраняйте резервные копии** файла прогресса периодически
5. **Мониторьте прогресс** - скрипт выводит статистику в реальном времени

## Зависимости

```bash
pip install google-genai httpx python-dotenv
```

Или используйте существующий `requirements.txt` из проекта.
