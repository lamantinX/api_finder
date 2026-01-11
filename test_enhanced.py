import asyncio
from enhanced_api_doc_finder import EnhancedAPIDocFinder
import json

async def test_enhanced_version():
    finder = EnhancedAPIDocFinder(max_concurrent=2)  # Ограничиваем для детального анализа
    
    # Тестируем методы, которые ранее не находились
    methods = [
        {"name": "U-ON", "method": "New lead", "method_link": "https://api.u-on.ru/lead/create.json"},
        {"name": "Bitly", "method": "Shorten a Link", "method_link": "https://api-ssl.bitly.com/v4/shorten"},
        {"name": "HubSpot", "method": "Create new contact", "method_link": "https://api.hubapi.com/crm/v3/objects/contacts"},
        {"name": "Slack", "method": "Send a message to a public channel", "method_link": "https://slack.com/api/chat.postMessage"},
        {"name": "Twilio", "method": "Send SMS", "method_link": "https://api.twilio.com/2010-04-01/Accounts/Messages.json"}
    ]
    
    # Создаем временный файл для теста
    with open("test_enhanced_methods.json", 'w', encoding='utf-8') as f:
        json.dump(methods, f, ensure_ascii=False, indent=2)
    
    # Обрабатываем методы асинхронно
    results = await finder.process_methods_file("test_enhanced_methods.json", "enhanced_test_results.json")
    
    print(f"\n📋 СРАВНЕНИЕ С БАЗОВОЙ ВЕРСИЕЙ:")
    print(f"Всего найдено: {len(results)} из {len(methods)} результатов")
    
    print(f"\n✅ НАЙДЕННЫЕ РЕЗУЛЬТАТЫ:")
    for result in results:
        print(f"- {result['name']}: {result['url']}")
    
    print(f"\n🔧 УЛУЧШЕНИЯ В ДЕЙСТВИИ:")
    print(f"- Специфичные пути для известных сервисов")
    print(f"- Нормализация URL (добавление https://)")
    print(f"- Множественные поисковые запросы")
    print(f"- Fallback стратегии поиска")

if __name__ == "__main__":
    asyncio.run(test_enhanced_version())