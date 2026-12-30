import re
import sys
from datetime import datetime, timedelta, timezone

import pywikibot
from pywikibot import pagegenerators

site = pywikibot.Site('en', 'wikipedia')
now = datetime.now(timezone.utc).replace(tzinfo=None)
rfd = pywikibot.Page(site, 'Wikipedia:Redirects for discussion')

listed = re.findall(r'\{\{(Wikipedia:Redirects for discussion/Log/(\d{4} \w+ \d{1,2}))\}\}', rfd.text)
logs = {
    log.title(): log.text
    for log in pagegenerators.PreloadingGenerator([pywikibot.Page(site, title) for title, day in listed])
}

done = {}
for title, day in listed:
    if now - datetime.strptime(day, '%Y %B %d') < timedelta(days=7):
        continue
    text = re.sub(r'<!--.*?-->', '', logs.get(title, ''), flags=re.S)
    text = re.sub(r'^===\s*\[\[Wikipedia:Redirects for discussion/Log/.*', '', text, flags=re.M)
    # a heading can have = in it, like 1 + 1 = 2
    discussions = re.split(r'^={2,4}(?!=).+=[ \t]*$', text, flags=re.M)[1:]
    if discussions and all(
        re.search(r"class=\"[^\"]*[xt]fd-closed|'''Relisted''', see", discussion, re.I) for discussion in discussions
    ):
        done[title] = day.split(' ', 1)[1]

if not done:
    sys.exit()

# someone may have edited it in the meantime
text = rfd.get(force=True)
for title in done:
    text = text.replace(f'{{{{{title}}}}}\n', '')
rfd.text = text
rfd.save(
    f'All requests closed for {", ".join(done.values())}; removing transclusion '
    '([[Wikipedia:Bots/Requests for approval/DreamRimmer bot 10|bot]])',
    minor=True,
)
