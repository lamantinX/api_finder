"""
Gemini Simple Doc Root Finder
Упрощенная версия без Grounding Search для демонстрации работы с Gemini API

Особенности:
- Использует обычный Gemini без Grounding Search
- Полагается на знания модели для поиска документации
- Простая реализация для тестирования
"""

import os
import json
import re
from dotenv import load_dotenv
from google import genai
import logging

# Загружаем переменные окружения
load_dotenv()

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('gemini_simple_doc_root_finder.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)


class GeminiSimpleDocRootFinder:
    def __init__(self, api_key: str = None, model: str = 'gemini-3-flash-preview'):
        # Если ключ не передан, берем из переменной окружения
        if api_key is None:
            api_key = os.getenv('GEMINI_API_KEY')
        
        if not api_key:
            raise ValueError("GEMINI_API_KEY не найден. Укажите ключ в .env файле или передайте в конструктор")
        
        self.api_key = api_key
        self.model = model
        self.client = genai.Client(api_key=api_key)
        
        # Кэш доменов для избежания повторных запросов
        self.domain_cache = {}
    
    def load_methods_from_file(self, file_path: str) -> list:
        """Загружает методы из файла"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logging.error(f"Ошибка загрузки файла {file_path}: {e}")
            return []
    
    def generate_doc_root_query(self, service_name: str) -> str:
        """Генерирует поисковый запрос для поиска корня документации API"""
        return f"""
        Какой официальный URL корня документации API для {service_name}?
        
        Мне нужен КОРЕНЬ документации API - главная страница для разработчиков.
        
        Примеры правильных ответов:
        - HubSpot: https://developers.hubspot.com
        - Slack: https://api.slack.com
        - Stripe: https://docs.stripe.com/api
        - GitHub: https://docs.github.com/en/rest
        - Todoist: https://developer.todoist.com
        - Telegram Bot: https://core.telegram.org/bots/api
        
        НЕ возвращай:
        - Общий сайт компании (например, просто hubspot.com)
        - GitHub репозитории (кроме официальных docs)
        - Страницы конкретных методов
        
        Ответь ТОЛЬКО URL корня документации API для {service_name}.
        Если не знаешь точно, ответь "Unknown".
        """
    
    def extract_url_from_response(self, response_text: str) -> str:
        """Извлекает URL из текста ответа"""
        if not response_text:
            return None
        
        # Проверяем на отрицательные ответы
        text_lower = response_text.lower().strip()
        if text_lower in ['unknown', 'не знаю', 'нет', 'no']:
            return None
        
        # Ищем URL в тексте
        url_pattern = r'https?://[^\s<>"{}|\\^`\[\]()]+'
        urls = re.findall(url_pattern, response_text)
        
        if urls:
            # Берем первый найденный URL и очищаем его
            url = urls[0].rstrip('.,;:!?)\'"`*').rstrip('*')
            return url
        
        return None
    
    def search_doc_root_with_gemini(self, service_name: str) -> str:
        """Ищет корень документации через обычный Gemini API"""
        # Проверяем кэш
        cache_key = service_name.lower().strip()
        if cache_key in self.domain_cache:
            logging.info(f"🔍 [{service_name}] Найдено в кэше: {self.domain_cache[cache_key]}")
            return self.domain_cache[cache_key]
        
        query = self.generate_doc_root_query(service_name)
        
        try:
            logging.info(f"🔍 [{service_name}] Поиск корня документации через Gemini...")
            logging.debug(f"🔍 [{service_name}] Запрос: {query}")
            
            response = self.client.models.generate_content(
                model=self.model,
                contents=query
            )
            
            if hasattr(response, 'text') and response.text:
                response_text = response.text.strip()
                logging.debug(f"🔍 [{service_name}] Ответ Gemini: {response_text}")
                
                # Извлекаем URL из ответа
                doc_url = self.extract_url_from_response(response_text)
                
                if doc_url:
                    logging.info(f"✅ [{service_name}] Найден корень документации: {doc_url}")
                    
                    # Сохраняем в кэш
                    self.domain_cache[cache_key] = doc_url
                    return doc_url
                else:
                    logging.warning(f"❌ [{service_name}] Не удалось извлечь URL из ответа: {response_text}")
            else:
                logging.warning(f"❌ [{service_name}] Gemini не вернул текстовый ответ")
            
            return None
                
        except Exception as e:
            logging.error(f"❌ [{service_name}] Ошибка при поиске через Gemini: {e}")
            return None
    
    def find_doc_root(self, service_name: str) -> dict:
        """Основной метод поиска корня документации"""
        logging.info(f"🚀 [{service_name}] Начинаем поиск корня документации")
        
        doc_root_url = self.search_doc_root_with_gemini(service_name)
        
        if doc_root_url:
            result = {
                "service": service_name,
                "doc_root_url": doc_root_url,
                "type": "documentation_root",
                "source": "gemini_simple",
                "description": f"Корень документации для {service_name} API"
            }
            logging.info(f"✅ [{service_name}] УСПЕХ: {result}")
            return result
        else:
            logging.error(f"❌ [{service_name}] НЕУДАЧА: Корень документации не найден")
            return None
    
    def process_services_list(self, services: list, output_file: str = "gemini_simple_doc_roots.json"):
        """Обрабатывает список сервисов и сохраняет результаты"""
        results = []
        failed_services = []
        
        logging.info(f"🚀 Начинаем поиск корней документации для {len(services)} сервисов через Gemini Simple")
        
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
        logging.info(f"📊 ИТОГОВЫЙ ОТЧЕТ (GEMINI SIMPLE)")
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
    
    def process_methods_file(self, file_path: str, output_file: str = "gemini_simple_doc_roots_from_methods.json"):
        """Обрабатывает файл с методами и извлекает уникальные сервисы"""
        methods = self.load_methods_from_file(file_path)
        
        # Извлекаем уникальные названия сервисов
        services = list(set([method.get('name', '') for method in methods if method.get('name')]))
        services.sort()
        
        logging.info(f"📋 Извлечено {len(services)} уникальных сервисов из файла {file_path}")
        
        return self.process_services_list(services, output_file)


def main():
    # Инициализация
    finder = GeminiSimpleDocRootFinder()
    
    # Тестовые сервисы
    test_services = [
        "HubSpot",
        "Slack", 
        "Stripe",
        "GitHub",
        "Todoist"
    ]
    
    finder.process_services_list(test_services, "test_gemini_simple_doc_roots.json")


if __name__ == "__main__":
    main()