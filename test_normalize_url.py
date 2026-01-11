from enhanced_api_doc_finder import EnhancedAPIDocFinder

def test_normalize_url():
    """Тестируем функцию нормализации URL"""
    finder = EnhancedAPIDocFinder()
    
    test_cases = [
        # (input, expected_output, description)
        ("api.example.com", "https://api.example.com", "Добавление https к домену"),
        ("https://api.example.com", "https://api.example.com", "URL уже с https"),
        ("http://api.example.com", "http://api.example.com", "URL уже с http"),
        ("No", "No", "Ответ 'No' не должен изменяться"),
        ("No.", "No.", "Ответ 'No.' не должен изменяться"),
        ("NO", "NO", "Ответ 'NO' не должен изменяться"),
        ("no.", "no.", "Ответ 'no.' не должен изменяться"),
        ("", "", "Пустая строка"),
        ("/api/method", "/api/method", "Относительный путь"),
        ("dev.bitly.com", "https://dev.bitly.com", "Домен без протокола"),
        ("api.slack.com", "https://api.slack.com", "Другой домен без протокола")
    ]
    
    print("🧪 Тестирование функции normalize_url:")
    print("=" * 60)
    
    all_passed = True
    
    for input_url, expected, description in test_cases:
        result = finder.normalize_url(input_url)
        status = "✅" if result == expected else "❌"
        
        if result != expected:
            all_passed = False
        
        print(f"{status} {description}")
        print(f"   Вход: '{input_url}' → Результат: '{result}' (ожидалось: '{expected}')")
        
        if result != expected:
            print(f"   ⚠️  ОШИБКА: Ожидался '{expected}', получен '{result}'")
        print()
    
    if all_passed:
        print("🎉 Все тесты прошли успешно!")
    else:
        print("❌ Некоторые тесты не прошли")
    
    return all_passed

if __name__ == "__main__":
    test_normalize_url()