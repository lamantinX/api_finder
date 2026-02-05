"""
SerpAPI Doc Root Finder
Скрипт для поиска корня документации API через SerpAPI Google AI mode

Особенности:
- Использует SerpAPI для поиска через Google
- Фокусируется только на поиске корня документации
- Отслеживание прогресса
- Валидация найденных URL
- Кэширование результатов
"""
import os
import json
import time
import argparse
import re
from urllib.parse import urlparse, urljoin
import httpx
from dotenv import load_dotenv
import serpapi

# Загружаем переменные окружения
load_dotenv()

SERPAPI_KEY = os.getenv("SERPAPI_KEY")
if not SERPAPI_KEY:
    raise ValueError("SERPAPI_KEY не найден в .env файле")

# Кэш доменов
DOMAIN_CACHE = {}

# Паттерны для определения документации API
DOC_PATTERNS = [
    r'developer\..*\.com',
    r'docs\..*\.com',
    r'api\..*\.com',
    r'.*\.com/docs',
    r'.*\.com/api',
    r'.*\.com/developer',
    r'.*\.com/reference',
    r'apidoc\..*',
    r'.*\.github\.io',
    r'.*\.readme\.io'
]

# Исключения (домены, которые не являются документацией)
EXCLUDE_PATTERNS = [
    r'github\.com/(?!.*\.github\.io)',
    r'stackoverflow\.com',
    r'reddit\.com',
    r'youtube\.com',
    r'twitter\.com',
    r'facebook\.com',
    r'linkedin\.com',
    r'medium\.com',
    r'blog\..*',
    r'news\..*',
    r'support\..*'
]


def validate_url(url, timeout=5):
    """Проверяет доступность URL"""
    if not url:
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


def is_documentation_url(url):
    """Проверяет, является ли URL документацией API"""
    url_lower = url.lower()
    
    # Специальные случаи для известных доменов документации
    if 'docs.github.com' in url_lower:
        return True
    
    # Проверяем исключения
    for pattern in EXCLUDE_PATTERNS:
        if re.search(pattern, url_lower):
            return False
    
    # Проверяем паттерны документации
    for pattern in DOC_PATTERNS:
        if re.search(pattern, url_lower):
            return True
    
    # Дополнительные проверки по ключевым словам в URL
    doc_keywords = ['api', 'docs', 'documentation', 'developer', 'reference', 'guide']
    for keyword in doc_keywords:
        if keyword in url_lower:
            return True
    
    return False


def extract_root_domain(url):
    """Извлекает корневой домен из URL"""
    try:
        parsed = urlparse(url)
        if parsed.netloc:
            # Для поддоменов типа docs.example.com возвращаем полный поддомен
            return parsed.netloc
        return None
    except Exception:
        return None


