import json
from datetime import datetime

import pywikibot
import requests

site = pywikibot.Site('commons', 'commons')
charts = [
    ('NPP', 'Unreviewed Articles', 'unreviewed_articles', 'article', 'unreviewedArticles&period=365'),
    ('AfC', 'Unreviewed Drafts', 'afc_drafts', 'draft', 'unreviewedDrafts'),
]

for name, title, field, kind, query in charts:
    url = f'https://npptech.toolforge.org/npp/data.php?type={query}'
    response = requests.get(url, timeout=60)
    response.raise_for_status()

    data_page = pywikibot.Page(site, f'Data:{name}.tab')
    data_page.text = json.dumps({
        'license': 'CC0-1.0',
        'description': {'en': title},
        'sources': url,
        'schema': {
            'fields': [
                {'name': 'date', 'type': 'string', 'title': {'en': 'Date'}},
                {'name': field, 'type': 'number', 'title': {'en': title}},
            ]
        },
        'data': [[item['x'], item['y']] for item in response.json()],
    }, ensure_ascii=False, indent=4)
    data_page.save(f'Update {name} unreviewed {kind} data (bot)')

    chart_page = pywikibot.Page(site, f'Data:{name}.chart')
    chart_page.text = json.dumps({
        'license': 'CC0-1.0',
        'version': 1,
        'type': 'line',
        'title': {'en': title},
        'subtitle': {'en': f'Statistics as of {datetime.now():%B %-d, %Y}'},
        'source': f'{name}.tab',
    }, ensure_ascii=False, indent=4)
    chart_page.save(f'Update {name} chart date (bot)')
