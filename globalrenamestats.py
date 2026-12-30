from datetime import datetime, timezone

import pywikibot
import toolforge

site = pywikibot.Site('meta', 'meta')

query = """
    SELECT actor_name, ug_group AS role, COUNT(log_id) AS renames, MAX(log_timestamp) AS last_rename
    FROM user_groups
    JOIN actor_user ON actor_user = ug_user
    LEFT JOIN logging_userindex ON log_actor = actor_id AND log_type = 'renameuser'
    WHERE ug_group IN ('global-renamer', 'steward', 'bot')
    GROUP BY actor_name, ug_group
    HAVING renames > 0 OR role = 'global-renamer'
    UNION ALL
    SELECT actor_name, 'service account', COUNT(log_id), MAX(log_timestamp)
    FROM actor_user
    LEFT JOIN logging_userindex ON log_actor = actor_id AND log_type = 'renameuser'
    WHERE actor_name = 'AccountVanishRequests'
    GROUP BY actor_name
    ORDER BY last_rename DESC
"""

with toolforge.connect('metawiki') as db, db.cursor() as cursor:
    cursor.execute(query)
    rows = cursor.fetchall()

text = (
    f'Data as of {datetime.now(timezone.utc):%H:%M, %d %B %Y (UTC)}\n{{| class="wikitable sortable"\n|-\n'
    '! class="sortable" | Renamer !! Number of actions !! Last action !! Role\n'
)
for name, role, renames, last in rows:
    name = name.decode()
    when = f'{datetime.strptime(last.decode(), "%Y%m%d%H%M%S"):%b %d, %Y %I:%M %p}' if last else 'No data available'
    text += f'|-\n| [[User:{name}|{name}]]\n| {renames}\n| {when}\n| {role.decode()}\n'
text += '|}'

page = pywikibot.Page(site, 'Global renamers/Stats')
page.text = text
page.save('Global renamers stats (bot)', minor=True, bot=True)
