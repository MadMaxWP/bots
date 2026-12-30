from datetime import timedelta

import pywikibot

site = pywikibot.Site('tr', 'wikipedia')
switch = pywikibot.Page(site, 'Kullanıcı:DreamRimmer bot III/switch/Task1')
sandbox = pywikibot.Page(site, 'Vikipedi:Deneme tahtası')

# only runs while the switch page says run
if 'run' in switch.text.lower():
    age = pywikibot.Timestamp.nowutc(with_tz=False) - sandbox.latest_revision.timestamp
    # leave it alone if someone just edited
    if age >= timedelta(minutes=15):
        sandbox.text = '{{/Bu satırı değiştirmeden bırakın}}'
        sandbox.save('Bot: Temizlik')
