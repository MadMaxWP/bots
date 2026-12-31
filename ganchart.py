import json
import re
import sys
from datetime import date, datetime, timedelta, timezone

import pywikibot

enwiki = pywikibot.Site('en', 'wikipedia')
commons = pywikibot.Site('commons', 'commons')
report = 'Wikipedia:Good article nominations/Report'
today = datetime.now(timezone.utc)
start = today - timedelta(days=183)

# the archive has one year, older ones are moved to a page of their own some time after new year
titles = [f'{report}/Backlog archive/{start.year}', f'{report}/Backlog archive', report]
data_page = pywikibot.Page(commons, 'Data:GAN.tab')
# start with what the chart has, so no day is lost while the archive is being moved
backlog = {date.fromisoformat(day): numbers for day, *numbers in json.loads(data_page.text or '{"data": []}')['data']}
for title in titles:
    lines = re.findall(
        r'\d\d:\d\d, (\d+ \w+ \d{4}) \(UTC\) &ndash; (\d+) nominations outstanding; (\d+) not reviewed',
        pywikibot.Page(enwiki, title).text,
    )
    for day, outstanding, waiting in lines:
        backlog[datetime.strptime(day, '%d %B %Y').date()] = [int(outstanding), int(waiting)]
# the last page is the report, it always has the last ten days
if not lines:
    sys.exit('no numbers in the backlog report, its format may have changed')

data_page.text = json.dumps({
    'license': 'CC0-1.0',
    'description': {'en': 'Good article nominations backlog'},
    'sources': f'[[:en:{report}#Backlog report]] and [[:en:{report}/Backlog archive]]',
    'schema': {
        'fields': [
            {'name': 'date', 'type': 'string', 'title': {'en': 'Date'}},
            {'name': 'outstanding', 'type': 'number', 'title': {'en': 'Nominations outstanding'}},
            {'name': 'not_reviewed', 'type': 'number', 'title': {'en': 'Not reviewed'}},
        ]
    },
    'data': [[str(day), *numbers] for day, numbers in sorted(backlog.items()) if day >= start.date()],
}, ensure_ascii=False, indent=4)
data_page.save('Update GAN backlog data ([[Commons:Bots/Requests/DreamRimmer bot 4|bot]])')

# the chart page only needs the new date
chart_page = pywikibot.Page(commons, 'Data:GAN.chart')
chart_page.text = json.dumps({
    'license': 'CC0-1.0',
    'version': 1,
    'type': 'line',
    'title': {'en': 'Good article nominations backlog'},
    'subtitle': {'en': f'Statistics as of {max(backlog):%B %-d, %Y}'},
    'source': 'GAN.tab',
}, ensure_ascii=False, indent=4)
chart_page.save('Update GAN chart date ([[Commons:Bots/Requests/DreamRimmer bot 4|bot]])')
