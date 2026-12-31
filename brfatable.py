import re
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

import mwparserfromhell
import pywikibot
import requests
import wikitextparser
import yaml
from pywikibot import pagegenerators

from common import alert

site = pywikibot.Site('en', 'wikipedia')
now = datetime.now(timezone.utc).replace(tzinfo=None)
prefix = 'Wikipedia:Bots/Requests for approval/'
order = ['DreamRimmer bot', 'DreamRimmer bot II', 'DreamRimmer bot III']
# with the old names
names = {**{name: name for name in order}, 'GalaxyBot': 'DreamRimmer bot II', 'BaranBOT': 'DreamRimmer bot III'}
statuses = {
    'bottrial': 'Trial',
    'botextendedtrial': 'Extended trial',
    'bottrialextended': 'Extended trial',
    'bottrialcomplete': 'Trial complete',
    'trialcomplete': 'Trial complete',
    'botonhold': 'On hold',
    'botapproved': 'Approved',
    'botspeedy': 'Speedily approved',
    'speedilyapproved': 'Speedily approved',
    'botwithdrawn': 'Withdrawn',
    'botexpired': 'Expired',
    'botdenied': 'Denied',
    'botrevoked': 'Revoked',
}
colors = {
    'success': ('Approved', 'Speedily approved', 'Running', 'Active'),
    'progressive': ('Trial complete', 'Completed'),
    'warning': ('Trial', 'Extended trial', 'Withdrawn', 'Expired'),
    'destructive': ('Denied', 'Revoked'),
    'neutral': ('Open', 'On hold', 'Paused', 'Stopped'),
}
color_of = {status: color for color, group in colors.items() for status in group}

response = requests.get(
    'https://raw.githubusercontent.com/MadMaxWP/bots/main/tasks.yaml',
    headers={'User-Agent': 'DreamRimmer bot (https://meta.wikimedia.org/wiki/User:Max)'}, timeout=30,
)
response.raise_for_status()
# brfa and whether a task of it is on, and the switch pages. exempt ones only edit userspace
in_repo, switches, exempt = {}, {}, {}
tools = {'baranbot': 0, 'galaxybots': 1, 'barantask': 2}
for tool, tasks in yaml.safe_load(response.text).items():
    for task_name, task in tasks.items():
        if isinstance(task, dict) and task.get('brfa') == 'exempt':
            exempt[task_name] = tools[tool], task
        elif isinstance(task, dict) and 'brfa' in task:
            title = unquote(task['brfa'].split('/wiki/')[1]).replace('_', ' ')
            in_repo[title] = in_repo.get(title, False) or task['enabled']
            if task['enabled'] and 'switch' in task:
                host, page = re.fullmatch('https://([^/]+)/wiki/(.+)', task['switch']).groups()
                wiki = {'commons.wikimedia.org': 'c:', 'meta.wikimedia.org': 'm:'}.get(host, '')
                switches.setdefault(title, {})[task_name] = f'{wiki}{unquote(page).replace("_", " ")}'

found, moved = {}, {}
for start in ('DreamRimmer bot', 'GalaxyBot', 'BaranBOT'):
    pages = site.allpages(prefix=f'Bots/Requests for approval/{start}', namespace=4)
    for page in pagegenerators.PreloadingGenerator(pages):
        match = re.fullmatch(rf'{prefix}({"|".join(names)})(?: (\d+))?', page.title())
        if not match:
            continue
        if page.isRedirectPage():
            moved[page.title()] = page.getRedirectTarget().title()
        else:
            found[page.title()] = (order.index(names[match[1]]), int(match[2] or 1)), page.text
if not found:
    sys.exit('no brfa found')

# a request is filed when it's in one of the active sections, before that it's a draft
active = ('Current requests for approval', 'Bots in a trial period', 'Bots that have completed the trial period')
sections = [
    section for section in mwparserfromhell.parse(pywikibot.Page(site, prefix[:-1]).text).get_sections(levels=[1])
    if section.filter_headings()[0].title.strip() in active
]
if len(sections) != len(active):
    sys.exit('the sections of WP:BRFA have changed')
listed = set()
for section in sections:
    for template in section.filter_templates():
        if template.name.matches('BRFA') and template.has(1):
            number = template.get(2).value.strip() if template.has(2) else ''
            listed.add(f'{prefix}{template.get(1).value.strip()} {number}'.strip().replace('_', ' '))

