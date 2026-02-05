"""
OpenRouter Link Validator
Скрипт для валидации найденных ссылок на документацию API методов через LLM

Алгоритм:
1. Загружает результаты поиска методов
2. Для каждой найденной ссылки:
   - Скачивает HTML страницу
   - Очищает HTML от лишних элементов
   - Отправляет текст в LLM через OpenRouter
   - LLM проверяет, содержит ли страница документацию нужного метода
3. Сохраняет результаты валидации с оценками

Использует OpenRouter API с моделью gemini-3-flash-preview
"""

import os
import json
import re
import time
import requests
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup
from dotenv import load_dotenv
import logging

# Загружаем переменные окружения
load_dotenv()

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('openrouter_link_validator.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)


class OpenRouterLinkValidator:
    def __init__(self, openrouter_api_key: str = None):
        # Если ключ не передан, берем из переменной окружения
        if openrouter_api_key is None:
            openrouter_api_key = os.getenv('OPENROUTER_API_KEY')
        
        if not openrouter_api_key:
            raise ValueError("OPENROUTER_API_KEY не найден. Укажите ключ в .env файле или передайте в конструктор")
        
        self.openrouter_api_key = openrouter_api_key
        self.openrouter_base_url = "https://openrouter.ai/api/v1"
        self.model = "google/gemini-3-flash-preview"
        
        # Настройки для запросов
        self.request_timeout = 30
        self.max_retries = 3
        self.request_delay = 2  # Задержка между запросами
        
        # Настройки для обработки HTML
        self.max_content_length = 50000  # Максимальная длина контента для LLM
        
        # Headers для веб-запросов
        self.web_headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1'
        }
    
    def load_search_results(self, file_path: str) -> dict:
        """Загружает результаты поиска методов из файла"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logging.error(f"Ошибка загрузки файла {file_path}: {e}")
            return {}
    
    def fetch_webpage_content(self, url: str) -> str:
        """Скачивает содержимое веб-страницы"""
        for attempt in range(self.max_retries):
            try:
                logging.info(f"🌐 Загружаем страницу: {url}")
                
                response = requests.get(
                    url, 
                    headers=self.web_headers, 
                    timeout=self.request_timeout,
                    allow_redirects=True
                )
                response.raise_for_status()
                
                # Проверяем content-type
                content_type = response.headers.get('content-type', '').lower()
                if 'text/html' not in content_type:
                    logging.warning(f"⚠️ Не HTML контент: {content_type}")
                    return None
                
                logging.info(f"✅ Страница загружена, размер: {len(response.text)} символов")
                return response.text
                
            except requests.exceptions.RequestException as e:
                logging.error(f"❌ Ошибка загрузки (попытка {attempt + 1}): {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(2 ** attempt)  # Экспоненциальная задержка
                else:
                    return None
        
        return None
    
    def clean_html_content(self, html_content: str) -> str:
        """Очищает HTML и извлекает текстовое содержимое"""
        try:
            soup = BeautifulSoup(html_content, 'html.parser')
            
            # Удаляем ненужные элементы
            for element in soup(['script', 'style', 'nav', 'header', 'footer', 
                               'aside', 'iframe', 'noscript', 'meta', 'link']):
                element.decompose()
            
            # Удаляем комментарии
            for comment in soup.find_all(string=lambda text: isinstance(text, str) and text.strip().startswith('<!--')):
                comment.extract()
            
            # Извлекаем основной контент
            main_content = None
            
            # Ищем основной контент по тегам
            for selector in ['main', 'article', '.content', '.documentation', 
                           '.docs', '#content', '.main-content', '.api-docs']:
                main_content = soup.select_one(selector)
                if main_content:
                    break
            
            # Если не нашли основной контент, берем body
            if not main_content:
                main_content = soup.find('body') or soup
            
            # Извлекаем текст
            text = main_content.get_text(separator=' ', strip=True)
            
            # Очищаем текст
            text = re.sub(r'\s+', ' ', text)  # Убираем лишние пробелы
            text = re.sub(r'\n\s*\n', '\n', text)  # Убираем лишние переносы
            
            # Ограничиваем длину
            if len(text) > self.max_content_length:
                text = text[:self.max_content_length] + "..."
                logging.info(f"📝 Текст обрезан до {self.max_content_length} символов")
            
            logging.info(f"🧹 HTML очищен, получено {len(text)} символов текста")
            return text
            
        except Exception as e:
            logging.error(f"❌ Ошибка очистки HTML: {e}")
            return None
    
    def generate_validation_prompt(self, method_name: str, service_name: str, 
                                 page_content: str, page_url: str) -> str:
        """Генерирует промпт для валидации через LLM"""
        prompt = f"""
