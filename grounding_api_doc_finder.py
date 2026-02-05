"""
API Doc Finder с отслеживанием прогресса
Использует Google Search Grounding для поиска документации API

Особенности:
- Отслеживание прогресса через второй JSON файл
- Возможность перезапуска без потери прогресса
- Обработка больших объемов данных (5000+ записей)
- Двухэтапный поиск с множественными запросами
- Валидация URL
"""
import os
import argparse
import re
import json
import time
import httpx
from urllib.parse import urlparse
from dotenv import load_dotenv
from google import genai
from google.genai import types

# Загружаем переменные окружения
load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    raise ValueError("GEMINI_API_KEY не найден в .env файле")

client = genai.Client(api_key=api_key)

# Настраиваем Google Search Grounding
grounding_tool = types.Tool(google_search=types.GoogleSearch())
config = types.GenerateContentConfig(tools=[grounding_tool])

# Кэш доменов
DOMAIN_CACHE = {}

# Синонимы методов
METHOD_SYNONYMS = {
    'create': ['add', 'new', 'post', 'insert', 'make'],
    'delete': ['remove', 'destroy', 'drop', 'erase'],
    'update': ['edit', 'modify', 'change', 'patch', 'put'],
    'get': ['fetch', 'retrieve', 'read', 'obtain', 'list'],
    'send': ['post', 'submit', 'dispatch', 'transmit'],
}


def get_method_synonyms(method_name):
    """Генерирует список синонимов для названия метода"""
    method_lower = method_name.lower()
    synonyms = [method_name]
    
    for key, values in METHOD_SYNONYMS.items():
        if key in method_lower:
            for syn in values:
                new_method = method_lower.replace(key, syn)
                if new_method not in [s.lower() for s in synonyms]:
                    synonyms.append(new_method.title() if method_name[0].isupper() else new_method)
    
    return synonyms


def validate_url(url, timeout=5):
    """Проверяет доступность URL"""
    if not url or 'vertexaisearch.cloud.google.com' in url:
        return False, None, None
    
    try:
        with httpx.Client(follow_redirects=True, timeout=timeout) as client:
            response = client.head(url)
            return response.status_code < 400, response.status_code, str(response.url)
    except Exception:
        try:
            with httpx.Client(follow_redirects=True, timeout=timeout) as client:
                response = client.get(url)
                return response.status_code < 400, response.status_code, str(response.url)
        except Exception:
            return False, None, None


def find_api_documentation_domain(platform_name, model='gemini-2.0-flash-exp'):
    """Находит домен официальной документации API"""
    cache_key = platform_name.lower().strip()
    if cache_key in DOMAIN_CACHE:
        return DOMAIN_CACHE[cache_key]
    
    query = f"""Найди официальный сайт документации API для {platform_name}.
Верни ТОЛЬКО домен документации (например: developer.todoist.com, apidoc.planfact.io).
Не возвращай общий сайт компании, нужен именно портал для разработчиков.
Ответь одним словом - только домен."""
    
    try:
        response = client.models.generate_content(
            model=model,
            contents=query,
            config=config,
        )
        
        if hasattr(response, 'text') and response.text:
            text = response.text.strip()
            domain_match = re.search(r'(?:https?://)?([a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[a-zA-Z0-9-]+)?)', text)
            if domain_match:
                domain = domain_match.group(1)
                DOMAIN_CACHE[cache_key] = domain
                return domain
        
        if hasattr(response, 'candidates') and response.candidates:
            candidate = response.candidates[0]
            if hasattr(candidate, 'grounding_metadata'):
                grounding_metadata = candidate.grounding_metadata
                if hasattr(grounding_metadata, 'grounding_chunks') and grounding_metadata.grounding_chunks:
                    for chunk in grounding_metadata.grounding_chunks:
                        if hasattr(chunk, 'web') and chunk.web and hasattr(chunk.web, 'uri'):
                            parsed = urlparse(chunk.web.uri)
                            if parsed.netloc and 'google.com' not in parsed.netloc:
                                domain = parsed.netloc
                                DOMAIN_CACHE[cache_key] = domain
                                return domain
    
    except Exception as e:
        print(f"  [!] Ошибка при поиске домена: {e}")
    
    return None