tasks_page = pywikibot.Page(site, 'User:DreamRimmer bot/tasks')
text = tasks_page.text
parsed = wikitextparser.parse(text)
if len(parsed.tables) != 1:
    sys.exit('there is no table on the page, or more than one')
table = parsed.tables[0]
rows = table.cells(span=False)
heading = [cell.value.strip() for cell in rows[0]]
if heading != ['#', 'Bot', 'Description', 'Status', 'Period', 'Language', 'Notes']:
    sys.exit('the columns of the table have changed')
if any(len(row) != 7 for row in rows) or not table.string.endswith('\n|}') or table.string.count('\n|-') != len(rows) - 1:
    sys.exit('a row of the table is broken')

row_of, exempt_rows, last_key = {}, [], {}
for number, row in enumerate(rows[1:], 1):
    links = wikitextparser.parse(row[0].value).wikilinks
    title = links[0].title.strip().replace('_', ' ') if links else ''
    title = moved.get(title, title)
    if title in found:
        row_of[title] = row
        last_key[number] = found[title][0]
    elif re.search(r'\|\s*E\s*\]\]', row[0].value):
        exempt_rows.append(row)
        bot = re.search(r'\[\[User:([^|\]]+)', row[1].value)
        if bot and bot[1] in order:
            last_key[number] = len(order) + order.index(bot[1]), 0
    elif title.startswith(prefix):
        print('no such brfa:', title)

