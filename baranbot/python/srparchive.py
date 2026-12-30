import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import mwparserfromhell
import pywikibot

site = pywikibot.Site('meta', 'meta')
now = datetime.now(timezone.utc).replace(tzinfo=None)
open_statuses = ('', 'hold', 'onhold', 'on hold', 'in progress', 'inprogress')

if 'run' not in pywikibot.Page(site, 'User:DreamRimmer bot/SRPArchiveSwitch').text.lower():
    sys.exit()

page = pywikibot.Page(site, 'Steward requests/Permissions')
code = mwparserfromhell.parse(page.text)

done = defaultdict(list)
for section in code.get_sections(levels=[3]):
    heading = section.filter_headings()[0].title.strip()
    for request in section.get_sections(levels=[4]):
        names = [template.name.strip().lower() for template in request.filter_templates(recursive=False)]
        status = next((t for t in request.filter_templates() if t.name.matches('sr-request')), None)
        if 'pinsrp' in names or status is None or not status.has('status'):
            continue
        if ''.join(map(str, status.get('status').value.filter_text())).strip().lower() in open_statuses:
            continue

        dates = []
        for signed in re.findall(r'\d\d:\d\d, \d{1,2} \w+ \d{4} \(UTC\)', str(request)):
            try:
                # some people write the short month by hand
                dates.append(datetime.strptime(re.sub(r'([A-Za-z]{3})[a-z]* ', r'\1 ', signed), '%H:%M, %d %b %Y (UTC)'))
            except ValueError:
                pass
        # closed and quiet for a day
        if 'archivenowsrp' in names or (dates and now - max(dates) >= timedelta(days=1)):
            done[heading].append(request)

if not done:
    sys.exit()

archive = pywikibot.Page(site, f'Steward requests/Permissions/{now:%Y-%m}')
archive_code = mwparserfromhell.parse(archive.text or (
    '__NOINDEX__\n'
    '{{archive header}}\n'
    '[[Category:Steward requests archive/Permissions]]\n\n'
    '== Administrator access ==\n'
    '== Interface administrator access ==\n'
    '== Bureaucrat access ==\n'
    '== CheckUser access ==\n'
    '== Oversight access ==\n'
    '== Removal of access ==\n'
    '== Miscellaneous requests ==\n'
    '== Temporary permissions (expired and rejected requests only) ==\n'
))

for heading, requests in done.items():
    text = ''.join(f'{str(request).strip()}\n\n' for request in requests)
    for section in archive_code.get_sections(levels=[2]):
        if section.filter_headings()[0].title.strip() == heading:
            section.append(text)
            break
    else:
        archive_code.append(f'\n\n== {heading} ==\n{text}')
    for request in requests:
        code.remove(request)

total = sum(map(len, done.values()))
summary = f'Bot clerking: archived {total} request{"" if total == 1 else "s"}'
page.text = str(code).strip() + '\n'
page.save(summary, minor=True)
archive.text = str(archive_code).strip() + '\n'
archive.save(summary, minor=True)
