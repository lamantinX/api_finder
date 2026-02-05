"""
Создание разнообразного семпла из 50 методов для тестирования
"""

import json
import random
from collections import defaultdict

def create_diverse_sample(input_file: str, output_file: str, target_count: int = 50):
    """Создает разнообразный семпл методов из разных сервисов"""
    
    # Загружаем все методы
    with open(input_file, 'r', encoding='utf-8') as f:
        all_methods = json.load(f)
    
    print(f"📋 Загружено {len(all_methods)} методов")
    
    # Группируем по сервисам
    methods_by_service = defaultdict(list)
    for method in all_methods:
        service = method.get('name', '')
        if service:
            methods_by_service[service].append(method)
    
    services = list(methods_by_service.keys())
    print(f"🏢 Найдено {len(services)} сервисов: {services}")
    
    # Создаем разнообразный семпл
    sample_methods = []
    methods_per_service = target_count // len(services)  # Базовое количество на сервис
    remainder = target_count % len(services)  # Остаток для распределения
    
    print(f"🎯 Цель: {target_count} методов")
    print(f"📊 Базово по {methods_per_service} методов на сервис")
    
    for i, service in enumerate(services):
        service_methods = methods_by_service[service]
        
        # Добавляем один дополнительный метод для первых remainder сервисов
        count_for_service = methods_per_service + (1 if i < remainder else 0)
        count_for_service = min(count_for_service, len(service_methods))
        
        # Случайно выбираем методы для этого сервиса
        selected = random.sample(service_methods, count_for_service)
        sample_methods.extend(selected)
        
        print(f"  {service}: {count_for_service} методов из {len(service_methods)} доступных")
    
    # Перемешиваем итоговый список
    random.shuffle(sample_methods)
    
    print(f"\n✅ Создан семпл из {len(sample_methods)} методов")
    
    # Показываем статистику по сервисам в семпле
    sample_stats = defaultdict(int)
    for method in sample_methods:
        sample_stats[method['name']] += 1
    
    print(f"\n📊 Статистика семпла:")
    for service, count in sorted(sample_stats.items()):
        print(f"  {service}: {count} методов")
    
    # Сохраняем семпл
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(sample_methods, f, ensure_ascii=False, indent=2)
    
    print(f"\n💾 Семпл сохранен в {output_file}")
    return sample_methods

def main():
    # Устанавливаем seed для воспроизводимости
    random.seed(42)
    
    sample = create_diverse_sample(
        input_file="api_methods.json",
        output_file="sample_50_methods.json",
        target_count=50
    )
    
    # Показываем несколько примеров
    print(f"\n🔍 Примеры методов в семпле:")
    for i, method in enumerate(sample[:5]):
        print(f"  {i+1}. {method['name']}: {method['method']}")

if __name__ == "__main__":
    main()