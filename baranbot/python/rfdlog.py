import re
import sys
from datetime import datetime, timedelta, timezone

import pywikibot
from pywikibot import pagegenerators

site = pywikibot.Site('en', 'wikipedia')
now = datetime.now(timezone.utc).replace(tzinfo=None)
log = 'Wikipedia:Redirects for discussion/Log/'
entry = rf'\{{\{{{log}(\d{{4}} \w+ \d{{1,2}})\}}\}}'
rfd = pywikibot.Page(site, 'Wikipedia:Redirects for discussion')
listed = re.findall(entry, rfd.text)

# every 3 hours also look at days that left the page in the last 3 days, someone may have reopened a discussion
gone = []
if now.hour % 3 == 0 and now.minute < 30:
    before = pywikibot.Timestamp.nowutc(with_tz=False) - timedelta(days=3)
    old = next(rfd.revisions(total=1, content=True, starttime=before))
    recent = [now - timedelta(days=number) for number in range(1, 4)]
    days = [f'{day.year} {day:%B} {day.day}' for day in recent] + re.findall(entry, old.text)
    gone = [day for day in dict.fromkeys(days) if day not in listed]

dates = {day: datetime.strptime(day, '%Y %B %d') for day in listed + gone}
done, reopened = [], []
for page in pagegenerators.PreloadingGenerator([pywikibot.Page(site, log + day) for day in dates]):
    day = page.title().removeprefix(log)
    text = re.sub(r'<!--.*?-->', '', page.text, flags=re.S)
    text = re.sub(rf'^===\s*\[\[{log}.*', '', text, flags=re.M)
    # a heading can have = in it, like 1 + 1 = 2
    discussions = re.split(r'^={2,4}(?!=).+=[ \t]*$', text, flags=re.M)[1:]
    still_open = [
        discussion for discussion in discussions
        if not re.search(r"class=\"[^\"]*[xt]fd-closed|'''Relisted''', see", discussion, re.I)
    ]
    if day in gone:
        # every nomination has these links
        if any('Closure:' in discussion for discussion in still_open):
            reopened.append(day)
    elif discussions and not still_open and now - dates[day] >= timedelta(days=7):
        done.append(day)

if not done and not reopened:
    sys.exit()

# someone may have edited it in the meantime
text = rfd.get(force=True)
summary = []
if done:
    done.sort(key=dates.get, reverse=True)
    summary.append(f'All requests closed for {", ".join(day[5:] for day in done)}; removing transclusion')
    for day in done:
        text = text.replace(f'{{{{{log}{day}}}}}\n', '')
if reopened:
    reopened.sort(key=dates.get, reverse=True)
    summary.append(f'Open discussion on {", ".join(day[5:] for day in reopened)}; adding transclusion back')
    for day in reopened:
        listed = [other for other in re.findall(entry, text) if other in dates]
        if day in listed:
            continue
        # newest day is on top
        older = next((other for other in listed if dates[other] < dates[day]), None)
        if older:
            text = text.replace(f'{{{{{log}{older}}}}}', f'{{{{{log}{day}}}}}\n{{{{{log}{older}}}}}', 1)
        else:
            last = f'{{{{{log}{listed[-1]}}}}}'
            text = text.replace(last, f'{last}\n{{{{{log}{day}}}}}', 1)

rfd.text = text
rfd.save(
    f'{". ".join(summary)} ([[Wikipedia:Bots/Requests for approval/DreamRimmer bot 10|bot]])', minor=not reopened,
)