def search_api_documentation_root(platform_name, num_results=10):
    """Ищет корень документации API через SerpAPI"""
    cache_key = platform_name.lower().strip()
    if cache_key in DOMAIN_CACHE:
        return DOMAIN_CACHE[cache_key]
    
    # Создаем несколько поисковых запросов
    queries = [
        f"{platform_name} API documentation",
        f"{platform_name} developer documentation",
        f"{platform_name} API reference",
        f"{platform_name} API docs",
        f"site:docs.{platform_name.lower().replace(' ', '')}.com",
        f"site:developer.{platform_name.lower().replace(' ', '')}.com",
        f"site:api.{platform_name.lower().replace(' ', '')}.com"
    ]
    
    all_results = []
    client = serpapi.Client(api_key=SERPAPI_KEY)
    
    for query in queries:
        try:
            print(f"  [*] Поиск: {query}")
            
            params = {
                "engine": "google",
                "q": query,
                "num": num_results,
                "gl": "us",
                "hl": "en"
            }
            
            results = client.search(params)
            
            if "organic_results" in results:
                for result in results["organic_results"]:
                    link = result.get("link", "")
                    title = result.get("title", "")
                    snippet = result.get("snippet", "")
                    
                    if link and is_documentation_url(link):
                        all_results.append({
                            "url": link,
                            "title": title,
                            "snippet": snippet,
                            "query": query
                        })
            
            # Задержка между запросами
            time.sleep(0.5)
            
        except KeyboardInterrupt:
            print(f"  [!] Прервано пользователем")
            break
        except Exception as e:
            print(f"  [!] Ошибка в запросе '{query}': {e}")
            continue
    
    if not all_results:
        return None
    
    # Группируем по доменам и выбираем лучший
    domain_scores = {}
    
    for result in all_results:
        domain = extract_root_domain(result["url"])
        if not domain:
            continue
        
        if domain not in domain_scores:
            domain_scores[domain] = {
                "score": 0,
                "urls": [],
                "titles": [],
                "snippets": []
            }
        
        # Подсчет очков
        score = 1
        
        # Бонус за ключевые слова в домене
        domain_lower = domain.lower()
        if any(keyword in domain_lower for keyword in ['docs', 'developer', 'api']):
            score += 5
        
        # Бонус за ключевые слова в заголовке
        title_lower = result["title"].lower()
        if any(keyword in title_lower for keyword in ['api', 'documentation', 'developer', 'reference']):
            score += 3
        
        # Бонус за официальность
        if platform_name.lower().replace(' ', '') in domain_lower:
            score += 10
        
        domain_scores[domain]["score"] += score
        domain_scores[domain]["urls"].append(result["url"])
        domain_scores[domain]["titles"].append(result["title"])
        domain_scores[domain]["snippets"].append(result["snippet"])
    
    # Выбираем домен с наивысшим счетом
    best_domain = max(domain_scores.items(), key=lambda x: x[1]["score"])
    
    result = {
        "domain": best_domain[0],
        "score": best_domain[1]["score"],
        "sample_urls": best_domain[1]["urls"][:3],
        "sample_titles": best_domain[1]["titles"][:3]
    }
    
    DOMAIN_CACHE[cache_key] = result
    return result


def parse_platform_name(name):
    """Извлекает название платформы из строки 'Platform API - Method name'"""
    if ' - ' in name:
        platform_part = name.split(' - ', 1)[0].strip()
        # Убираем ' API' в конце если есть
        if platform_part.endswith(' API'):
            platform_part = platform_part[:-4].strip()
        return platform_part
    return name.strip()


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


