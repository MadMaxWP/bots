from datetime import timedelta

import pywikibot

site = pywikibot.Site('tr', 'wikipedia')
sandbox = pywikibot.Page(site, 'Vikipedi:Deneme tahtası')
age = pywikibot.Timestamp.nowutc(with_tz=False) - sandbox.latest_revision.timestamp
# leave it alone if someone just edited
if age >= timedelta(minutes=15):
    sandbox.text = '{{/Bu satırı değiştirmeden bırakın}}'
    sandbox.save('Bot: Temizlik')