changes, new_rows = [], []
for title, (key, source) in sorted(found.items(), key=lambda item: item[1][0]):
    name = title.removeprefix(prefix)
    if title not in row_of and re.search(rf'<!--\s*skip:\s*{re.escape(name)}\s*-->', text):
        continue

    # without struck ones
    code = mwparserfromhell.parse(re.sub(r'<(s|del|strike|nowiki)\b[^>/]*>.*?</\1>', '', source, flags=re.S | re.I))
    templates = [
        (statuses[kind], template) for template in code.filter_templates()
        if (kind := re.sub('[ _]', '', str(template.name)).strip().lower()) in statuses
    ]
    # the result is at the top of a closed one
    closed = '<!-- from Template:Bot Top-->' in source
    status, template = (templates[0 if closed else -1]) if templates else ('Open', None)
    base = status
    if status in ('Trial', 'Extended trial'):
        limits = [
            f'{template.get(limit).value.strip()} {limit}' for limit in ('edits', 'days') if template.has(limit, ignore_empty=True)
        ]
        if template.has('userspace', ignore_empty=True):
            limits.append('userspace')
        if limits:
            status += f' ({(" or " if template.has("first", ignore_empty=True) else ", ").join(limits)})'

    if title not in row_of and not closed and title not in listed:
        continue

    # what the form says, and the comment is better
    details = {}
    for field, label in (
        ('description', 'Function overview:'), ('period', r'Edit period\(s\):'), ('language', r'\[\[Programming language\]\]\(s\):'),
    ):
        match = re.search(rf"'''{label}'''(.*?)(?=\n\s*\n|\n'''|\n=|\Z)", source, re.S)
        details[field] = re.sub(r'<!--.*?-->', '', match[1], flags=re.S) if match else ''
    comment = re.search(r'<!--\s*bot table\s*\n(.*?)-->', source, re.S | re.I)
    given = re.findall(r'^[ \t]*(\w+)[ \t]*:[ \t]*(\S.*?)[ \t]*$', comment[1], re.M) if comment else []
    given = {field.lower(): value for field, value in given}
    details = {field: re.sub(r'\s+', ' ', value).strip() for field, value in {**details, 'notes': '', **given}.items()}
    # a | outside of links and templates breaks the row
    details = {field: re.sub(r'\|(?![^\[\]]*\]\]|[^{}]*\}\})', '{{!}}', value) for field, value in details.items()}
    if re.fullmatch('one[- ]?time', details['period'], re.I):
        details['period'] = 'One-time'

    kill = '/'.join(
        f'[[{page}|Kill{f" {task_name}" if len(switches[title]) > 1 else ""}]]'
        for task_name, page in switches.get(title, {}).items()
    )
    details['notes'] = details['notes'] or kill
    row = row_of.get(title)
    if row and any(re.search(r'<!--\s*manual\s*-->', cell.string) for cell in row):
        continue
    value = row[3].value if row else ''
    current = re.sub('<!--.*?-->', '', value).strip()
    written = re.search(r'<!--\s*auto:\s*(.*?)\s*-->', value)
    # changed by hand after the bot wrote it, or never written by the bot
    by_hand = bool(row) and (not written or written[1] != current)
    plain = re.sub(r' \(.*', '', current)

    approved = base in ('Approved', 'Speedily approved')
    if approved:
        if title in in_repo:
            base = status = 'Running' if in_repo[title] else 'Paused'
        elif details.get('runs'):
            if details['period'].lower() == 'as needed':
                base = status = 'Active'
            else:
                signed = [
                    datetime.strptime(date, '%H:%M, %d %B %Y')
                    for date in re.findall(r'(\d\d:\d\d, \d{1,2} [A-Z][a-z]+ \d{4}) \(UTC\)', source)
                ]
                since = max(signed, default=now)
                if plain == 'Completed' and not by_hand:
                    since = max(since, now - timedelta(days=7))
                # edits link the brfa in the summary
                edit = next((
                    edit for edit in site.usercontribs(
                        user=order[key[0]], end=pywikibot.Timestamp.set_timestamp(since), total=5000,
                        prop=['timestamp', 'comment', 'tags'],
                    )
                    if re.search(rf'\[\[{re.escape(title)}[|\]]', edit.get('comment', '').replace('_', ' '))
                    and 'bot trial' not in edit['tags']
                ), None)
                if edit is None:
                    if plain == 'Completed':
                        base = status = 'Completed'
                elif details['period'] == 'One-time' and now - pywikibot.Timestamp.set_timestamp(edit['timestamp']) > timedelta(days=7):
                    base = status = 'Completed'
                else:
                    base = status = 'Running'
        elif written and not by_hand and plain in ('Running', 'Paused', 'Stopped', 'Completed'):
            # it was in the repo before
            if plain in ('Running', 'Paused'):
                plain = 'Completed' if re.match('one[- ]?time', row[4].value.strip(), re.I) else 'Stopped'
            base = status = plain

    style = f'color: var(--color-base); background: var(--background-color-{color_of[base]}-subtle)'
    shown = f'{status}<!-- auto: {status} -->'
    if row is None:
        cells = [
            f'[[{title}|{key[1]}]]', f'[[User:{order[key[0]]}|{order[key[0]]}]]', details['description'], f'style="{style}" |{shown}',
            details['period'], details['language'], details['notes'],
        ]
        new_row = '\n|-\n' + '\n'.join(f'|{" " if cell[:1] in tuple("-+}") else ""}{cell}' for cell in cells)
        if [len(cells) for cells in wikitextparser.parse('{|' + new_row + '\n|}').tables[0].cells(span=False)] != [7]:
            sys.exit(f'{name} can not be put in the table')
        new_rows.append((key, new_row))
        changes.append(f'{name}: {status}')
        continue

    # a status written by hand stays as long as the request is approved
    if not approved or not by_hand or plain in ('', 'Open', *statuses.values()) or (status == current and title in in_repo):
        if current != status:
            changes.append(f'{name}: {status}')
        if value.strip() != shown:
            row[3].value = shown
            row[3].set_attr('style', style)
    if kill and not row[6].value.strip():
        row[6].value = kill
    if not closed:
        for column, field in ((2, 'description'), (4, 'period'), (5, 'language'), (6, 'notes')):
            if field in given and row[column].value.strip() != details[field]:
                row[column].value = details[field]

    # someone asked something in the last hour
    for date in [] if closed else re.findall(
        r'\{\{\s*Operator ?assistance ?needed\s*\}\}.*?(\d\d:\d\d, \d{1,2} [A-Z][a-z]+ \d{4}) \(UTC\)', source, re.I,
    ):
        if now - datetime.strptime(date, '%H:%M, %d %B %Y') < timedelta(hours=1):
            alert(f'**{name}**: operator assistance needed\n<{site.base_url(f"/wiki/{title.replace(' ', '_')}")}>')