Проанализируй содержимое страницы документации API и определи, содержит ли она информацию о конкретном методе.

ЗАДАЧА: Проверить, есть ли на странице документация для метода "{method_name}" сервиса "{service_name}".

URL страницы: {page_url}

СОДЕРЖИМОЕ СТРАНИЦЫ:
{page_content}

ИНСТРУКЦИИ:
1. Внимательно изучи содержимое страницы
2. Найди упоминания метода "{method_name}" или похожих названий
3. Проверь, есть ли описание функциональности этого метода
4. Оцени качество и полноту документации

ОТВЕТЬ В ФОРМАТЕ JSON:
{{
    "method_found": true/false,
    "confidence": 0-100,
    "method_mentions": ["список найденных упоминаний метода"],
    "documentation_quality": "excellent/good/fair/poor/none",
    "relevant_sections": ["список релевантных разделов"],
    "explanation": "подробное объяснение результата анализа"
}}

КРИТЕРИИ ОЦЕНКИ:
- method_found: true если найдена документация именно этого метода
- confidence: уверенность в результате (0-100%)
- documentation_quality: качество найденной документации
- relevant_sections: разделы страницы, относящиеся к методу
- explanation: детальное объяснение почему метод найден/не найден

Будь точным и объективным в анализе.
"""
        return prompt
    
    def validate_with_llm(self, method_name: str, service_name: str, 
                         page_content: str, page_url: str) -> dict:
        """Валидирует содержимое страницы через OpenRouter LLM"""
        
        prompt = self.generate_validation_prompt(method_name, service_name, page_content, page_url)
        
        headers = {
            'Authorization': f'Bearer {self.openrouter_api_key}',
            'Content-Type': 'application/json',
            'HTTP-Referer': 'https://github.com/your-repo',  # Опционально
            'X-Title': 'API Documentation Validator'  # Опционально
        }
        
        payload = {
            'model': self.model,
            'messages': [
                {
                    'role': 'user',
                    'content': prompt
                }
            ],
            'temperature': 0.1,  # Низкая температура для более точных результатов
            'max_tokens': 1000
        }
        
        for attempt in range(self.max_retries):
            try:
                logging.info(f"🤖 Отправляем запрос в LLM для валидации '{method_name}'")
                
                response = requests.post(
                    f"{self.openrouter_base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                    timeout=self.request_timeout
                )
                response.raise_for_status()
                
                data = response.json()
                
                if 'choices' in data and len(data['choices']) > 0:
                    llm_response = data['choices'][0]['message']['content']
                    
                    # Пытаемся извлечь JSON из ответа
                    try:
                        # Ищем JSON в ответе
                        json_match = re.search(r'\{.*\}', llm_response, re.DOTALL)
                        if json_match:
                            result = json.loads(json_match.group())
                            logging.info(f"✅ LLM валидация завершена: {result.get('method_found', False)}")
                            return result
                        else:
                            # Если JSON не найден, создаем базовый результат
                            logging.warning("⚠️ Не удалось извлечь JSON из ответа LLM")
                            return {
                                'method_found': False,
                                'confidence': 0,
                                'method_mentions': [],
                                'documentation_quality': 'none',
                                'relevant_sections': [],
                                'explanation': f'Ошибка парсинга ответа LLM: {llm_response[:200]}...'
                            }
                    except json.JSONDecodeError as e:
                        logging.error(f"❌ Ошибка парсинга JSON ответа LLM: {e}")
                        return {
                            'method_found': False,
                            'confidence': 0,
                            'method_mentions': [],
                            'documentation_quality': 'none',
                            'relevant_sections': [],
                            'explanation': f'Ошибка парсинга JSON: {str(e)}'
                        }
                else:
                    logging.error("❌ Некорректный ответ от OpenRouter API")
                    return None
                    
            except requests.exceptions.RequestException as e:
                logging.error(f"❌ Ошибка запроса к OpenRouter (попытка {attempt + 1}): {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(2 ** attempt)
                else:
                    return None
        
        return None
    
    def validate_single_result(self, result: dict) -> dict:
        """Валидирует один результат поиска"""
        service = result.get('service', '')
        method = result.get('method', '')
        best_link = result.get('best_link', {})
        url = best_link.get('link', '')
        
        if not url:
            return {
                'service': service,
                'method': method,
                'url': url,
                'validation_status': 'no_url',
                'validation_result': None,
                'error': 'URL не найден'
            }
        
        logging.info(f"🔍 Валидируем: {service} - {method}")
        logging.info(f"🔗 URL: {url}")
        
        # Скачиваем страницу
        html_content = self.fetch_webpage_content(url)
        if not html_content:
            return {
                'service': service,
                'method': method,
                'url': url,
                'validation_status': 'fetch_failed',
                'validation_result': None,
                'error': 'Не удалось загрузить страницу'
            }
        
        # Очищаем HTML
        clean_content = self.clean_html_content(html_content)
        if not clean_content:
            return {
                'service': service,
                'method': method,
                'url': url,
                'validation_status': 'clean_failed',
                'validation_result': None,
                'error': 'Не удалось очистить HTML'
            }
        
        # Валидируем через LLM
        validation_result = self.validate_with_llm(method, service, clean_content, url)
        if not validation_result:
            return {
                'service': service,
                'method': method,
                'url': url,
                'validation_status': 'llm_failed',
                'validation_result': None,
                'error': 'Ошибка валидации через LLM'
            }
        
        return {
            'service': service,
            'method': method,
            'url': url,
            'validation_status': 'success',
            'validation_result': validation_result,
            'original_score': result.get('score', 0),
            'error': None
        }
    
    def validate_search_results(self, input_file: str, output_file: str = "validated_results.json"):
        """Валидирует все результаты поиска из файла"""
        
        # Загружаем результаты поиска
        search_data = self.load_search_results(input_file)
        if not search_data:
            logging.error("❌ Не удалось загрузить результаты поиска")
            return []
        
        results = search_data.get('results', [])
        if not results:
            logging.error("❌ Нет результатов для валидации")
            return []
        
        logging.info(f"🚀 Начинаем валидацию {len(results)} результатов")
        
        validated_results = []
        successful_validations = 0
        failed_validations = 0
        
        for i, result in enumerate(results, 1):
            print(f"[{i}/{len(results)}] Валидируем: {result.get('service', '')} - {result.get('method', '')}")
            
            validation_result = self.validate_single_result(result)
            validated_results.append(validation_result)
            
            if validation_result['validation_status'] == 'success':
                method_found = validation_result['validation_result'].get('method_found', False)
                confidence = validation_result['validation_result'].get('confidence', 0)
                
                if method_found:
                    successful_validations += 1
                    logging.info(f"✅ Метод найден (уверенность: {confidence}%)")
                    print(f"✅ Найден (уверенность: {confidence}%)")
                else:
                    failed_validations += 1
                    logging.info(f"❌ Метод не найден (уверенность: {confidence}%)")
                    print(f"❌ Не найден (уверенность: {confidence}%)")
            else:
                failed_validations += 1
                error = validation_result.get('error', 'Неизвестная ошибка')
                logging.error(f"❌ Ошибка валидации: {error}")
                print(f"❌ Ошибка: {error}")
            
            # Задержка между запросами
            if i < len(results):
                time.sleep(self.request_delay)
        
        # Подготавливаем итоговые данные
        summary = {
            'total_results': len(results),
            'successful_validations': successful_validations,
            'failed_validations': failed_validations,
            'validation_success_rate': (successful_validations / len(results) * 100) if results else 0,
            'processing_date': time.strftime('%Y-%m-%d %H:%M:%S')
        }
        
        output_data = {
            'summary': summary,
            'validated_results': validated_results,
            'original_search_summary': search_data.get('summary', {})
        }
        
        # Сохраняем результаты
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(output_data, f, ensure_ascii=False, indent=2)
        
        # Итоговый отчет
        logging.info(f"\n{'='*60}")
        logging.info(f"📊 ИТОГОВЫЙ ОТЧЕТ ВАЛИДАЦИИ")
        logging.info(f"{'='*60}")
        logging.info(f"📋 Всего результатов: {len(results)}")
        logging.info(f"✅ Успешных валидаций: {successful_validations}")
        logging.info(f"❌ Неуспешных валидаций: {failed_validations}")
        logging.info(f"📈 Процент успеха: {summary['validation_success_rate']:.1f}%")
        logging.info(f"💾 Результаты сохранены в {output_file}")
        
        print(f"\n📊 Валидация завершена!")
        print(f"✅ Успешно: {successful_validations}/{len(results)} ({summary['validation_success_rate']:.1f}%)")
        print(f"💾 Результаты сохранены в {output_file}")
        
        return validated_results


def main():
    """Основная функция для тестирования"""
    
    # Проверяем наличие API ключа
    if not os.getenv('OPENROUTER_API_KEY'):
        print("❌ OPENROUTER_API_KEY не найден в .env файле")
        print("Добавьте ключ OpenRouter в .env файл:")
        print("OPENROUTER_API_KEY=your_openrouter_key_here")
        return
    
    try:
        # Инициализируем валидатор
        validator = OpenRouterLinkValidator()
        
        # Валидируем результаты из sample_results.json
        validator.validate_search_results(
            input_file="sample_results.json",
            output_file="validated_sample_results.json"
        )
        
    except Exception as e:
        print(f"❌ Ошибка: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()