def create_multiple_search_queries(platform_name, method_name, api_domain=None):
    """Создает несколько вариантов поисковых запросов"""
    queries = []
    
    base_query = f"Найди официальную документацию {platform_name} для метода: {method_name}"
    if api_domain:
        base_query += f"\nИщи на сайте {api_domain}"
    base_query += "\nВерни прямую ссылку на страницу с описанием параметров этого метода."
    queries.append(("base", base_query))
    
    synonyms = get_method_synonyms(method_name)
    if len(synonyms) > 1:
        syn_query = f"Найди официальную документацию {platform_name} для метода: {' или '.join(synonyms[:3])}"
        if api_domain:
            syn_query += f"\nИщи на сайте {api_domain}"
        syn_query += "\nВерни прямую ссылку на страницу с описанием параметров."
        queries.append(("synonym", syn_query))
    
    endpoint_query = f"{platform_name} API endpoint {method_name}"
    if api_domain:
        endpoint_query = f"site:{api_domain} {method_name} endpoint"
    queries.append(("endpoint", endpoint_query))
    
    dev_query = f"How to {method_name.lower()} using {platform_name}? Official API documentation link"
    if api_domain:
        dev_query += f" site:{api_domain}"
    queries.append(("developer", dev_query))
    
    return queries


def extract_urls_from_response(response):
    """Извлекает все URL из ответа модели"""
    all_urls = []
    
    if hasattr(response, 'candidates') and response.candidates:
        candidate = response.candidates[0]
        if hasattr(candidate, 'grounding_metadata'):
            grounding_metadata = candidate.grounding_metadata
            if hasattr(grounding_metadata, 'grounding_chunks') and grounding_metadata.grounding_chunks:
                for chunk in grounding_metadata.grounding_chunks:
                    if hasattr(chunk, 'web') and chunk.web:
                        if hasattr(chunk.web, 'uri'):
                            all_urls.append(chunk.web.uri)
    
    if hasattr(response, 'text') and response.text:
        url_pattern = r'https?://[^\s<>"{}|\\^`\[\]()]+'
        text_urls = re.findall(url_pattern, response.text)
        cleaned_urls = []
        for url in text_urls:
            url = url.rstrip('.,;:!?)\'"`*')
            url = url.rstrip('*')
            if url:
                cleaned_urls.append(url)
        all_urls.extend(cleaned_urls)
    
    seen = set()
    unique_urls = []
    for url in all_urls:
        if url not in seen:
            seen.add(url)
            unique_urls.append(url)
    
    return unique_urls


def search_with_multiple_queries(platform_name, method_name, api_domain=None, model='gemini-2.0-flash-exp'):
    """Выполняет поиск с несколькими вариантами запросов"""
    queries = create_multiple_search_queries(platform_name, method_name, api_domain)
    all_urls = []
    
    for query_type, query in queries:
        try:
            response = client.models.generate_content(
                model=model,
                contents=query,
                config=config,
            )
            
            urls = extract_urls_from_response(response)
            for url in urls:
                if url not in all_urls:
                    all_urls.append(url)
            
            time.sleep(0.3)
            
        except Exception as e:
            print(f"  [!] Ошибка в запросе {query_type}: {e}")
            continue
    
    return all_urls


def two_stage_search(platform_name, method_name, model='gemini-2.0-flash-exp'):
    """Двухэтапный поиск: домен + метод"""
    domain = find_api_documentation_domain(platform_name, model)
    all_urls = search_with_multiple_queries(platform_name, method_name, domain, model)
    return all_urls, domain


def extract_keywords_from_method(method_name):
    """Извлекает ключевые слова из названия метода"""
    stop_words = {'a', 'an', 'the', 'new', 'create', 'get', 'post', 'put', 'delete', 'patch', 
                  'for', 'with', 'to', 'of', 'in', 'on', 'at', 'by', 'from'}
    
    words = re.findall(r'\b\w+\b', method_name.lower())
    keywords = [w for w in words if w not in stop_words and len(w) > 2]
    
    expanded_keywords = []
    for keyword in keywords:
        expanded_keywords.append(keyword)
        if not keyword.endswith('s'):
            expanded_keywords.append(keyword + 's')
        elif keyword.endswith('s') and len(keyword) > 3:
            expanded_keywords.append(keyword[:-1])
    
    return expanded_keywords


def score_url_relevance(url, keywords, method_name=None):
    """Оценивает релевантность URL"""
    url_lower = url.lower()
    score = 0
    
    if keywords:
        for keyword in keywords:
            if keyword in url_lower:
                if '/api/' in url_lower or '~1api' in url_lower or '/rest/' in url_lower:
                    score += 10
                else:
                    score += 5
    
    if method_name:
        method_lower = method_name.lower()
        if 'create' in method_lower or 'new' in method_lower:
            if '/post' in url_lower or '~1post' in url_lower:
                score += 15
        elif 'edit' in method_lower or 'update' in method_lower:
            if '/put' in url_lower or '~1put' in url_lower:
                score += 15
        elif 'delete' in method_lower:
            if '/delete' in url_lower or '~1delete' in url_lower:
                score += 15
    
    if 'postman.com' in url_lower:
        score += 15
    
    return score


