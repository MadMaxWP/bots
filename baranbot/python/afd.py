import re
from datetime import datetime, timedelta, timezone

import pywikibot
from pywikibot import pagegenerators

site = pywikibot.Site('en', 'wikipedia')
now = datetime.now(timezone.utc)

# link and name of each day, 0 is today
days = {}
for offset in range(-8, 6):
    day = now + timedelta(days=offset)
    days[offset] = (f'Wikipedia:Articles for deletion/Log/{day.year} {day:%B} {day.day}', f'{day:%B %d (%A)}')

old = pywikibot.Page(site, 'Wikipedia:Articles for deletion/Old')
open_afds = 'Wikipedia:Articles_for_deletion/Old/Open AfDs'
log_link = re.compile(
    r'^\*\s*\[\[(Wikipedia:(?:Pages|Votes|Articles) for deletion/Log/\d+[^|\]]*?)\s*(?:\|(.*?))?\]\]', re.M,
)
marker = '<!-- Place latest vote day below this line. Do not move or modify this line -->'
newest, newest_name = days[-8]

logs = dict(log_link.findall(old.text))
if newest not in logs:
    logs = {newest: newest_name, **logs}

lines = {}
details = '<noinclude>{{Older AfDs}}<noinclude/>\n{{shortcut|WP:OAFD|WP:OLDAFD}}\n'
for log, name in logs.items():
    text = re.sub(r'<!--.*?-->', '', pywikibot.Page(site, log).text)
    titles = re.findall(r'\{\{((?:WP|Wikipedia):Articles for deletion/[^{}|\[\]<>\n]+)\}\}', text, re.I)
    afds = {
        page.title(): page.text
        for page in pagegenerators.PreloadingGenerator([pywikibot.Page(site, title) for title in titles])
    }
    still_open = [
        title for title in titles
        if not re.search(
            r'boilerplate[\s\w]*afd vfd xfd-closed|\{\{archivetop\}\}',
            afds.get(pywikibot.Page(site, title).title(), ''),
        )
    ]

    day = log.split('/')[-1]
    count = f'{len(still_open)} open / {len(titles) - len(still_open)} closed / {len(titles)} total discussions'
    if len(still_open) > 20:
        count += f'; [[{open_afds}#{day}|see open]]'
    elif still_open:
        count += '; open: ' + ''.join(f' [[{title}|{number}]]' for number, title in enumerate(still_open, 1))
    lines[log] = f'* [[{log}|{name or log}]] ({count})'

    edit = f'https://en.wikipedia.org/w/index.php?title={log.replace(" ", "_")}&action=edit'
    details += f"==[[{log}|{day}]]==\n([{edit} edit this day's list])\n"
    details += ''.join(f'* [[{title.replace("_", " ")}]]\n' for title in still_open)

# someone may have edited it in the meantime
text = old.get(force=True)
added = ''
if newest not in dict(log_link.findall(text)):
    text = text.replace(marker, f'{marker}\n* [[{newest}|{newest_name}]]')
    added = f' Link to [[{newest}]].'

result = []
total_days = total_open = 0
for line in text.split('\n'):
    match = log_link.match(line)
    if match:
        line = lines.get(match[1], line)
        count = re.search(r'\((\d+) open', line)
        count = int(count[1]) if count else 0
        total_days += 1
        total_open += count
        # a long list does not need the finished days
        if total_days > 10 and not count:
            continue
    result.append(line)

summary = f'There are {total_open} open discussion(s) in {total_days} day(s).{added}'
if total_open > 200:
    summary = f'Big Backlog: {summary}'

old.text = re.sub(
    r'(/afd/afd\.cgi.*?\]).*', rf'\1 (last update at {now:%H:%M, %B %d, %Y (UTC)})', '\n'.join(result),
)
old.save(summary, minor=True)
page = pywikibot.Page(site, open_afds)
if page.text != details.strip():
    page.text = details
    page.save(summary, minor=True)

# pages for the next days
for offset in range(1, 5):
    page = pywikibot.Page(site, days[offset][0])
    if page.text.strip():
        continue
    (previous, previous_name), (following, following_name) = days[offset - 1], days[offset + 1]
    style = 'background-color: #F3F9FF; margin: 0 auto; padding: 0 1px 0 0; border: 1px solid #AAAAAA; font-size:10px'
    bar = f'''<div class="boilerplate metadata vfd" style="{style}">
{{| width = "100%"
|-
! width="50%" align="left"  | <span style="color:gray">&lt;</span> [[{previous}|{previous_name.split(' (')[0]}]]
! width="50%" align="right" |  [[{following}|{following_name.split(' (')[0]}]] <span style="color:gray">&gt;</span>
|}}
</div>'''
    page.text = f"""{{{{Recent AfDs}}}}
{bar}
<div align = "center">'''[[Wikipedia:Guide to deletion|Guide to deletion]]'''</div>
{{{{Cent}}}}
<small>{{{{purge|Purge server cache}}}}</small>
__TOC__
<!-- Add new entries to the TOP of the following list -->


{bar}
"""
    page.save('Initializing a new AfD day', minor=False)
