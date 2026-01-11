from api_doc_finder import APIDocFinder

def test_single_method():
    finder = APIDocFinder()
    
    # Тестируем один метод
    service_name = "U-ON"
    method_name = "New lead"
    method_link = "https://api.u-on.ru/lead/create.json"
    
    print(f"Тестируем поиск документации для: {service_name} - {method_name}")
    print(f"Эндпоинт: {method_link}")
    
    result = finder.find_documentation(service_name, method_name, method_link)
    
    print(f"Результат: {result}")

if __name__ == "__main__":
    test_single_method()