def find_documentation_url(urls, api_domain=None, keywords=None, method_name=None):
    """Находит наиболее релевантную ссылку"""
    if not urls:
        return None
    
    filtered_urls = [url for url in urls if 'vertexaisearch.cloud.google.com' not in url]
    if not filtered_urls:
        filtered_urls = urls
    
    if api_domain:
        domain_urls = [url for url in filtered_urls if api_domain in url]
        if domain_urls:
            filtered_urls = domain_urls
    
    if not keywords and method_name:
        keywords = extract_keywords_from_method(method_name)
    
    anchor_urls = [url for url in filtered_urls if '#' in url and not url.endswith('#')]
    
    scored_urls = []
    for url in filtered_urls:
        score = score_url_relevance(url, keywords or [], method_name)
        scored_urls.append((score, url))
    
    scored_urls.sort(reverse=True, key=lambda x: x[0])
    
    if anchor_urls and scored_urls:
        for score, url in scored_urls:
            if url in anchor_urls and score >= 10:
                return url
    
    if anchor_urls and scored_urls:
        for score, url in scored_urls:
            if url in anchor_urls:
                return url
    
    if anchor_urls:
        return anchor_urls[0]
    
    if scored_urls and scored_urls[0][0] >= 10:
        return scored_urls[0][1]
    
    return filtered_urls[0] if filtered_urls else None


def parse_name_to_platform_and_method(name):
    """Парсит 'Platform API - Method name' на платформу и метод"""
    if ' - ' in name:
        parts = name.split(' - ', 1)
        platform = parts[0].strip()
        method = parts[1].strip()
        return platform, method
    return None, None


def load_json_file(filepath):
    """Загружает JSON файл"""
    if not os.path.exists(filepath):
        return []
    
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            return json.load(f)
    except json.JSONDecodeError:
        print(f"[!] Ошибка чтения {filepath}, файл поврежден")
        return []
    except Exception as e:
        print(f"[!] Ошибка загрузки {filepath}: {e}")
        return []


def save_json_file(filepath, data):
    """Сохраняет данные в JSON файл"""
    try:
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        print(f"[!] Ошибка сохранения {filepath}: {e}")
        return False


