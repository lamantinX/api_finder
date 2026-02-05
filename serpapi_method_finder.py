"""
SerpAPI Method Finder
Скрипт для поиска конкретных API методов через SerpAPI с использованием оператора site:

Алгоритм:
1. Берет список методов из файла
2. Берет найденные root_url из gemini_doc_root_finder
3. Делает запросы в SerpAPI с оператором site: для поиска конкретных методов
4. Возвращает найденные ссылки на документацию методов

Пример запроса: site:developers.hubspot.com "Create Contact" endpoint
"""

import os
import json
import re
import time
import requests
from urllib.parse import urlparse, urljoin
from dotenv import load_dotenv
import logging

# Загружаем переменные окружения
load_dotenv()

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('serpapi_method_finder.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)


class SerpAPIMethodFinder:
    def __init__(self, serpapi_key: str = None):
        # Если ключ не передан, берем из переменной окружения
        if serpapi_key is None:
            serpapi_key = os.getenv('SERPAPI_KEY')
        
        if not serpapi_key:
            raise ValueError("SERPAPI_KEY не найден. Укажите ключ в .env файле или передайте в конструктор")
        
        self.serpapi_key = serpapi_key
        self.base_url = "https://serpapi.com/search"
        
        # Настройки для запросов
        self.request_delay = 1  # Задержка между запросами в секундах
        self.max_retries = 3
        
    def load_methods_from_file(self, file_path: str) -> list:
        """Загружает методы из файла"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logging.error(f"Ошибка загрузки файла {file_path}: {e}")
            return []
    
    def load_doc_roots_from_file(self, file_path: str) -> dict:
        """Загружает найденные корни документации из файла"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                doc_roots = json.load(f)
                # Преобразуем в словарь для быстрого поиска
                return {item['service']: item['doc_root_url'] for item in doc_roots}
        except Exception as e:
            logging.error(f"Ошибка загрузки файла {file_path}: {e}")
            return {}
    
    def extract_domain_from_url(self, url: str) -> str:
        """Извлекает домен из URL для использования в site: операторе"""
        try:
            parsed = urlparse(url)
            return parsed.netloc
        except Exception as e:
            logging.error(f"Ошибка извлечения домена из {url}: {e}")
            return None
    
    def generate_search_query(self, method_name: str, service_name: str, domain: str) -> str:
        """Генерирует поисковый запрос для SerpAPI"""
        # Очищаем название метода от лишних символов
        clean_method = re.sub(r'[^\w\s]', '', method_name).strip()
        
        # Создаем запрос с оператором site:
        query = f'site:{domain} "{clean_method}" endpoint'
        
        # Добавляем альтернативные варианты
        alternatives = [
            f'site:{domain} "{clean_method}" API',
            f'site:{domain} "{clean_method}" method',
            f'site:{domain} "{clean_method}" documentation'
        ]
        
        return query, alternatives
    
    def search_method_with_serpapi(self, method_name: str, service_name: str, domain: str) -> dict:
        """Ищет метод через SerpAPI"""
        query, alternatives = self.generate_search_query(method_name, service_name, domain)
        
        # Пробуем основной запрос
        result = self._make_serpapi_request(query, method_name, service_name)
        
        # Если не нашли, пробуем альтернативные запросы
        if not result or not result.get('links'):
            for alt_query in alternatives:
                logging.info(f"🔄 [{service_name}] Пробуем альтернативный запрос: {alt_query}")
                alt_result = self._make_serpapi_request(alt_query, method_name, service_name)
                if alt_result and alt_result.get('links'):
                    result = alt_result
                    break
        
        return result
    
    def _make_serpapi_request(self, query: str, method_name: str, service_name: str) -> dict:
        """Выполняет запрос к SerpAPI"""
        params = {
            'q': query,
            'api_key': self.serpapi_key,
            'engine': 'google',
            'num': 10,  # Количество результатов
            'hl': 'en',  # Язык
            'gl': 'us'   # Геолокация
        }
        
        for attempt in range(self.max_retries):
            try:
                logging.info(f"🔍 [{service_name}] Поиск '{method_name}' через SerpAPI: {query}")
                
                response = requests.get(self.base_url, params=params, timeout=30)
                response.raise_for_status()
                
                data = response.json()
                
                # Извлекаем органические результаты
                organic_results = data.get('organic_results', [])
                
                if organic_results:
                    links = []
                    for result in organic_results:
                        link_data = {
                            'title': result.get('title', ''),
                            'link': result.get('link', ''),
                            'snippet': result.get('snippet', ''),
                            'position': result.get('position', 0)
                        }
                        links.append(link_data)
                    
                    logging.info(f"✅ [{service_name}] Найдено {len(links)} результатов для '{method_name}'")
                    
                    return {
                        'service': service_name,
                        'method': method_name,
                        'query': query,
                        'links': links,
                        'total_results': len(links),
                        'source': 'serpapi'
                    }
                else:
                    logging.warning(f"❌ [{service_name}] Нет результатов для '{method_name}' с запросом: {query}")
                    return {
                        'service': service_name,
                        'method': method_name,
                        'query': query,
                        'links': [],
                        'total_results': 0,
                        'source': 'serpapi'
                    }
                
            except requests.exceptions.RequestException as e:
                logging.error(f"❌ [{service_name}] Ошибка запроса (попытка {attempt + 1}): {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(2 ** attempt)  # Экспоненциальная задержка
                else:
                    return None
            except Exception as e:
                logging.error(f"❌ [{service_name}] Неожиданная ошибка: {e}")
                return None
        
        return None
    
    def score_method_link(self, link_data: dict, method_name: str, service_name: str) -> int:
        """Оценивает релевантность найденной ссылки"""
        title = link_data.get('title', '').lower()
        url = link_data.get('link', '').lower()
        snippet = link_data.get('snippet', '').lower()
        
        method_lower = method_name.lower()
        service_lower = service_name.lower()
        
        score = 0
        
        # Бонусы за совпадения в заголовке
        if method_lower in title:
            score += 20
        
        # Бонусы за совпадения в URL
        if any(word in url for word in method_lower.split()):
            score += 15
        
        # Бонусы за API-специфичные пути
        if any(path in url for path in ['/api/', '/docs/', '/reference/', '/documentation/']):
            score += 10
        
        # Бонусы за совпадения в сниппете
        if method_lower in snippet:
            score += 10
        
        # Бонус за позицию в поиске (чем выше, тем лучше)
        position = link_data.get('position', 10)
        score += max(0, 10 - position)
        
        # Штраф за общие страницы
        if any(word in title for word in ['overview', 'getting started', 'introduction']):
            score -= 5
        
        return score
    
    def find_best_method_link(self, search_result: dict) -> dict:
        """Находит наиболее релевантную ссылку на документацию метода"""
        if not search_result or not search_result.get('links'):
            return None
        
        method_name = search_result['method']
        service_name = search_result['service']
        links = search_result['links']
        
        # Оцениваем все ссылки
        scored_links = []
        for link_data in links:
            score = self.score_method_link(link_data, method_name, service_name)
            scored_links.append((score, link_data))
        
        # Сортируем по убыванию оценки
        scored_links.sort(reverse=True, key=lambda x: x[0])
        
        if scored_links:
            best_score, best_link = scored_links[0]
            return {
                'service': service_name,
                'method': method_name,
                'best_link': best_link,
                'score': best_score,
                'all_links': links,
                'source': 'serpapi_filtered'
            }
        
        return None
    
    def process_methods_with_doc_roots(self, methods_file: str, doc_roots_file: str, 
                                     output_file: str = "serpapi_method_results.json"):
        """Основной метод обработки методов с использованием найденных корней документации"""
        
        # Загружаем данные
        methods = self.load_methods_from_file(methods_file)
        doc_roots = self.load_doc_roots_from_file(doc_roots_file)
        
        if not methods:
            logging.error("Не удалось загрузить методы")
            return []
        
        if not doc_roots:
            logging.error("Не удалось загрузить корни документации")
            return []
        
        results = []
        failed_methods = []
        processed_count = 0
        
        logging.info(f"🚀 Начинаем поиск {len(methods)} методов через SerpAPI")
        logging.info(f"📋 Доступно корней документации: {len(doc_roots)}")
        
        for i, method_data in enumerate(methods, 1):
            service_name = method_data.get('name', '')
            method_name = method_data.get('method', '')
            
            if not service_name or not method_name:
                logging.warning(f"⚠️ Пропускаем метод с неполными данными: {method_data}")
                continue
            
            # Проверяем, есть ли корень документации для этого сервиса
            if service_name not in doc_roots:
                logging.warning(f"⚠️ [{service_name}] Корень документации не найден, пропускаем")
                failed_methods.append({
                    'service': service_name,
                    'method': method_name,
                    'reason': 'no_doc_root'
                })
                continue
            
            doc_root_url = doc_roots[service_name]
            domain = self.extract_domain_from_url(doc_root_url)
            
            if not domain:
                logging.error(f"❌ [{service_name}] Не удалось извлечь домен из {doc_root_url}")
                failed_methods.append({
                    'service': service_name,
                    'method': method_name,
                    'reason': 'invalid_domain'
                })
                continue
            
            print(f"[{i}/{len(methods)}] {service_name}: {method_name}")
            
            # Ищем метод через SerpAPI
            search_result = self.search_method_with_serpapi(method_name, service_name, domain)
            
            if search_result and search_result.get('links'):
                # Находим лучшую ссылку
                best_result = self.find_best_method_link(search_result)
                
                if best_result:
                    results.append(best_result)
                    logging.info(f"✅ [{service_name}] Найдена документация для '{method_name}'")
                    print(f"✅ {method_name}")
                else:
                    failed_methods.append({
                        'service': service_name,
                        'method': method_name,
                        'reason': 'no_relevant_links'
                    })
                    logging.warning(f"❌ [{service_name}] Не найдено релевантных ссылок для '{method_name}'")
                    print(f"❌ {method_name}")
            else:
                failed_methods.append({
                    'service': service_name,
                    'method': method_name,
                    'reason': 'no_search_results'
                })
                logging.error(f"❌ [{service_name}] Нет результатов поиска для '{method_name}'")
                print(f"❌ {method_name}")
            
            processed_count += 1
            
            # Задержка между запросами
            if processed_count < len(methods):
                time.sleep(self.request_delay)
        
        # Итоговый отчет
        logging.info(f"\n{'='*60}")
        logging.info(f"📊 ИТОГОВЫЙ ОТЧЕТ (SERPAPI METHOD FINDER)")
        logging.info(f"{'='*60}")
        logging.info(f"✅ Найдено документации методов: {len(results)} из {processed_count}")
        logging.info(f"❌ Не найдено: {len(failed_methods)} из {processed_count}")
        if processed_count > 0:
            logging.info(f"📈 Процент успеха: {len(results)/processed_count*100:.1f}%")
        
        print(f"\n📊 Найдено: {len(results)} из {processed_count}")
        
        # Сохраняем результаты
        output_data = {
            'summary': {
                'total_methods': len(methods),
                'processed_methods': processed_count,
                'found_methods': len(results),
                'failed_methods': len(failed_methods),
                'success_rate': len(results)/processed_count*100 if processed_count > 0 else 0
            },
            'results': results,
            'failed_methods': failed_methods
        }
        
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(output_data, f, ensure_ascii=False, indent=2)
        
        logging.info(f"💾 Результаты сохранены в {output_file}")
        print(f"💾 Результаты сохранены в {output_file}")
        
        return results


def main():
    # Инициализация
    finder = SerpAPIMethodFinder()
    
    # Обрабатываем методы с использованием найденных корней документации
    finder.process_methods_with_doc_roots(
        methods_file="api_methods.json",
        doc_roots_file="test_gemini_doc_roots.json",  # Файл с результатами gemini_doc_root_finder
        output_file="serpapi_method_results.json"
    )


if __name__ == "__main__":
    main()