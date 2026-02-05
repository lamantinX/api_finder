import os
import json
import asyncio
import aiohttp
import serpapi
from typing import List, Dict, Optional
from urllib.parse import urljoin, urlparse
import re
from dotenv import load_dotenv
import time
import logging

# Загружаем переменные окружения из .env файла
load_dotenv()

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('enhanced_api_doc_finder.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)


class EnhancedAPIDocFinder:
    def __init__(self, serpapi_key: str = None, max_concurrent: int = 5):
        # Если ключ не передан, берем из переменной окружения
        if serpapi_key is None:
            serpapi_key = os.getenv('SERPAPI_KEY')
        
        if not serpapi_key:
            raise ValueError("SERPAPI_KEY не найден. Укажите ключ в .env файле или передайте в конструктор")
        
        self.serpapi_key = serpapi_key
        self.max_concurrent = max_concurrent
        self.semaphore = asyncio.Semaphore(max_concurrent)
        
        # Расширенный список путей для OpenAPI с специфичными для сервисов
        self.common_api_specs = [
            "/openapi.json",
            "/swagger.json", 
            "/api-docs",
            "/docs/openapi.json",
            "/v1/openapi.json",
            "/api/v1/openapi.json",
            "/swagger/v1/swagger.json",
            "/api/swagger.json",
            "/docs/swagger.json",
            "/.well-known/openapi.json"
        ]
        
        # Специфичные пути для известных сервисов
        self.service_specific_paths = {
            "hubspot": [
                "https://api.hubapi.com/api-catalog-public/v1/apis",
                "https://developers.hubspot.com/docs/api/overview"
            ],
            "slack": [
                "https://api.slack.com/methods",
                "https://slack.com/api/methods"
            ],
            "twilio": [
                "https://www.twilio.com/docs/openapi",
                "https://raw.githubusercontent.com/twilio/twilio-oai/main/spec/json/twilio_api_v2010.json"
            ],
            "stripe": [
                "https://raw.githubusercontent.com/stripe/openapi/master/openapi/spec3.json"
            ],
            "github": [
                "https://raw.githubusercontent.com/github/rest-api-description/main/descriptions/api.github.com/api.github.com.json"
            ],
            "bitly": [
                "https://dev.bitly.com/api-reference/",
                "https://bitly.com/pages/api"
            ],
            "zoom": [
                "https://marketplace.zoom.us/docs/api-reference/zoom-api/",
                "https://github.com/zoom/api/blob/master/zoom-api.yaml"
            ]
        }
    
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
        
        # Не обрабатываем отрицательные ответы (проверяем в начале)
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
    
    async def find_openapi_spec(self, service_name: str) -> Optional[str]:
        """Пытается найти OpenAPI спецификацию для сервиса"""
        service_clean = service_name.lower().replace(' ', '').replace('-', '')
        
        logging.info(f"🔍 [{service_name}] Поиск OpenAPI спецификации...")
        
        # Сначала проверяем специфичные пути для известных сервисов
        if service_clean in self.service_specific_paths:
            logging.info(f"🎯 [{service_name}] Проверяем специфичные пути для {service_clean}")
            for spec_url in self.service_specific_paths[service_clean]:
                try:
                    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
                        async with session.get(spec_url) as response:
                            if response.status == 200:
                                try:
                                    data = await response.json()
                                    if 'openapi' in data or 'swagger' in data:
                                        logging.info(f"✅ [{service_name}] Найдена специфичная OpenAPI спецификация: {spec_url}")
                                        return spec_url
                                except:
                                    # Может быть HTML страница с документацией
                                    content_type = response.headers.get('content-type', '')
                                    if 'text/html' in content_type:
                                        logging.info(f"📄 [{service_name}] Найдена HTML документация: {spec_url}")
                                        return spec_url
                except Exception as e:
                    logging.debug(f"❌ [{service_name}] Ошибка при проверке {spec_url}: {e}")
                    continue
        
        # Затем пробуем угадать стандартные URL
        possible_urls = [
            f"https://api.{service_clean}.com",
            f"https://{service_clean}.com/api",
            f"https://developers.{service_clean}.com",
            f"https://docs.{service_clean}.com",
            f"https://api.{service_clean}.ru",
            f"https://{service_clean}.ru/api"
        ]
        
        logging.debug(f"🔍 [{service_name}] Проверяемые URL: {possible_urls}")
        
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as session:
            for base_url in possible_urls:
                for spec_path in self.common_api_specs:
                    try:
                        url = urljoin(base_url, spec_path)
                        logging.debug(f"🔍 [{service_name}] Проверяем: {url}")
                        async with session.get(url) as response:
                            if response.status == 200:
                                try:
                                    data = await response.json()
                                    if 'openapi' in data or 'swagger' in data:
                                        logging.info(f"✅ [{service_name}] Найдена OpenAPI спецификация: {url}")
                                        return url
                                    else:
                                        logging.debug(f"❌ [{service_name}] {url} - не OpenAPI/Swagger спецификация")
                                except Exception as e:
                                    logging.debug(f"❌ [{service_name}] {url} - ошибка парсинга JSON: {e}")
                                    continue
                            else:
                                logging.debug(f"❌ [{service_name}] {url} - статус {response.status}")
                    except Exception as e:
                        logging.debug(f"❌ [{service_name}] {url} - ошибка запроса: {e}")
                        continue
        
        logging.warning(f"❌ [{service_name}] OpenAPI спецификация не найдена")
        return None
    
    async def search_in_openapi_spec(self, spec_url: str, method_name: str, method_link: str = None) -> Optional[Dict[str, str]]:
        """Ищет метод в OpenAPI спецификации"""
        try:
            logging.info(f"🔍 Поиск метода '{method_name}' в OpenAPI спецификации: {spec_url}")
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
                async with session.get(spec_url) as response:
                    if response.status != 200:
                        logging.warning(f"❌ Не удалось загрузить спецификацию {spec_url}, статус: {response.status}")
                        return None
                    
                    spec = await response.json()
                    
                    # Ищем в paths
                    paths = spec.get('paths', {})
                    logging.info(f"🔍 Найдено {len(paths)} путей в спецификации")
                    
                    for path, methods in paths.items():
                        for http_method, details in methods.items():
                            if isinstance(details, dict):
                                summary = details.get('summary', '').lower()
                                description = details.get('description', '').lower()
                                operation_id = details.get('operationId', '').lower()
                                
                                # Проверяем совпадение с искомым методом или эндпоинтом
                                method_match = method_name.lower() in summary or method_name.lower() in description or method_name.lower() in operation_id
                                endpoint_match = method_link and path in method_link
                                
                                logging.debug(f"🔍 Проверяем путь {path} ({http_method}): summary='{summary}', description='{description}', operationId='{operation_id}'")
                                
                                if method_match or endpoint_match:
                                    logging.info(f"✅ Найдено совпадение в OpenAPI: {path} ({http_method})")
                                    return {
                                        "url": spec_url,
                                        "type": "openapi",
                                        "method_filter": path
                                    }
                    
                    logging.warning(f"❌ Метод '{method_name}' не найден в OpenAPI спецификации")
            
        except Exception as e:
            logging.error(f"❌ Ошибка при поиске в OpenAPI спецификации: {e}")
        
        return None
    
    def generate_search_queries(self, service_name: str, method_name: str, method_link: str = None) -> List[str]:
        """Генерирует различные поисковые запросы для SerpAPI"""
        queries = []
        
        # Основной запрос
        if method_link:
            queries.append(f'''
            Your task is to find the Official Developer Documentation URL for the specified API method.

Priority:

Official HTML documentation page (e.g., https://www.google.com/url?sa=E&source=gmail&q=developers.hubspot.com, dev.bitly.com) describing the SPECIFIC method/endpoint.

Official Swagger UI / ReDoc pages hosting the documentation.

Strict Negative Constraints:

NO github.com or gitlab.com links unless it is the verified official SDK source.

NO generic homepages (e.g., do not return just 'https://api.example.com' if the method is deep inside).

NO broken URLs like 'https://The' or 'https://No'.

Method to find: {service_name}  API - {method_name}. The API endpoint is: {method_link}.

Here are EXAMPLES of how to perform the task. Study them carefully.

---
### 🛑 NEGATIVE EXAMPLES (DO NOT DO THIS)

User Request: "Find documentation for: CoMagic API - Unset tag"
❌ BAD RESPONSE: "https://The"
(Reason: This is a hallucination/broken text, not a URL)

User Request: "Find documentation for: HubSpot API - Find Tasks associated to Contact ID"
❌ BAD RESPONSE: "https://github.com"
(Reason: This is a generic homepage of a code repository, not the official documentation page)

User Request: "Find documentation for: InSales API - New order"
❌ BAD RESPONSE: "https://api.insales.ru"
(Reason: This is the API root URL. I need the specific page describing the 'New order' method)

User Request: "Find documentation for: CallTracking.ru API - New chat"
❌ BAD RESPONSE: "https://Documentation"
(Reason: Hallucination based on text fragments)

---
### ✅ POSITIVE EXAMPLES (FOLLOW THIS FORMAT)

User Request: "Find documentation for: HubSpot API - Create new Contact"
✅ GOOD RESPONSE: "https://developers.hubspot.com/docs/api-reference/crm-contacts-v3/basic/post-crm-v3-objects-contacts"
(Reason: Direct link to the official vendor documentation for the specific endpoint)

User Request: "Find documentation for: Stripe API - Create a charge"
✅ GOOD RESPONSE: "https://docs.stripe.com/api/charges/create"
(Reason: Deep link to the specific method in the official docs)

User Request: "Find documentation for: Telegram Bot API - sendMessage"
✅ GOOD RESPONSE: "https://core.telegram.org/bots/api#sendmessage"
(Reason: Correct anchor link pointing to the specific method on a long page)

---
Reminder:
1. If the URL looks like "https://The" or "https://I", it is WRONG. Return "No".
2. If you find a GitHub root ("github.com"), search again for the official "developers.*" site.
3. Return ONLY the URL.
             
            ''')
        else:

            queries.append(f'''
            Your task is to find the Official Developer Documentation URL for the specified API method.

Priority:

Official HTML documentation page (e.g., https://www.google.com/url?sa=E&source=gmail&q=developers.hubspot.com, dev.bitly.com) describing the SPECIFIC method/endpoint.

Official Swagger UI / ReDoc pages hosting the documentation.

Strict Negative Constraints:

NO github.com or gitlab.com links unless it is the verified official SDK source.

NO generic homepages (e.g., do not return just 'https://api.example.com' if the method is deep inside).

NO broken URLs like 'https://The' or 'https://No'.

Method to find: {service_name}  API - {method_name}. 

Here are EXAMPLES of how to perform the task. Study them carefully.

---
### 🛑 NEGATIVE EXAMPLES (DO NOT DO THIS)

User Request: "Find documentation for: CoMagic API - Unset tag"
❌ BAD RESPONSE: "https://The"
(Reason: This is a hallucination/broken text, not a URL)

User Request: "Find documentation for: HubSpot API - Find Tasks associated to Contact ID"
❌ BAD RESPONSE: "https://github.com"
(Reason: This is a generic homepage of a code repository, not the official documentation page)

User Request: "Find documentation for: InSales API - New order"
❌ BAD RESPONSE: "https://api.insales.ru"
(Reason: This is the API root URL. I need the specific page describing the 'New order' method)

User Request: "Find documentation for: CallTracking.ru API - New chat"
❌ BAD RESPONSE: "https://Documentation"
(Reason: Hallucination based on text fragments)

---
### ✅ POSITIVE EXAMPLES (FOLLOW THIS FORMAT)

User Request: "Find documentation for: HubSpot API - Create new Contact"
✅ GOOD RESPONSE: "https://developers.hubspot.com/docs/api-reference/crm-contacts-v3/basic/post-crm-v3-objects-contacts"
(Reason: Direct link to the official vendor documentation for the specific endpoint)

User Request: "Find documentation for: Stripe API - Create a charge"
✅ GOOD RESPONSE: "https://docs.stripe.com/api/charges/create"
(Reason: Deep link to the specific method in the official docs)

User Request: "Find documentation for: Telegram Bot API - sendMessage"
✅ GOOD RESPONSE: "https://core.telegram.org/bots/api#sendmessage"
(Reason: Correct anchor link pointing to the specific method on a long page)

---
Reminder:
1. If the URL looks like "https://The" or "https://I", it is WRONG. Return "No".
2. If you find a GitHub root ("github.com"), search again for the official "developers.*" site.
3. Return ONLY the URL.
             ''')
        
        # Альтернативные запросы
        queries.append(f'{service_name} API {method_name} documentation official docs')
        queries.append(f'{service_name} developer documentation {method_name} API reference')
        queries.append(f'site:developers.{service_name.lower().replace(" ", "")}.com {method_name} API')
        queries.append(f'"{service_name}" API documentation "{method_name}"')
        
        return queries
    
    async def search_with_serpapi(self, service_name: str, method_name: str, method_link: str = None) -> Optional[Dict[str, str]]:
        """Ищет документацию через SerpAPI Google AI Mode с fallback стратегиями"""
        queries = self.generate_search_queries(service_name, method_name, method_link)
        
        for i, query in enumerate(queries):
            try:
                logging.info(f"🔍 [{service_name}] Поиск через SerpAPI (запрос {i+1}/{len(queries)})...")
                logging.debug(f"🔍 [{service_name}] Запрос: {query}")
                
                # Используем serpapi.Client в отдельном потоке
                loop = asyncio.get_event_loop()
                
                def sync_search():
                    client = serpapi.Client(api_key=self.serpapi_key)
                    return client.search({
                        'engine': 'google_ai_mode' if i == 0 else 'google',
                        'q': query
                    })
                
                results = await loop.run_in_executor(None, sync_search)
                
                logging.debug(f"🔍 [{service_name}] SerpAPI статус: {results.get('search_metadata', {}).get('status', 'Unknown')}")
                
                # Для Google AI Mode проверяем text_blocks
                if i == 0:  # Первый запрос - Google AI Mode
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
                            logging.info(f"✅ [{service_name}] Найдена ссылка через SerpAPI: {urls[0]}")
                            return {
                                "url": urls[0],
                                "type": "html"
                            }
                        elif snippet.lower() in ['no', 'no.']:
                            logging.warning(f"❌ [{service_name}] SerpAPI вернул '{snippet}' - документация не найдена")
                            continue
                        elif snippet and '.' in snippet:
                            # Возможно это домен без протокола
                            normalized_url = self.normalize_url(snippet)
                            if normalized_url != snippet:
                                logging.info(f"✅ [{service_name}] Нормализован URL: {normalized_url}")
                                return {
                                    "url": normalized_url,
                                    "type": "html"
                                }
                else:
                    # Для обычного Google поиска проверяем organic_results
                    organic_results = results.get('organic_results', [])
                    for result in organic_results[:3]:  # Берем первые 3 результата
                        title = result.get('title', '').lower()
                        snippet = result.get('snippet', '').lower()
                        link = result.get('link', '')
                        
                        # Проверяем релевантность
                        if (method_name.lower() in title or method_name.lower() in snippet or
                            'api' in title or 'documentation' in title or 'docs' in title):
                            logging.info(f"✅ [{service_name}] Найдена релевантная ссылка: {link}")
                            return {
                                "url": link,
                                "type": "html"
                            }
                
                # Проверяем answer (на всякий случай)
                answer = results.get('answer', '').strip()
                if answer:
                    logging.info(f"🔍 [{service_name}] Проверяем поле 'answer': '{answer}'")
                    normalized_answer = self.normalize_url(answer)
                    url_pattern = r'https?://[^\s<>"{}|\\^`\[\]]+'
                    urls = re.findall(url_pattern, normalized_answer)
                    if urls:
                        logging.info(f"✅ [{service_name}] Найдена ссылка в 'answer': {urls[0]}")
                        return {
                            "url": urls[0],
                            "type": "html"
                        }
                    elif answer.lower() in ['no', 'no.']:
                        logging.warning(f"❌ [{service_name}] 'answer' содержит '{answer}' - документация не найдена")
                        continue
                
                logging.warning(f"❌ [{service_name}] Запрос {i+1} не дал результатов")
                
            except Exception as e:
                logging.error(f"❌ [{service_name}] Ошибка при поиске через SerpAPI (запрос {i+1}): {e}")
                continue
        
        logging.error(f"❌ [{service_name}] Все поисковые запросы не дали результатов")
        return None
    
    async def find_documentation(self, service_name: str, method_name: str, method_link: str = None) -> Optional[Dict[str, str]]:
        """Основной метод поиска документации с семафором для ограничения параллельности"""
        async with self.semaphore:
            logging.info(f"🚀 [{service_name}] Начинаем поиск документации для метода '{method_name}'")
            if method_link:
                logging.info(f"🔗 [{service_name}] Эндпоинт: {method_link}")
            
            # Шаг 1: Попробуем найти OpenAPI спецификацию
            logging.info(f"📋 [{service_name}] Шаг 1: Поиск OpenAPI спецификации...")
            spec_url = await self.find_openapi_spec(service_name)
            
            if spec_url:
                logging.info(f"📋 [{service_name}] Найдена спецификация: {spec_url}")
                doc_info = await self.search_in_openapi_spec(spec_url, method_name, method_link)
                if doc_info:
                    result = {
                        "url": doc_info["url"],
                        "type": doc_info["type"],
                        "name": f"{service_name} API - {method_name}",
                        "description": f"Мониторинг документации метода {method_name} в {service_name}",
                        "method_filter": doc_info["method_filter"]
                    }
                    logging.info(f"✅ [{service_name}] УСПЕХ через OpenAPI: {result}")
                    return result
                else:
                    logging.warning(f"❌ [{service_name}] Метод не найден в OpenAPI спецификации")
            else:
                logging.warning(f"❌ [{service_name}] OpenAPI спецификация не найдена")
            
            # Шаг 2: Поиск через SerpAPI с fallback стратегиями
            logging.info(f"🌐 [{service_name}] Шаг 2: Поиск через SerpAPI с fallback стратегиями...")
            doc_info = await self.search_with_serpapi(service_name, method_name, method_link)
            
            if doc_info:
                result = {
                    "url": doc_info["url"],
                    "type": doc_info["type"],
                    "name": f"{service_name} API - {method_name}",
                    "description": f"Мониторинг документации метода {method_name} в {service_name}"
                }
                logging.info(f"✅ [{service_name}] УСПЕХ через SerpAPI: {result}")
                return result
            else:
                logging.error(f"❌ [{service_name}] НЕУДАЧА: Документация не найдена ни через OpenAPI, ни через SerpAPI")
                logging.error(f"❌ [{service_name}] Возможные причины:")
                logging.error(f"   - Сервис не предоставляет публичную OpenAPI спецификацию")
                logging.error(f"   - Документация находится в закрытом разделе")
                logging.error(f"   - Неточное название сервиса или метода")
                logging.error(f"   - Все поисковые стратегии не смогли найти релевантную документацию")
                logging.error(f"   - Документация может быть на другом языке или в другом формате")
            
            return None
    
    async def process_methods_file(self, file_path: str, output_file: str = "enhanced_results.json"):
        """Обрабатывает файл с методами асинхронно и сохраняет результаты"""
        methods = self.load_methods_from_file(file_path)
        
        # Создаем задачи для асинхронного выполнения
        tasks = []
        for method_info in methods:
            service = method_info.get('name', '')
            method = method_info.get('method', '')
            method_link = method_info.get('method_link', '')
            
            if not service or not method:
                logging.warning(f"❌ Пропущен метод из-за отсутствия данных: {method_info}")
                continue
            
            task = self.find_documentation(service, method, method_link)
            tasks.append((task, service, method, method_link))
        
        # Выполняем все задачи параллельно
        logging.info(f"🚀 Запускаем {len(tasks)} задач с параллельностью {self.max_concurrent}")
        start_time = time.time()
        
        results = []
        failed_methods = []
        completed_tasks = await asyncio.gather(*[task[0] for task in tasks], return_exceptions=True)
        
        for i, (result, (_, service, method, method_link)) in enumerate(zip(completed_tasks, tasks)):
            if isinstance(result, Exception):
                error_msg = f"Исключение при обработке: {result}"
                logging.error(f"❌ [{service}] {error_msg}")
                failed_methods.append({
                    'service': service,
                    'method': method,
                    'method_link': method_link,
                    'reason': error_msg
                })
                print(f"❌ {service} - {method}")
                continue
            
            if result:
                results.append(result)
                logging.info(f"✅ [{service}] Документация найдена")
                print(f"✅ {service} - {method}")
            else:
                reason = "Документация не найдена ни через OpenAPI, ни через SerpAPI (все стратегии)"
                logging.error(f"❌ [{service}] {reason}")
                failed_methods.append({
                    'service': service,
                    'method': method,
                    'method_link': method_link,
                    'reason': reason
                })
                print(f"❌ {service} - {method}")
        
        end_time = time.time()
        
        # Создаем детальный отчет о неудачах
        logging.info(f"\n{'='*60}")
        logging.info(f"📊 ИТОГОВЫЙ ОТЧЕТ (УЛУЧШЕННАЯ ВЕРСИЯ)")
        logging.info(f"{'='*60}")
        logging.info(f"⏱️  Время выполнения: {end_time - start_time:.2f} секунд")
        logging.info(f"✅ Найдено документации: {len(results)} из {len(tasks)}")
        logging.info(f"❌ Не найдено: {len(failed_methods)} из {len(tasks)}")
        logging.info(f"📈 Процент успеха: {len(results)/len(tasks)*100:.1f}%")
        
        if failed_methods:
            logging.info(f"\n🔍 АНАЛИЗ НЕУДАЧ:")
            logging.info(f"{'='*60}")
            
            # Группируем неудачи по причинам
            failure_reasons = {}
            for failed in failed_methods:
                reason = failed['reason']
                if reason not in failure_reasons:
                    failure_reasons[reason] = []
                failure_reasons[reason].append(f"{failed['service']} - {failed['method']}")
            
            for reason, methods in failure_reasons.items():
                logging.info(f"\n❌ Причина: {reason}")
                logging.info(f"   Количество: {len(methods)}")
                for method in methods:
                    logging.info(f"   - {method}")
        
        print(f"\n⏱️  Обработано за {end_time - start_time:.2f} секунд")
        print(f"📊 Найдено: {len(results)} из {len(tasks)} (улучшение: +{len(results) - 13} по сравнению с базовой версией)")
        
        # Сохраняем результаты
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        
        # Сохраняем отчет о неудачах
        failure_report_file = output_file.replace('.json', '_failures.json')
        with open(failure_report_file, 'w', encoding='utf-8') as f:
            json.dump(failed_methods, f, ensure_ascii=False, indent=2)
        
        logging.info(f"💾 Результаты сохранены в {output_file}")
        logging.info(f"💾 Отчет о неудачах сохранен в {failure_report_file}")
        print(f"💾 Результаты сохранены в {output_file}")
        print(f"💾 Отчет о неудачах: {failure_report_file}")
        
        return results


async def main():
    # Инициализация с ограничением параллельности
    finder = EnhancedAPIDocFinder(max_concurrent=10)
    
    # Обрабатываем методы асинхронно
    await finder.process_methods_file("api_methods.json")


if __name__ == "__main__":
    asyncio.run(main())