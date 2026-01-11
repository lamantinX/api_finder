from api_doc_finder import APIDocFinder
import json

def test_limited_methods():
    finder = APIDocFinder()
    
    # Тестируем только первые 3 метода
    methods = [
        {"name": "U-ON", "method": "New lead", "method_link": "https://api.u-on.ru/lead/create.json"},
        {"name": "HubSpot", "method": "Create new contact", "method_link": "https://api.hubapi.com/crm/v3/objects/contacts"},
        {"name": "Slack", "method": "Send a message to a public channel", "method_link": "https://slack.com/api/chat.postMessage"}
    ]
    
    results = []
    
    for method_info in methods:
        service = method_info.get('name', '')
        method = method_info.get('method', '')
        method_link = method_info.get('method_link', '')
        
        print(f"\nТестируем: {service} - {method}")
        doc_url = finder.find_documentation(service, method, method_link)
        
        result = {
            'service': service,
            'method': method,
            'method_link': method_link,
            'documentation_url': doc_url,
            'found': doc_url is not None
        }
        results.append(result)
        print(f"Результат: {result}")
        print("-" * 50)
    
    # Сохраняем результаты
    with open("test_results.json", 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    
    print(f"\nРезультаты сохранены в test_results.json")
    return results

if __name__ == "__main__":
    test_limited_methods()