# tasks without a brfa
kept = set()
for row in exempt_rows:
    marker = re.search(r'<!--\s*task:\s*(\S+)\s*-->', row[0].value)
    links = {link.title.strip().replace('_', ' ') for link in wikitextparser.parse(row[2].value).wikilinks}
    task_name = marker[1] if marker else next((
        name for name, (_, task) in exempt.items()
        if unquote(task.get('page', '').split('/wiki/')[-1]).replace('_', ' ') in links
    ), None)
    if task_name is None:
        continue
    kept.add(task_name)
    if any(re.search(r'<!--\s*manual\s*-->', cell.string) for cell in row):
        continue
    current = re.sub('<!--.*?-->', '', row[3].value).strip()
    written = re.search(r'<!--\s*auto:\s*(.*?)\s*-->', row[3].value)
    status = ('Running' if exempt[task_name][1]['enabled'] else 'Paused') if task_name in exempt else 'Stopped'
    if current != status and (not written or written[1] != current):
        continue
    if not marker:
        row[0].value = f'{row[0].value.strip()}<!-- task: {task_name} -->'
    if row[3].value.strip() != f'{status}<!-- auto: {status} -->':
        row[3].value = f'{status}<!-- auto: {status} -->'
        row[3].set_attr('style', f'color: var(--color-base); background: var(--background-color-{color_of[status]}-subtle)')
    if current != status:
        changes.append(f'{task_name}: {status}')

for number, (task_name, (bot, task)) in enumerate(exempt.items(), 1):
    if task_name in kept or not task['enabled'] or re.search(rf'<!--\s*skip:\s*{re.escape(task_name)}\s*-->', text):
        continue
    schedule = task.get('schedule', '')
    period = next((
        re.sub(rule, words, schedule) for rule, words in (
            (r'', 'Continuous'), (r'@hourly|\d+ \* \* \* \*', 'Hourly'), (r'\*/(\d+) \* \* \* \*', r'Every \1 minutes'),
            (r'\d+ \*/(\d+) \* \* \*', r'Every \1 hours'), (r'@daily|\d+ \d+ \* \* \*', 'Daily'),
            (r'\d+ \d+,\d+ \* \* \*', 'Twice a day'), (r'@weekly|\d+ \d+ \* \* \d', 'Weekly'),
        ) if re.fullmatch(rule, schedule)
    ), '')
    page = unquote(task.get('page', '').split('en.wikipedia.org/wiki/')[-1]).replace('_', ' ')
    switch = unquote(task.get('switch', '').split('en.wikipedia.org/wiki/')[-1]).replace('_', ' ')
    new_rows.append(((len(order) + bot, number), '\n|-\n' + '\n'.join(f'|{cell}' for cell in (
        f'[[Wikipedia:EXEMPTBOT|E]]<!-- task: {task_name} -->', f'[[User:{order[bot]}|{order[bot]}]]',
        f'Update [[{page}]]' if page else task.get('about', '').removesuffix('.'),
        'style="color: var(--color-base); background: var(--background-color-success-subtle)" |Running<!-- auto: Running -->',
        period, 'Python', f'[[{switch}|Kill]]' if switch else '',
    ))))
    changes.append(f'{task_name}: Running')
new_rows.sort()

# each new row goes after the last one that comes before it
parts = re.split(r'(?=\n\|-)', table.string.removesuffix('\n|}'))
for key, new_row in reversed(new_rows):
    parts.insert(max((number for number, other in last_key.items() if other < key), default=0) + 1, new_row)
new_table = ''.join(parts) + '\n|}'
if [len(row) for row in wikitextparser.parse(new_table).tables[0].cells(span=False)] != [7] * (len(rows) + len(new_rows)):
    sys.exit('the new table is broken, nothing saved')

start, end = table.span
new_text = parsed.string[:start] + new_table + parsed.string[end:]
if '<!-- brfatable' not in new_text:
    new_text = (
        '<!-- brfatable: DreamRimmer bot adds new requests here and keeps the status up to date. '
        'It leaves a row alone when it has a comment with the word manual. To stop it: User:DreamRimmer bot/Switch/brfatable -->\n' + new_text
    )
if new_text != text:
    tasks_page.text = new_text
    tasks_page.save(f'Updating bot tasks{": " + ", ".join(changes) if changes else ""} (bot)', minor=False)
    if changes:
        alert('Bot tasks\n' + '\n'.join(changes) + '\n<https://en.wikipedia.org/wiki/User:DreamRimmer_bot/tasks>')
