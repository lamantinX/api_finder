"""
Gemini Doc Root Finder
Упрощенный скрипт для поиска корня документации API через Google Gemini Grounding Search

Особенности:
- Использует Google Gemini с Grounding Search
- Фокус на поиске корня документации, а не конкретных методов
- Один запрос на сервис
- Синхронная обработка для простоты
- Кэширование доменов
"""

import os
import json
import re
from urllib.parse import urlparse
from dotenv import load_dotenv
from google import genai
from google.genai import types
import logging

# Загружаем переменные окружения
load_dotenv()

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('gemini_doc_root_finder.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)


class GeminiDocRootFinder:
    def __init__(self, api_key: str = None, model: str = 'gemini-2.5-flash'):
        # Если ключ не передан, берем из переменной окружения
        if api_key is None:
            api_key = os.getenv('GEMINI_API_KEY')
        
        if not api_key:
            raise ValueError("GEMINI_API_KEY не найден. Укажите ключ в .env файле или передайте в конструктор")
        
        self.api_key = api_key
        self.model = model
        self.client = genai.Client(api_key=api_key)
        
        # Настраиваем Google Search Grounding
        self.grounding_tool = types.Tool(google_search=types.GoogleSearch())
        self.config = types.GenerateContentConfig(tools=[self.grounding_tool])
        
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
        Найди официальный сайт документации API для {service_name}.
        
        Мне нужен КОРЕНЬ документации API - главная страница для разработчиков.
        
        Примеры того, что я ищу:
        - https://developers.hubspot.com (для HubSpot)
        - https://api.slack.com (для Slack)
        - https://docs.stripe.com/api (для Stripe)
        - https://core.telegram.org/bots/api (для Telegram Bot API)
        - https://developer.todoist.com (для Todoist)
        
        НЕ возвращай:
        - Общий сайт компании (например, просто hubspot.com)
        - GitHub репозитории (кроме официальных)
        - Страницы конкретных методов
        - Неофициальные сайты
        
        Верни ТОЛЬКО URL корня документации API для {service_name}.
        Если не можешь найти официальную документацию API, ответь "No".
        """
    
    def extract_urls_from_response(self, response) -> list:
        """Извлекает все URL из ответа модели"""
        all_urls = []
        
        # Извлекаем URL из grounding metadata
        if hasattr(response, 'candidates') and response.candidates:
            candidate = response.candidates[0]
            if hasattr(candidate, 'grounding_metadata'):
                grounding_metadata = candidate.grounding_metadata
                if hasattr(grounding_metadata, 'grounding_chunks') and grounding_metadata.grounding_chunks:
                    for chunk in grounding_metadata.grounding_chunks:
                        if hasattr(chunk, 'web') and chunk.web:
                            if hasattr(chunk.web, 'uri'):
                                all_urls.append(chunk.web.uri)
        
        # Извлекаем URL из текста ответа
        if hasattr(response, 'text') and response.text:
            url_pattern = r'https?://[^\s<>"{}|\\^`\[\]()]+'
            text_urls = re.findall(url_pattern, response.text)
            for url in text_urls:
                # Очищаем URL от лишних символов в конце
                url = url.rstrip('.,;:!?)\'"`*').rstrip('*')
                if url:
                    all_urls.append(url)
        
        # Убираем дубликаты, сохраняя порядок
        seen = set()
        unique_urls = []
        for url in all_urls:
            if url not in seen:
                seen.add(url)
                unique_urls.append(url)
        
        return unique_urls
    
    def score_doc_root_url(self, url: str, service_name: str) -> int:
        """Оценивает релевантность URL как корня документации"""
        url_lower = url.lower()
        service_lower = service_name.lower().replace(' ', '').replace('-', '')
        score = 0
        
        # Проверяем, что это не Google или другие нерелевантные домены
        if any(domain in url_lower for domain in ['google.com', 'vertexaisearch.cloud.google.com']):
            return -100
        
        # Бонусы за правильные паттерны доменов
        if any(pattern in url_lower for pattern in ['developers.', 'developer.', 'dev.', 'docs.', 'api.']):
            score += 20
        
        # Бонус за наличие названия сервиса в домене
        if service_lower in url_lower:
            score += 15
        
        # Бонусы за API-специфичные пути
        if any(path in url_lower for path in ['/api', '/docs', '/documentation', '/reference']):
            score += 10
        
        # Штраф за слишком глубокие пути (не корень)
        path_depth = url.count('/') - 2  # Убираем https://
        if path_depth > 2:
            score -= 5
        
        # Штраф за GitHub (кроме официальных случаев)
        if 'github.com' in url_lower and 'github.io' not in url_lower:
            score -= 10
        
        # Бонус за HTTPS
        if url.startswith('https://'):
            score += 5
        
        return score
    
    def find_best_doc_root_url(self, urls: list, service_name: str) -> str:
        """Находит наиболее релевантную ссылку на корень документации"""
        if not urls:
            return None
        
        # Фильтруем и оцениваем URL
        scored_urls = []
        for url in urls:
            score = self.score_doc_root_url(url, service_name)
            if score > -50:  # Исключаем явно нерелевантные
                scored_urls.append((score, url))
        
        if not scored_urls:
            return None
        
        # Сортируем по убыванию оценки
        scored_urls.sort(reverse=True, key=lambda x: x[0])
        
        # Возвращаем лучший URL
        return scored_urls[0][1]
    
    def search_doc_root_with_gemini(self, service_name: str) -> str:
        """Ищет корень документации через Gemini Grounding Search"""
        # Проверяем кэш
        cache_key = service_name.lower().strip()
        if cache_key in self.domain_cache:
            logging.info(f"🔍 [{service_name}] Найдено в кэше: {self.domain_cache[cache_key]}")
            return self.domain_cache[cache_key]
        
        query = self.generate_doc_root_query(service_name)
        
        try:
            logging.info(f"🔍 [{service_name}] Поиск корня документации через Gemini Grounding...")
            logging.debug(f"🔍 [{service_name}] Запрос: {query}")
            
            response = self.client.models.generate_content(
                model=self.model,
                contents=query,
                config=self.config,
            )
            
            # Извлекаем URL из ответа
            all_urls = self.extract_urls_from_response(response)
            
            # Проверяем текстовый ответ на "No"
            if hasattr(response, 'text') and response.text:
                text_response = response.text.strip().lower()
                if text_response in ['no', 'no.', 'нет']:
                    logging.warning(f"❌ [{service_name}] Gemini вернул '{response.text}' - документация не найдена")
                    return None
            
            if all_urls:
                # Находим лучший URL
                best_url = self.find_best_doc_root_url(all_urls, service_name)
                
                if best_url:
                    logging.info(f"✅ [{service_name}] Найден корень документации: {best_url}")
                    logging.debug(f"🔍 [{service_name}] Все найденные URL: {all_urls}")
                    
                    # Сохраняем в кэш
                    self.domain_cache[cache_key] = best_url
                    return best_url
                else:
                    logging.warning(f"❌ [{service_name}] Не удалось выбрать релевантный URL из найденных")
                    logging.debug(f"🔍 [{service_name}] Найденные URL: {all_urls}")
            else:
                logging.warning(f"❌ [{service_name}] Gemini не вернул URL в ответе")
            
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
                "source": "gemini_grounding",
                "description": f"Корень документации для {service_name} API"
            }
            logging.info(f"✅ [{service_name}] УСПЕХ: {result}")
            return result
        else:
            logging.error(f"❌ [{service_name}] НЕУДАЧА: Корень документации не найден")
            return None
    
    def process_services_list(self, services: list, output_file: str = "gemini_doc_roots.json"):
        """Обрабатывает список сервисов и сохраняет результаты"""
        results = []
        failed_services = []
        
        logging.info(f"🚀 Начинаем поиск корней документации для {len(services)} сервисов через Gemini")
        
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
        logging.info(f"📊 ИТОГОВЫЙ ОТЧЕТ (GEMINI GROUNDING)")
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
    
    def process_methods_file(self, file_path: str, output_file: str = "gemini_doc_roots_from_methods.json"):
        """Обрабатывает файл с методами и извлекает уникальные сервисы"""
        methods = self.load_methods_from_file(file_path)
        
        # Извлекаем уникальные названия сервисов
        services = list(set([method.get('name', '') for method in methods if method.get('name')]))
        services.sort()
        
        logging.info(f"📋 Извлечено {len(services)} уникальных сервисов из файла {file_path}")
        
        return self.process_services_list(services, output_file)


def main():
    # Инициализация
    finder = GeminiDocRootFinder()
    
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
        "Twilio",
        "Todoist"
    ]
    
    finder.process_services_list(test_services, "test_gemini_doc_roots.json")


if __name__ == "__main__":
    main()