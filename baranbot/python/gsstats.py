import json
from collections import Counter, defaultdict
from datetime import datetime, timezone

import pywikibot
import toolforge

site = pywikibot.Site('meta', 'meta')
base = 'User:Max/GlobalSysopStats'
labels = {
    'delete': 'Deletions',
    'block': 'Blocks',
    'protect': 'Protections',
    'merge': 'Page history merges',
    'import': 'Imports',
    'abusefilter': 'AbuseFilter',
}
settings = json.loads(pywikibot.Page(site, f'{base}/config.json').text)['users']

wikiset = site.simple_request(
    action='query', list='wikisets', wsfrom='Opted-out of global sysop wikis', wsprop='wikisincluded',
).submit()['query']['wikisets'][0]
gs_wikis = set(wikiset['wikisincluded'].values())

with toolforge.connect('meta') as db, db.cursor() as cursor:
    cursor.execute('SELECT dbname, is_closed FROM wiki ORDER BY dbname')
    wikis = [(name.decode() if isinstance(name, bytes) else name, closed) for name, closed in cursor.fetchall()]

groups = {'global-sysop': [], 'steward': []}
with toolforge.connect('centralauth') as db, db.cursor() as cursor:
    cursor.execute("""
        SELECT gu_name, gug_group
        FROM global_user_groups
        JOIN globaluser ON gu_id = gug_user
        WHERE gug_group IN ('steward', 'global-sysop')
        AND (gug_expiry IS NULL OR gug_expiry > DATE_FORMAT(UTC_TIMESTAMP(), '%Y%m%d%H%i%s'))
        ORDER BY gu_name
    """)
    for user, group in cursor.fetchall():
        groups[group.decode()].append(user.decode())
users = sorted({*groups['global-sysop'], *groups['steward']})

# only count from the day someone first got a global group
since = []
for user in users:
    granted = settings.get(user, {}).get('first_global_group_granted') or '0'
    since += [user, ''.join(filter(str.isdigit, granted))]

query = f"""
    SELECT actor_name, LEFT(log_timestamp, 6), log_type, COUNT(*)
    FROM actor_logging
    JOIN logging_userindex ON log_actor = actor_id
    WHERE actor_name IN %s AND log_type IN %s
    AND ({' OR '.join(['(actor_name = %s AND log_timestamp >= %s)'] * len(users))})
    GROUP BY actor_name, LEFT(log_timestamp, 6), log_type
"""
closed_query = """
    SELECT actor_name, COUNT(*)
    FROM actor_logging
    JOIN logging_userindex ON log_actor = actor_id
    WHERE actor_name IN %s AND log_type IN %s
    GROUP BY actor_name
"""

totals, closed_totals = Counter(), Counter()
months, actions, projects = defaultdict(Counter), defaultdict(Counter), defaultdict(lambda: defaultdict(Counter))
for wiki, closed in wikis:
    if not closed and wiki not in gs_wikis:
        continue
    with toolforge.connect(wiki) as db, db.cursor() as cursor:
        cursor.execute(closed_query if closed else query, (users, list(labels), *([] if closed else since)))
        rows = cursor.fetchall()
    for user, *row in rows:
        user = user.decode()
        # local admins there don't need the global rights
        if wiki in settings.get(user, {}).get('local_sysop_wikis', []):
            continue
        if closed:
            closed_totals[user] += row[0]
            continue
        month, kind, count = row
        totals[user] += count
        months[user][month.decode()] += count
        actions[user][kind.decode()] += count
        projects[user][wiki][kind.decode()] += count

updated = f"''Data as of {datetime.now(timezone.utc):%H:%M, %d %B %Y (UTC)}''\n\n"
table = '{| class="wikitable sortable"\n'

text = (
    '* These data are count of admin actions made by stewards and global sysops on GS wikis.\n'
    '* Wikis where a user currently has sysop rights are not counted towards these counts.\n'
    '* Actions on GS wikis that are currently locked are listed separately below.\n'
    f"* Monthly subpages don't include actions from locked GS wikis.\n\n{updated}"
)
for heading, column, group in (('Global sysops', 'GS', 'global-sysop'), ('Stewards', 'Steward', 'steward')):
    text += f'== {heading} ==\n{table}|-\n! No. !! {column} !! Count\n'
    ranked = sorted((user for user in groups[group] if totals[user]), key=totals.get, reverse=True)
    for number, user in enumerate(ranked, 1):
        text += f'|-\n| {number} || [[{base}/{user}|{user}]] || {totals[user]}\n'
    text += '|}\n\n'
text += f'== Actions on GS wikis that are currently locked ==\n{table}|-\n! No. !! User !! Count\n'
for number, (user, count) in enumerate(closed_totals.most_common(), 1):
    text += f'|-\n| {number} || {user} || {count}\n'
text += '|}'

page = pywikibot.Page(site, base)
page.text = text
page.save('Update statistics (bot)')

for user in users:
    text = f'{updated}{table}|+ {user}\n|-\n! Year !! Month !! Count\n'
    for month, count in sorted(months[user].items()):
        text += f'|-\n| {month[:4]} || {datetime.strptime(month, "%Y%m"):%b} || {count}\n'

    text += f'|}}\n\n{table}|+ {user}\n|-\n! Action !! Count\n'
    for kind, count in actions[user].most_common():
        text += f'|-\n| {labels[kind]} || {count}\n'
    text += f'|-\n! Total !! {totals[user]}\n'

    text += f'|}}\n\n{table}|+ {user}\n|-\n! Project !! Action !! Count\n'
    for wiki, counts in sorted(projects[user].items(), key=lambda project: project[1].total(), reverse=True):
        rowspan = f'rowspan="{len(counts)}" | {wiki}\n| ' if len(counts) > 1 else f'{wiki} || '
        text += f'|-\n| {rowspan}' + '|-\n| '.join(
            f'{labels[kind]} || {count}\n' for kind, count in counts.most_common()
        )
    text += '|}'

    page = pywikibot.Page(site, f'{base}/{user}')
    page.text = text
    page.save('Update statistics (bot)')
