import mwparserfromhell
import pywikibot
import toolforge

site = pywikibot.Site('en', 'wikipedia')
templates = {
    0: 'la', 1: 'lat', 2: 'lu', 3: 'lut', 4: 'lw', 5: 'lwt', 6: 'lf', 7: 'lft', 8: 'lm', 9: 'lmt',
    10: 'lt', 11: 'ltt', 12: 'lh', 13: 'lht', 14: 'lc', 15: 'lct', 100: 'lp', 101: 'lpt',
    118: 'ld', 119: 'ldt', 710: 'lttxt', 711: 'lttxtt', 828: 'lmd', 829: 'lmdt',
}

# 4 or more reverts in 3 hours, and edited in the last 30 minutes
query = """
    SELECT rc_namespace, rc_title
    FROM recentchanges
    JOIN page ON page_namespace = rc_namespace AND page_title = rc_title
    JOIN revision AS latest ON latest.rev_id = page_latest
    WHERE rc_timestamp > DATE_FORMAT(NOW() - INTERVAL 3 HOUR, '%Y%m%d%H%i%s')
    AND latest.rev_timestamp > DATE_FORMAT(NOW() - INTERVAL 30 MINUTE, '%Y%m%d%H%i%s')
    AND rc_bot = 0
    AND EXISTS (SELECT 1 FROM change_tag WHERE ct_rc_id = rc_id AND ct_tag_id IN (1, 8, 582))
    AND EXISTS (
        SELECT 1 FROM revision
        WHERE rev_id = rc_this_oldid
        AND rev_timestamp > DATE_FORMAT(NOW() - INTERVAL 3 HOUR, '%Y%m%d%H%i%s')
    )
    GROUP BY rc_namespace, rc_title
    HAVING COUNT(*) >= 4
    ORDER BY COUNT(*) DESC, rc_namespace, rc_title
    LIMIT 80
"""

with toolforge.connect('enwiki') as db, db.cursor() as cursor:
    cursor.execute(query)
    rows = cursor.fetchall()

links = []
for namespace, title in rows:
    article = pywikibot.Page(site, title.decode(), ns=namespace)
    if 'sandbox' in article.title().lower():
        continue
    if namespace in templates:
        links.append((templates[namespace], article.title(with_ns=False)))
    else:
        links.append(('la', article.title()))

page = pywikibot.Page(site, 'User:DreamRimmer bot/EW')
old = {
    (template.name.strip().lower(), template.get(1).value.strip())
    for template in mwparserfromhell.parse(page.text).filter_templates()
    if template.name.strip().lower() in templates.values() and template.has(1)
}
new = set(links)

page.text = '\n'.join(f'* {{{{{template}|{title}}}}}' for template, title in links)
page.save(f'Updating EW {len(new - old)} added, {len(old - new)} removed, {len(new & old)} remaining')