def process_with_progress_tracking(input_file, output_file, model='gemini-2.0-flash-exp', 
                                   validate_urls=False, delay=0.5):
    """
    Обрабатывает входной файл с отслеживанием прогресса
    
    Args:
        input_file: Путь к входному JSON файлу
        output_file: Путь к файлу прогресса (результаты)
        model: Модель Gemini
        validate_urls: Валидировать найденные URL
        delay: Задержка между запросами (секунды)
    """
    print(f"[*] Загрузка входных данных из: {input_file}")
    input_data = load_json_file(input_file)
    
    if not input_data:
        print("[!] Входной файл пуст или не найден")
        return
    
    print(f"[*] Загружено записей: {len(input_data)}")
    
    print(f"[*] Загрузка файла прогресса из: {output_file}")
    progress_data = load_json_file(output_file)
    
    # Создаем индекс обработанных записей по name
    processed_names = {item.get('name'): item for item in progress_data}
    print(f"[*] Уже обработано записей: {len(processed_names)}")
    
    # Определяем что нужно обработать
    to_process = []
    for item in input_data:
        name = item.get('name', '')
        if not name:
            continue
        if name not in processed_names:
            to_process.append(item)
    
    print(f"[*] Осталось обработать: {len(to_process)}")
    
    if not to_process:
        print("[✓] Все записи уже обработаны!")
        return
    
    print(f"[*] Модель: {model}")
    print(f"[*] Валидация URL: {'включена' if validate_urls else 'отключена'}")
    print(f"[*] Задержка между запросами: {delay}с")
    print("="*80)
    
    successful = 0
    failed = 0
    
    for i, item in enumerate(to_process, 1):
        name = item.get('name', '')
        expected_url = item.get('url', '')
        
        print(f"\n[{i}/{len(to_process)}] {name}")
        
        # Парсим name
        platform, method = parse_name_to_platform_and_method(name)
        
        if not platform or not method:
            print(f"  [!] Ошибка парсинга name")
            result = {
                'name': name,
                'expected_url': expected_url,
                'found_url': None,
                'all_urls': [],
                'error': 'Не удалось распарсить name',
                'url_valid': None
            }
            progress_data.append(result)
            save_json_file(output_file, progress_data)
            failed += 1
            continue
        
        try:
            # Выполняем двухэтапный поиск
            all_urls, domain = two_stage_search(platform, method, model)
            
            # Находим лучшую ссылку
            found_url = find_documentation_url(
                all_urls,
                api_domain=domain,
                keywords=None,
                method_name=method
            )
            
            # Валидация URL
            url_valid = None
            if validate_urls and found_url:
                is_valid, status_code, final_url = validate_url(found_url)
                url_valid = is_valid
                if is_valid and final_url and final_url != found_url:
                    found_url = final_url
            
            if found_url:
                print(f"  [✓] Найдено: {found_url[:80]}...")
                successful += 1
            else:
                print(f"  [✗] Не найдено")
                failed += 1
            
            # Сохраняем результат
            result = {
                'name': name,
                'expected_url': expected_url,
                'found_url': found_url,
                'all_urls': all_urls[:5],  # Первые 5 ссылок
                'domain': domain,
                'url_valid': url_valid,
                'error': None
            }
            
            progress_data.append(result)
            
            # Сразу сохраняем в файл
            if save_json_file(output_file, progress_data):
                print(f"  [✓] Прогресс сохранен ({len(progress_data)} записей)")
            else:
                print(f"  [!] Ошибка сохранения прогресса")
            
        except Exception as e:
            print(f"  [!] Ошибка обработки: {e}")
            result = {
                'name': name,
                'expected_url': expected_url,
                'found_url': None,
                'all_urls': [],
                'error': str(e),
                'url_valid': None
            }
            progress_data.append(result)
            save_json_file(output_file, progress_data)
            failed += 1
        
        # Задержка между запросами
        if i < len(to_process):
            time.sleep(delay)
    
    # Итоговая статистика
    print("\n" + "="*80)
    print("ИТОГОВАЯ СТАТИСТИКА")
    print("="*80)
    print(f"Всего записей в файле: {len(input_data)}")
    print(f"Обработано в этом запуске: {len(to_process)}")
    print(f"Успешно найдено: {successful}")
    print(f"Не найдено: {failed}")
    print(f"Всего в файле прогресса: {len(progress_data)}")
    print("="*80)
    print(f"\n[✓] Результаты сохранены в: {output_file}")


def main():
    parser = argparse.ArgumentParser(
        description='API Doc Finder с отслеживанием прогресса',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Примеры использования:

  # Базовый запуск (обработает все необработанные записи):
  python grounding_api_doc_finder.py --input api_methods.json --output api_methods_progress.json
  
  # С валидацией URL:
  python grounding_api_doc_finder.py --input api_methods.json --output api_methods_progress.json --validate
  
  # С увеличенной задержкой между запросами:
  python grounding_api_doc_finder.py --input api_methods.json --output api_methods_progress.json --delay 1.0
  
  # С другой моделью:
  python grounding_api_doc_finder.py --input api_methods.json --output api_methods_progress.json --model gemini-1.5-pro

Особенности:
- Автоматически пропускает уже обработанные записи
- Сохраняет прогресс после каждой записи
- Можно безопасно прерывать и перезапускать
- Подходит для обработки больших файлов (5000+ записей)
        """
    )
    
    parser.add_argument(
        '--input', '-i',
        required=True,
        help='Путь к входному JSON файлу (формат: [{"name": "Platform API - Method", "url": "..."}, ...])'
    )
    
    parser.add_argument(
        '--output', '-o',
        required=True,
        help='Путь к файлу прогресса (результаты будут сохраняться сюда)'
    )
    
    parser.add_argument(
        '--model', '-m',
        default='gemini-2.0-flash-exp',
        help='Модель Gemini (по умолчанию: gemini-2.0-flash-exp)'
    )
    
    parser.add_argument(
        '--validate',
        action='store_true',
        default=False,
        help='Валидировать найденные URL через HTTP запрос'
    )
    
    parser.add_argument(
        '--delay', '-d',
        type=float,
        default=0.5,
        help='Задержка между запросами в секундах (по умолчанию: 0.5)'
    )
    
    args = parser.parse_args()
    
    process_with_progress_tracking(
        input_file=args.input,
        output_file=args.output,
        model=args.model,
        validate_urls=args.validate,
        delay=args.delay
    )


if __name__ == "__main__":
    main()
