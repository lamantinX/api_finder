import os
import serpapi

client = serpapi.Client(api_key="dc2bf39c68168f9a35abdac1b265db678d4e97537344e7dee9848c46e7b43b72")
results = client.search({
    'engine': 'google_ai_mode',
    'q': 'I need the link to the page with documentation for this exact method API: amocrm - get contacts. You should to return only link for this exact page as the answer or just tell "No", if you dont have link.'
})

print("Результат:")
print(results)
print("\nОтвет:")
print(results.get('answer', 'Нет ответа'))