def normalize_url_fixed(url: str) -> str:
    """Исправленная версия нормализации URL"""
    if not url:
        return url
    
    # Не обрабатываем отрицательные ответы (проверяем в начале)
    url_lower = url.lower()
    if url_lower in ['no', 'no.', 'yes', 'yes.']:
        print(f"DEBUG: '{url}' найден в списке исключений")
        return url
    
    print(f"DEBUG: '{url}' НЕ найден в списке исключений, url_lower='{url_lower}'")
    
    # Если это просто домен без протокола
    if not url.startswith(('http://', 'https://')):
        parts = url.split('.')
        print(f"DEBUG: parts = {parts}")
        
        # Проверяем условия для домена
        condition1 = len(parts) >= 2
        condition2 = not url.startswith('/')
        condition3 = len(parts) > 0 and len(parts[-1]) >= 2
        condition4 = len(parts) > 0 and parts[-1].isalpha()
        condition5 = not url.endswith('.')
        
        print(f"DEBUG: conditions = {condition1}, {condition2}, {condition3}, {condition4}, {condition5}")
        
        if condition1 and condition2 and condition3 and condition4 and condition5:
            return f"https://{url}"
    
    return url

# Тестируем
test_cases = ["No.", "no.", "NO.", "api.example.com", "dev.bitly.com"]

for test_url in test_cases:
    print(f"\nТестируем: '{test_url}'")
    result = normalize_url_fixed(test_url)
    print(f"Результат: '{result}'")
    print("-" * 40)