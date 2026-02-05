import os
import json
import serpapi
from typing import List, Dict, Optional
import re
from dotenv import load_dotenv
import logging

# Загружаем переменные окружения из .env файла
load_dotenv()

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('simple_doc_root_finder.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)


class SimpleDocRootFinder:
    def __init__(self, serpapi_key: str = None):
        # Если ключ не передан, берем из переменной окружения
        if serpapi_key is None:
            serpapi_key = os.getenv('SERPAPI_KEY')
        
        if not serpapi_key:
            raise ValueError("SERPAPI_KEY не найден. Укажите ключ в .env файле или передайте в конструктор")
        
        self.serpapi_key = serpapi_key
    
    def load_methods_from_file(self, file_path: str) -> List[Dict[str, str]]:
        """Загружает методы из файла"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logging.error(f"Ошибка загрузки файла {file_path}: {e}")
            return []
    
    def normalize_url(self, url: str) -> str:
        """Нормализует URL, добавляя https:// если нужно"""
        if not url:
            return url
        
        # Не обрабатываем отрицательные ответы
        url_lower = url.lower()
        if url_lower in ['no', 'no.', 'yes', 'yes.']:
            return url
        
        # Если это просто домен без протокола
        if not url.startswith(('http://', 'https://')):
            parts = url.split('.')
            
            # Проверяем условия для домена
            condition1 = len(parts) >= 2
            condition2 = not url.startswith('/')
            condition3 = len(parts) > 0 and len(parts[-1]) >= 2
            condition4 = len(parts) > 0 and parts[-1].isalpha()
            condition5 = not url.endswith('.')
            
            if condition1 and condition2 and condition3 and condition4 and condition5:
                return f"https://{url}"
        
        return url
    
    def generate_doc_root_query(self, service_name: str) -> str:
        """Генерирует поисковый запрос для поиска корня документации API"""
        return f'''
        Your task is to find the Official Developer Documentation ROOT URL for the specified API service.

        Priority:
        1. Official developer documentation homepage (e.g., https://developers.hubspot.com, https://dev.bitly.com)
        2. Official API documentation root page (e.g., https://docs.stripe.com/api, https://api.slack.com/methods)
        3. Official Swagger UI / ReDoc pages hosting the complete API documentation

        Strict Negative Constraints:
        - NO github.com or gitlab.com links unless it is the verified official SDK source
        - NO generic company homepages (e.g., do not return just 'https://example.com' if there's a specific docs subdomain)
        - NO broken URLs like 'https://The' or 'https://No'
        - NO specific method pages - only ROOT documentation pages

        Service to find documentation root for: {service_name} API

        Here are EXAMPLES of how to perform the task. Study them carefully.

        ---
        ### 🛑 NEGATIVE EXAMPLES (DO NOT DO THIS)

        User Request: "Find documentation root for: CoMagic API"
        ❌ BAD RESPONSE: "https://The"
        (Reason: This is a hallucination/broken text, not a URL)

        User Request: "Find documentation root for: HubSpot API"
        ❌ BAD RESPONSE: "https://github.com/hubspot"
        (Reason: This is a code repository, not the official documentation root)

        User Request: "Find documentation root for: InSales API"
        ❌ BAD RESPONSE: "https://insales.ru"
        (Reason: This is the company homepage, not the API documentation root)

        User Request: "Find documentation root for: Stripe API"
        ❌ BAD RESPONSE: "https://docs.stripe.com/api/charges/create"
        (Reason: This is a specific method page, not the documentation root)

        ---
        ### ✅ POSITIVE EXAMPLES (FOLLOW THIS FORMAT)

        User Request: "Find documentation root for: HubSpot API"
        ✅ GOOD RESPONSE: "https://developers.hubspot.com"
        (Reason: Official developer documentation homepage)

        User Request: "Find documentation root for: Stripe API"
        ✅ GOOD RESPONSE: "https://docs.stripe.com/api"
        (Reason: Official API documentation root page)

        User Request: "Find documentation root for: Slack API"
        ✅ GOOD RESPONSE: "https://api.slack.com"
        (Reason: Official API documentation root)

        User Request: "Find documentation root for: Telegram Bot API"
        ✅ GOOD RESPONSE: "https://core.telegram.org/bots/api"
        (Reason: Official Bot API documentation root)

        ---
        Reminder:
        1. If the URL looks like "https://The" or "https://I", it is WRONG. Return "No".
        2. If you find a GitHub root ("github.com"), search again for the official "developers.*" or "docs.*" site.
        3. Return ONLY the ROOT documentation URL, not specific method pages.
        4. Return ONLY the URL.
        '''
    
    def search_doc_root_with_serpapi(self, service_name: str) -> Optional[str]:
        """Ищет корень документации через SerpAPI Google AI Mode"""
        query = self.generate_doc_root_query(service_name)
        
        try:
            logging.info(f"🔍 [{service_name}] Поиск корня документации через SerpAPI Google AI Mode...")
            logging.debug(f"🔍 [{service_name}] Запрос: {query}")
            
            client = serpapi.Client(api_key=self.serpapi_key)
            results = client.search({
                'engine': 'google_ai_mode',
                'q': query
            })
            
            logging.debug(f"🔍 [{service_name}] SerpAPI статус: {results.get('search_metadata', {}).get('status', 'Unknown')}")
            
            # Проверяем text_blocks для Google AI Mode
            text_blocks = results.get('text_blocks', [])
            if text_blocks:
                first_block = text_blocks[0]
                snippet = first_block.get('snippet', '').strip()
                
                logging.info(f"🔍 [{service_name}] Получен snippet: '{snippet}'")
                
                # Нормализуем URL
                normalized_snippet = self.normalize_url(snippet)
                
                # Проверяем, содержит ли snippet ссылку
                url_pattern = r'https?://[^\s<>"{}|\\^`\[\]]+'
                urls = re.findall(url_pattern, normalized_snippet)
                
                if urls:
                    logging.info(f"✅ [{service_name}] Найден корень документации: {urls[0]}")
                    return urls[0]
                elif snippet.lower() in ['no', 'no.']:
                    logging.warning(f"❌ [{service_name}] SerpAPI вернул '{snippet}' - документация не найдена")
                    return None
                elif snippet and '.' in snippet:
                    # Возможно это домен без протокола
                    normalized_url = self.normalize_url(snippet)
                    if normalized_url != snippet:
                        logging.info(f"✅ [{service_name}] Нормализован URL: {normalized_url}")
                        return normalized_url
            
            # Проверяем answer (на всякий случай)
            answer = results.get('answer', '').strip()
            if answer:
                logging.info(f"🔍 [{service_name}] Проверяем поле 'answer': '{answer}'")
                normalized_answer = self.normalize_url(answer)
                url_pattern = r'https?://[^\s<>"{}|\\^`\[\]]+'
                urls = re.findall(url_pattern, normalized_answer)
                if urls:
                    logging.info(f"✅ [{service_name}] Найдена ссылка в 'answer': {urls[0]}")
                    return urls[0]
                elif answer.lower() in ['no', 'no.']:
                    logging.warning(f"❌ [{service_name}] 'answer' содержит '{answer}' - документация не найдена")
                    return None
            
            logging.warning(f"❌ [{service_name}] Запрос не дал результатов")
            return None
                
        except Exception as e:
            logging.error(f"❌ [{service_name}] Ошибка при поиске через SerpAPI: {e}")
            return None
    
    def find_doc_root(self, service_name: str) -> Optional[Dict[str, str]]:
        """Основной метод поиска корня документации"""
        logging.info(f"🚀 [{service_name}] Начинаем поиск корня документации")
        
        doc_root_url = self.search_doc_root_with_serpapi(service_name)
        
        if doc_root_url:
            result = {
                "service": service_name,
                "doc_root_url": doc_root_url,
                "type": "documentation_root",
                "description": f"Корень документации для {service_name} API"
            }
            logging.info(f"✅ [{service_name}] УСПЕХ: {result}")
            return result
        else:
            logging.error(f"❌ [{service_name}] НЕУДАЧА: Корень документации не найден")
            return None
    
    def process_services_list(self, services: List[str], output_file: str = "doc_roots.json"):
        """Обрабатывает список сервисов и сохраняет результаты"""
        results = []
        failed_services = []
        
        logging.info(f"🚀 Начинаем поиск корней документации для {len(services)} сервисов")
        
        for i, service in enumerate(services, 1):
            print(f"[{i}/{len(services)}] Обрабатываем: {service}")
            
            result = self.find_doc_root(service)
            
            if result:
                results.append(result)
                logging.info(f"✅ [{service}] Корень документации найден")
                print(f"✅ {service}")
            else:
                failed_services.append(service)
                logging.error(f"❌ [{service}] Корень документации не найден")
                print(f"❌ {service}")
        
        # Итоговый отчет
        logging.info(f"\n{'='*60}")
        logging.info(f"📊 ИТОГОВЫЙ ОТЧЕТ")
        logging.info(f"{'='*60}")
        logging.info(f"✅ Найдено корней документации: {len(results)} из {len(services)}")
        logging.info(f"❌ Не найдено: {len(failed_services)} из {len(services)}")
        logging.info(f"📈 Процент успеха: {len(results)/len(services)*100:.1f}%")
        
        if failed_services:
            logging.info(f"\n❌ Сервисы без найденной документации:")
            for service in failed_services:
                logging.info(f"   - {service}")
        
        print(f"\n📊 Найдено: {len(results)} из {len(services)}")
        
        # Сохраняем результаты
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        
        logging.info(f"💾 Результаты сохранены в {output_file}")
        print(f"💾 Результаты сохранены в {output_file}")
        
        return results
    
    def process_methods_file(self, file_path: str, output_file: str = "doc_roots_from_methods.json"):
        """Обрабатывает файл с методами и извлекает уникальные сервисы"""
        methods = self.load_methods_from_file(file_path)
        
        # Извлекаем уникальные названия сервисов
        services = list(set([method.get('name', '') for method in methods if method.get('name')]))
        services.sort()
        
        logging.info(f"📋 Извлечено {len(services)} уникальных сервисов из файла {file_path}")
        
        return self.process_services_list(services, output_file)


def main():
    # Инициализация
    finder = SimpleDocRootFinder()
    
    # Можно обработать файл с методами
    # finder.process_methods_file("api_methods.json")
    
    # Или обработать список сервисов напрямую
    test_services = [
        "HubSpot",
        "Slack", 
        "Stripe",
        "Telegram Bot",
        "GitHub",
        "Bitly",
        "Zoom",
        "Twilio"
    ]
    
    finder.process_services_list(test_services, "test_doc_roots.json")


if __name__ == "__main__":
    main()