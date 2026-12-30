import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pymysql
import pywikibot
import toolforge

site = pywikibot.Site('meta', 'meta')
prefixes = {
    wiki['dbname']: wiki['prefix']
    for wiki in json.loads(Path(os.environ['TOOL_DATA_DIR'], 'wikidata_prefixes.json').read_text())
}

wikiset = site.simple_request(
    action='query', list='wikisets', wsfrom='Opted-out of global sysop wikis', wsprop='wikisincluded',
).submit()['query']['wikisets'][0]

with toolforge.connect('meta') as db, db.cursor() as cursor:
    cursor.execute(
        'SELECT dbname FROM wiki WHERE is_closed = 0 AND dbname IN %s', (list(wikiset['wikisincluded'].values()),),
    )
    wikis = [row[0].decode() if isinstance(row[0], bytes) else row[0] for row in cursor.fetchall()]

query = """
    SELECT REPLACE(log_title, '_', ' '), COUNT(DISTINCT log_timestamp) AS deletions, MAX(log_timestamp) AS last
    FROM logging
    JOIN recentchanges ON rc_title = log_title AND rc_namespace = log_namespace
    LEFT JOIN protected_titles ON pt_title = log_title AND pt_namespace = log_namespace
    WHERE log_type = 'delete' AND log_action = 'delete' AND log_namespace = 0
    AND log_timestamp > DATE_FORMAT(NOW() - INTERVAL 30 DAY, '%Y%m%d%H%i%s')
    AND rc_timestamp > DATE_FORMAT(NOW() - INTERVAL 30 DAY, '%Y%m%d%H%i%s')
    AND pt_title IS NULL
    GROUP BY log_title
    HAVING deletions >= 3 AND last > DATE_FORMAT(NOW() - INTERVAL 72 HOUR, '%Y%m%d%H%i%s')
    ORDER BY deletions DESC
"""

text = (
    'These pages were repeatedly created in the last one month and may require creation protection to prevent '
    'repeated abuse. This data only includes repeatedly created pages that were last deleted within the last '
    '72 hours. Review the table below for details.\n\n'
    f"''Last updated {datetime.now(timezone.utc):%H:%M, %d %B %Y (UTC)}''\n\n"
    '== Repeatedly created pages ==\n\n{| class="wikitable sortable"\n! Page !! Deletion count !! Last deletion\n'
)
for wiki in wikis:
    if wiki == 'viwiki':
        continue
    try:
        with toolforge.connect(wiki) as db, db.cursor() as cursor:
            cursor.execute(query)
            rows = cursor.fetchall()
    except pymysql.MySQLError as error:
        print(wiki, error)
        continue
    if rows:
        text += f"|-\n! colspan=3 style='background:#ddd;' | {wiki}\n"
    for title, count, last in rows:
        title = title.decode()
        link = f'[[:{prefixes[wiki]}:{title}|{title}]]' if prefixes.get(wiki) else title
        deleted = datetime.strptime(last.decode(), '%Y%m%d%H%M%S')
        text += f"|-\n| {link} || style='text-align:center;' | {count} || {deleted:%d&nbsp;%B&nbsp;%Y&nbsp;%H:%M:%S}\n"
text += '|}'

page = pywikibot.Page(site, 'Global sysops/Repeatedly created pages')
page.text = text
page.save('Update data (bot)', minor=False)