def process_platforms_with_progress(input_file, output_file, validate_urls=False, delay=1.0):
    """
    Обрабатывает платформы с отслеживанием прогресса
    
    Args:
        input_file: Путь к входному JSON файлу
        output_file: Путь к файлу результатов
        validate_urls: Валидировать найденные URL
        delay: Задержка между запросами (секунды)
    """
    print(f"[*] Загрузка входных данных из: {input_file}")
    input_data = load_json_file(input_file)
    
    if not input_data:
        print("[!] Входной файл пуст или не найден")
        return
    
    print(f"[*] Загружено записей: {len(input_data)}")
    
    # Извлекаем уникальные платформы
    platforms = set()
    for item in input_data:
        name = item.get('name', '')
        if name:
            platform = parse_platform_name(name)
            if platform:
                platforms.add(platform)
    
    platforms = sorted(list(platforms))
    print(f"[*] Найдено уникальных платформ: {len(platforms)}")
    
    # Загружаем существующие результаты
    print(f"[*] Загрузка файла результатов из: {output_file}")
    results_data = load_json_file(output_file)
    
    # Создаем индекс обработанных платформ
    processed_platforms = {item.get('platform'): item for item in results_data}
    print(f"[*] Уже обработано платформ: {len(processed_platforms)}")
    
    # Определяем что нужно обработать
    to_process = [p for p in platforms if p not in processed_platforms]
    print(f"[*] Осталось обработать: {len(to_process)}")
    
    if not to_process:
        print("[✓] Все платформы уже обработаны!")
        return
    
    print(f"[*] Валидация URL: {'включена' if validate_urls else 'отключена'}")
    print(f"[*] Задержка между запросами: {delay}с")
    print("="*80)
    
    successful = 0
    failed = 0
    
    for i, platform in enumerate(to_process, 1):
        print(f"\n[{i}/{len(to_process)}] {platform}")
        
        try:
            # Ищем корень документации
            doc_result = search_api_documentation_root(platform)
            
            if doc_result:
                domain = doc_result["domain"]
                print(f"  [✓] Найден домен: {domain}")
                print(f"  [*] Счет: {doc_result['score']}")
                
                # Валидация домена
                domain_valid = None
                if validate_urls:
                    test_url = f"https://{domain}"
                    is_valid, status_code, final_url = validate_url(test_url)
                    domain_valid = is_valid
                    print(f"  [*] Валидация: {'✓' if is_valid else '✗'} ({status_code})")
                
                result = {
                    'platform': platform,
                    'documentation_domain': domain,
                    'score': doc_result['score'],
                    'sample_urls': doc_result['sample_urls'],
                    'sample_titles': doc_result['sample_titles'],
                    'domain_valid': domain_valid,
                    'error': None
                }
                
                successful += 1
            else:
                print(f"  [✗] Домен не найден")
                result = {
                    'platform': platform,
                    'documentation_domain': None,
                    'score': 0,
                    'sample_urls': [],
                    'sample_titles': [],
                    'domain_valid': None,
                    'error': 'Домен документации не найден'
                }
                failed += 1
            
            results_data.append(result)
            
            # Сразу сохраняем в файл
            if save_json_file(output_file, results_data):
                print(f"  [✓] Прогресс сохранен ({len(results_data)} записей)")
            else:
                print(f"  [!] Ошибка сохранения прогресса")
            
        except Exception as e:
            print(f"  [!] Ошибка обработки: {e}")
            result = {
                'platform': platform,
                'documentation_domain': None,
                'score': 0,
                'sample_urls': [],
                'sample_titles': [],
                'domain_valid': None,
                'error': str(e)
            }
            results_data.append(result)
            save_json_file(output_file, results_data)
            failed += 1
        
        # Задержка между запросами
        if i < len(to_process):
            time.sleep(delay)
    
    # Итоговая статистика
    print("\n" + "="*80)
    print("ИТОГОВАЯ СТАТИСТИКА")
    print("="*80)
    print(f"Всего уникальных платформ: {len(platforms)}")
    print(f"Обработано в этом запуске: {len(to_process)}")
    print(f"Успешно найдено: {successful}")
    print(f"Не найдено: {failed}")
    print(f"Всего в файле результатов: {len(results_data)}")
    print("="*80)
    print(f"\n[✓] Результаты сохранены в: {output_file}")


def main():
    parser = argparse.ArgumentParser(
        description='SerpAPI Doc Root Finder - поиск корня документации API',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Примеры использования:

  # Базовый запуск:
  python serpapi_doc_root_finder.py --input api_methods.json --output doc_roots.json
  
  # С валидацией URL:
  python serpapi_doc_root_finder.py --input api_methods.json --output doc_roots.json --validate
  
  # С увеличенной задержкой:
  python serpapi_doc_root_finder.py --input api_methods.json --output doc_roots.json --delay 2.0

Особенности:
- Извлекает уникальные платформы из входного файла
- Ищет корень документации для каждой платформы
- Автоматически пропускает уже обработанные платформы
- Сохраняет прогресс после каждой записи
- Можно безопасно прерывать и перезапускать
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
        help='Путь к файлу результатов (корни документации будут сохраняться сюда)'
    )
    
    parser.add_argument(
        '--validate',
        action='store_true',
        default=False,
        help='Валидировать найденные домены через HTTP запрос'
    )
    
    parser.add_argument(
        '--delay', '-d',
        type=float,
        default=1.0,
        help='Задержка между запросами в секундах (по умолчанию: 1.0)'
    )
    
    args = parser.parse_args()
    
    process_platforms_with_progress(
        input_file=args.input,
        output_file=args.output,
        validate_urls=args.validate,
        delay=args.delay
    )


if __name__ == "__main__":
    main()