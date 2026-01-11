import asyncio
from final_api_doc_finder import FinalAPIDocFinder
import json

async def test_with_detailed_logs():
    finder = FinalAPIDocFinder(max_concurrent=2)  # Ограничиваем для детального анализа
    
    # Тестируем только несколько методов для детального анализа
    methods = [
        {"name": "U-ON", "method": "New lead", "method_link": "https://api.u-on.ru/lead/create.json"},
        {"name": "HubSpot", "method": "Create new contact", "method_link": "https://api.hubapi.com/crm/v3/objects/contacts"},
        {"name": "Bitly", "method": "Shorten a Link", "method_link": "https://api-ssl.bitly.com/v4/shorten"}
    ]
    
    # Создаем временный файл для теста
    with open("test_detailed_methods.json", 'w', encoding='utf-8') as f:
        json.dump(methods, f, ensure_ascii=False, indent=2)
    
    # Обрабатываем методы асинхронно
    results = await finder.process_methods_file("test_detailed_methods.json", "detailed_test_results.json")
    
    print(f"\n📋 КРАТКИЙ ОТЧЕТ:")
    print(f"Всего найдено: {len(results)} результатов")
    for result in results:
        print(f"✅ {result['name']}: {result['url']}")

if __name__ == "__main__":
    asyncio.run(test_with_detailed_logs())