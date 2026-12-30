import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

import pymysql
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
settings_page = 'User:DreamRimmer bot/GlobalSysopStats/user-config.json'
people = json.loads(pywikibot.Page(site, settings_page).text)['users']
groups = {
    group: [user for user, data in people.items() if group in data['global_groups']]
    for group in ('global-sysop', 'steward')
}
users = list(dict.fromkeys(groups['global-sysop'] + groups['steward']))

with toolforge.connect('centralauth') as db, db.cursor() as cursor:
    cursor.execute('SELECT ws_wikis FROM wikiset WHERE ws_id = 7')
    opted_out = cursor.fetchone()[0].decode().split(',')

with toolforge.connect('meta') as db, db.cursor() as cursor:
    cursor.execute('SELECT dbname, is_closed FROM wiki WHERE dbname NOT IN %s ORDER BY dbname', (opted_out,))
    wikis = [(name.decode() if isinstance(name, bytes) else name, closed) for name, closed in cursor.fetchall()]

totals, closed_totals = Counter(), Counter()
months, actions, projects = defaultdict(Counter), defaultdict(Counter), defaultdict(lambda: defaultdict(Counter))
for wiki, closed in wikis:
    # only the time with global rights, without the time as a local admin there
    conditions, values = [], []
    for user in users:
        values.append(user)
        spans = []
        for history in (
            [span for spans in people[user]['global_group_history'].values() for span in spans],
            people[user]['local_sysop_wikis'].get(wiki, []),
        ):
            spans.append(' OR '.join(['(log_timestamp >= %s AND log_timestamp < %s)'] * len(history)) or 'FALSE')
            for span in history:
                values += [re.sub(r'\D', '', span['from']), re.sub(r'\D', '', span['to']) or '9']
        conditions.append(f'(actor_name = %s AND ({spans[0]}) AND NOT ({spans[1]}))')

    try:
        with toolforge.connect(wiki) as db, db.cursor() as cursor:
            cursor.execute(f"""
                SELECT actor_name, LEFT(log_timestamp, 6), log_type, COUNT(*)
                FROM actor_logging
                JOIN logging_userindex ON log_actor = actor_id
                WHERE actor_name IN %s AND log_type IN %s AND log_timestamp >= '2010'
                AND ({' OR '.join(conditions)})
                GROUP BY actor_name, LEFT(log_timestamp, 6), log_type
            """, (users, list(labels), *values))
            rows = cursor.fetchall()
    except pymysql.MySQLError as error:
        # no such database, everything else is a real problem
        if error.args[0] in (1044, 1049, 1146):
            continue
        raise

    for user, month, kind, count in rows:
        user, month, kind = user.decode(), month.decode(), kind.decode()
        if closed:
            closed_totals[user] += count
            continue
        totals[user] += count
        months[user][month] += count
        actions[user][kind] += count
        projects[user][wiki][kind] += count

updated = f"''Data as of {datetime.now(timezone.utc):%H:%M, %d %B %Y (UTC)}''\n\n"
table = '{| class="wikitable sortable"\n'

text = (
    '* These data are count of admin actions made by stewards and global sysops on GS wikis.\n'
    '* Wikis where a user had sysop rights at the time of the action are not counted towards these counts.\n'
    '* Actions on GS wikis that are currently locked/closed are listed separately below.\n'
    "* Monthly subpages don't include actions from locked/closed GS wikis.\n"
    f'* [[{settings_page}|user-config.json]] contains the global and local rights history used for these counts.'
    f'\n\n{updated}'
)
for heading, column, group in (('Global sysops', 'GS', 'global-sysop'), ('Stewards', 'Steward', 'steward')):
    text += f'== {heading} ==\n{table}|-\n! No. !! {column} !! Count\n'
    ranked = sorted((user for user in groups[group] if totals[user]), key=totals.get, reverse=True)
    for number, user in enumerate(ranked, 1):
        text += f'|-\n| {number} || [[{base}/{user}|{user}]] || {totals[user]}\n'
    text += '|}\n\n'
text += f'== Actions on GS wikis that are currently locked/closed ==\n{table}|-\n! No. !! User !! Count\n'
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
