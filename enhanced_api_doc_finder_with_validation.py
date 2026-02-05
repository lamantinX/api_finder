#!/usr/bin/env python3
"""
Улучшенный поисковик API документации с встроенной валидацией
"""

import json
import sys
import os
from enhanced_api_doc_finder import EnhancedAPIDocFinder
from url_validator import URLValidator
from validate_and_clean import clean_results


class ValidatedAPIDocFinder(EnhancedAPIDocFinder):
    """Расширенная версия поисковика с валидацией результатов"""
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.validator = URLValidator()
        self.validation_enabled = True
        self.auto_clean = True
        self.min_quality_score = 70
    
    def set_validation_options(self, enabled=True, auto_clean=True, min_quality_score=70):
        """Настройка параметров валидации"""
        self.validation_enabled = enabled
        self.auto_clean = auto_clean
        self.min_quality_score = min_quality_score
    
    def validate_results(self, results, show_report=True):
        """Валидирует результаты поиска"""
        if not self.validation_enabled or not results:
            return results, None
        
        # Создаем временный файл для валидации
        temp_file = 'temp_validation_results.json'
        try:
            with open(temp_file, 'w', encoding='utf-8') as f:
                json.dump(results, f, ensure_ascii=False, indent=2)
            
            # Сбрасываем состояние валидатора
            self.validator.issues = []
            self.validator.stats = {
                'total_urls': 0,
                'short_urls': 0,
                'domain_only_urls': 0,
                'duplicate_urls': 0,
                'lazy_links': 0
            }
            
            report = self.validator.validate_file(temp_file)
            
            if show_report:
                print("\n" + "="*60)
                print("ВАЛИДАЦИЯ РЕЗУЛЬТАТОВ")
                print("="*60)
                print(f"Качество: {report['quality_score']}/100 ({report['quality_grade']})")
                print(f"Всего проблем: {report['total_issues']}")
                
                # Показываем критичные проблемы
                lazy_links = report['issues_by_type'].get('lazy_link', [])
                if lazy_links:
                    print(f"🚨 Ленивых ссылок: {len(lazy_links)}")
                    for issue in lazy_links[:3]:
                        print(f"  • {issue['url']} ({issue['count']} методов)")
                
                domain_only = report['issues_by_type'].get('domain_only', [])
                if domain_only:
                    print(f"⚠️  URL только на домен: {len(domain_only)}")
            
            return results, report
            
        finally:
            # Удаляем временный файл
            try:
                os.remove(temp_file)
            except:
                pass
    
    def clean_results_if_needed(self, results, report):
        """Очищает результаты если качество низкое"""
        if not self.auto_clean or not report:
            return results
        
        if report['quality_score'] < self.min_quality_score:
            print(f"\n🧹 Качество {report['quality_score']}/100 ниже порога {self.min_quality_score}")
            print("Автоматическая очистка результатов...")
            
            cleaned_results = clean_results(
                results,
                remove_lazy_links=True,
                remove_domain_only=True
            )
            
            return cleaned_results
        
        return results
    
    def search_api_docs(self, api_methods, max_concurrent=5, delay_between_requests=1):
        """Поиск с валидацией"""
        print("Запуск поиска API документации с валидацией...")
        
        # Основной поиск
        results = super().search_api_docs(api_methods, max_concurrent, delay_between_requests)
        
        if not results:
            return results
        
        # Валидация
        results, report = self.validate_results(results)
        
        # Автоочистка если нужно
        if report:
            results = self.clean_results_if_needed(results, report)
            
            # Повторная валидация после очистки
            if self.auto_clean and report['quality_score'] < self.min_quality_score:
                print("\n📊 Валидация после очистки:")
                results, final_report = self.validate_results(results, show_report=False)
                if final_report:
                    print(f"Финальное качество: {final_report['quality_score']}/100")
        
        return results


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description='Поиск API документации с валидацией')
    parser.add_argument('input_file', help='JSON файл с методами API')
    parser.add_argument('output_file', help='Файл для сохранения результатов')
    parser.add_argument('--max-concurrent', type=int, default=5, 
                       help='Максимальное количество одновременных запросов')
    parser.add_argument('--delay', type=float, default=1.0,
                       help='Задержка между запросами в секундах')
    parser.add_argument('--no-validation', action='store_true',
                       help='Отключить валидацию')
    parser.add_argument('--no-auto-clean', action='store_true',
                       help='Отключить автоочистку')
    parser.add_argument('--min-quality', type=int, default=70,
                       help='Минимальный балл качества для автоочистки')
    parser.add_argument('--validation-report', 
                       help='Файл для сохранения отчета валидации')
    
    args = parser.parse_args()
    
    # Загружаем методы API
    try:
        with open(args.input_file, 'r', encoding='utf-8') as f:
            api_methods = json.load(f)
    except Exception as e:
        print(f"Ошибка чтения файла {args.input_file}: {e}")
        sys.exit(1)
    
    # Создаем поисковик
    finder = ValidatedAPIDocFinder()
    finder.set_validation_options(
        enabled=not args.no_validation,
        auto_clean=not args.no_auto_clean,
        min_quality_score=args.min_quality
    )
    
    # Запускаем поиск
    results = finder.search_api_docs(
        api_methods,
        max_concurrent=args.max_concurrent,
        delay_between_requests=args.delay
    )
    
    # Сохраняем результаты
    if results:
        try:
            with open(args.output_file, 'w', encoding='utf-8') as f:
                json.dump(results, f, ensure_ascii=False, indent=2)
            print(f"\n✅ Результаты сохранены в {args.output_file}")
            print(f"Найдено документаций: {len(results)}")
        except Exception as e:
            print(f"Ошибка сохранения: {e}")
            sys.exit(1)
    else:
        print("❌ Результаты не найдены")
        sys.exit(1)


if __name__ == '__main__':
    main()