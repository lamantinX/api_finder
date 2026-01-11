def normalize_url_debug(url: str) -> str:
    """Отладочная версия функции нормализации URL"""
    print(f"Отладка для '{url}':")
    
    if not url:
        print("  - Пустая строка, возвращаем как есть")
        return url
    
    # Не обрабатываем отрицательные ответы (проверяем в начале)
    if url.lower() in ['no', 'no.', 'yes', 'yes.']:
        print(f"  - Найден в списке отрицательных ответов: {url.lower()}")
        return url
    
    print(f"  - Не найден в списке отрицательных ответов")
    
    # Если это просто домен без протокола
    if not url.startswith(('http://', 'https://')):
        print(f"  - Не начинается с http/https")
        
        parts = url.split('.')
        print(f"  - Части после split('.'): {parts}")
        print(f"  - Количество частей: {len(parts)}")
        print(f"  - Последняя часть: '{parts[-1]}'")
        print(f"  - Длина последней части: {len(parts[-1])}")
        print(f"  - Последняя часть isalpha(): {parts[-1].isalpha()}")
        print(f"  - URL заканчивается точкой: {url.endswith('.')}")
        
        # Проверяем, что это похоже на домен:
        condition1 = len(parts) >= 2
        condition2 = not url.startswith('/')
        condition3 = len(parts[-1]) >= 2
        condition4 = parts[-1].isalpha()
        condition5 = not url.endswith('.')
        
        print(f"  - len(parts) >= 2: {condition1}")
        print(f"  - not url.startswith('/'): {condition2}")
        print(f"  - len(parts[-1]) >= 2: {condition3}")
        print(f"  - parts[-1].isalpha(): {condition4}")
        print(f"  - not url.endswith('.'): {condition5}")
        
        if (condition1 and condition2 and condition3 and condition4 and condition5):
            print(f"  - Все условия выполнены, добавляем https://")
            return f"https://{url}"
        else:
            print(f"  - Условия не выполнены, возвращаем как есть")
    else:
        print(f"  - Уже начинается с http/https")
    
    return url

# Тестируем
test_cases = ["No.", "no.", "api.example.com", "dev.bitly.com"]

for test_url in test_cases:
    result = normalize_url_debug(test_url)
    print(f"Результат для '{test_url}': '{result}'")
    print("-" * 50)