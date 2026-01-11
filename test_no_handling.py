import asyncio
from enhanced_api_doc_finder import EnhancedAPIDocFinder
import json

async def test_no_handling():
    """Тестируем обработку различных вариантов ответа 'No'"""
    finder = EnhancedAPIDocFinder(max_concurrent=1)
    
    # Тестируем методы, которые могут вернуть "No" или "No."
    methods = [
        {"name": "NonExistentService", "method": "Fake Method", "method_link": "https://fake.api.com/method"},
        {"name": "TestService", "method": "Invalid Method", "method_link": "https://test.invalid/api"}
    ]
    
    # Создаем временный файл для теста
    with open("test_no_methods.json", 'w', encoding='utf-8') as f:
        json.dump(methods, f, ensure_ascii=False, indent=2)
    
    print("🧪 Тестируем обработку ответов 'No' и 'No.'...")
    print("Ожидаем, что SerpAPI вернет 'No' или 'No.' для несуществующих сервисов")
    
    # Обрабатываем методы асинхронно
    results = await finder.process_methods_file("test_no_methods.json", "no_test_results.json")
    
    print(f"\n📋 РЕЗУЛЬТАТЫ ТЕСТА:")
    print(f"Найдено: {len(results)} из {len(methods)} результатов")
    
    if len(results) == 0:
        print("✅ Обработка 'No' и 'No.' работает корректно - несуществующие сервисы не найдены")
    else:
        print("⚠️  Неожиданно найдены результаты для несуществующих сервисов")
        for result in results:
            print(f"- {result['name']}: {result['url']}")

if __name__ == "__main__":
    asyncio.run(test_no_handling())