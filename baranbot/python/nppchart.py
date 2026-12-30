import json
from datetime import datetime

import pywikibot
import requests

site = pywikibot.Site('commons', 'commons')
url = 'https://npptech.toolforge.org/npp/data.php?type=unreviewedArticles&period=365'
headers = {'User-Agent': 'DreamRimmer bot (https://meta.wikimedia.org/wiki/User:Max)'}

response = requests.get(url, headers=headers, timeout=60)
# stop here if the data is down, so the chart is not emptied
response.raise_for_status()

data_page = pywikibot.Page(site, 'Data:NPP.tab')
data_page.text = json.dumps({
    'license': 'CC0-1.0',
    'description': {'en': 'Unreviewed Articles'},
    'sources': url,
    'schema': {
        'fields': [
            {'name': 'date', 'type': 'string', 'title': {'en': 'Date'}},
            {'name': 'unreviewed_articles', 'type': 'number', 'title': {'en': 'Unreviewed Articles'}},
        ]
    },
    'data': [[item['x'], item['y']] for item in response.json()],
}, ensure_ascii=False, indent=4)
data_page.save('Update NPP unreviewed article data (bot)')

# the chart page only needs the new date
chart_page = pywikibot.Page(site, 'Data:NPP.chart')
chart_page.text = json.dumps({
    'license': 'CC0-1.0',
    'version': 1,
    'type': 'line',
    'title': {'en': 'Unreviewed Articles'},
    'subtitle': {'en': f'Statistics as of {datetime.now():%B %-d, %Y}'},
    'source': 'NPP.tab',
}, ensure_ascii=False, indent=4)
chart_page.save('Update NPP chart date (bot)')
