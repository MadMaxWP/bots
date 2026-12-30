from datetime import datetime, timedelta, timezone

import pywikibot

site = pywikibot.Site('en', 'wikipedia')
today = datetime.now(timezone.utc)
log = 'Wikipedia:Redirects for discussion/Log/'
bot = '([[Wikipedia:Bots/Requests for approval/DreamRimmer bot 10|bot]])'

# today and the next four days
for offset in range(5):
    day = today + timedelta(days=offset)
    page = pywikibot.Page(site, f'{log}{day.year} {day:%B} {day.day}')
    if page.exists():
        continue
    before, after = day - timedelta(days=1), day + timedelta(days=1)
    page.text = (
        f'{{{{subst:RfD subpage starter|1={day.year}|2={day:%B}|4={day.day}'
        f'|7={before.year}|8={before:%B}|10={before.day}|13={after.year}|14={after:%B}|16={after.day}}}}}'
    )
    page.save(f'Creating RfD log page for {day:%Y-%m-%d} {bot}')

rfd = pywikibot.Page(site, 'Wikipedia:Redirects for discussion')
entry = f'{{{{{log}{today.year} {today:%B} {today.day}}}}}'
if entry not in rfd.text:
    # newest day is on top
    rfd.text = rfd.text.replace(f'{{{{{log}', f'{entry}\n{{{{{log}', 1)
    rfd.save(f"Adding today's RfD log page {bot}")
