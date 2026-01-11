import asyncio
from async_api_doc_finder import AsyncAPIDocFinder
import json

async def test_async_methods():
    finder = AsyncAPIDocFinder(max_concurrent=3)  # Ограничиваем для теста
    
    # Тестируем несколько методов
    methods = [
        {"name": "HubSpot", "method": "Create new contact", "method_link": "https://api.hubapi.com/crm/v3/objects/contacts"},
        {"name": "Slack", "method": "Send a message to a public channel", "method_link": "https://slack.com/api/chat.postMessage"},
        {"name": "Bitly", "method": "Shorten a Link", "method_link": "https://api-ssl.bitly.com/v4/shorten"}
    ]
    
    # Создаем временный файл для теста
    with open("test_methods.json", 'w', encoding='utf-8') as f:
        json.dump(methods, f, ensure_ascii=False, indent=2)
    
    # Обрабатываем методы асинхронно
    results = await finder.process_methods_file("test_methods.json", "async_test_results.json")
    
    print(f"\nВсего найдено: {len(results)} результатов")
    for result in results:
        print(f"- {result['name']}: {result['url']}")

if __name__ == "__main__":
    asyncio.run(test_async_methods())