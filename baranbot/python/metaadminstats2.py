import sys

import pywikibot
import toolforge

site = pywikibot.Site('meta', 'meta')

if not pywikibot.Page(site, 'User:Max/AdminstatsSwitch').exists():
    sys.exit()

# no action means all actions of that log
fields = {
    'created': ('newusers', None),
    'deleted': ('delete', 'delete'),
    'revdel': ('delete', 'revision'),
    'eventdel': ('delete', 'event'),
    'restored': ('delete', 'restore'),
    'blocked': ('block', 'block'),
    'protected': ('protect', 'protect'),
    'unprotected': ('protect', 'unprotect'),
    'rights': ('rights', 'rights'),
    'reblock': ('block', 'reblock'),
    'unblock': ('block', 'unblock'),
    'modify': ('protect', 'modify'),
    'filter': ('abusefilter', None),
    'merge': ('merge', None),
    'massmessage': ('massmessage', None),
    'rename': ('renameuser', 'renameuser'),
    'import': ('import', None),
    'translation': ('pagetranslation', None),
}

template = pywikibot.Page(site, 'Template:Adminstats')
shown_on = {
    page.title(with_ns=False).split('/')[0]
    for page in template.getReferences(namespaces=[2, 3], only_template_inclusion=True)
}
admins = {user['name'] for user in site.allusers(group=['sysop', 'steward'])}

texts = {}
with toolforge.connect('metawiki') as db, db.cursor() as cursor:
    for user in sorted(shown_on & admins):
        cursor.execute("""
            SELECT log_type, log_action, COUNT(*)
            FROM logging_userindex
            JOIN actor_logging ON actor_id = log_actor
            WHERE actor_name = %s AND log_action IS NOT NULL
            GROUP BY log_type, log_action
        """, (user,))
        logs = [(kind.decode(), action.decode(), count) for kind, action, count in cursor.fetchall()]

        cursor.execute("""
            SELECT
                (SELECT COUNT(*) FROM revision_userindex JOIN actor ON actor_id = rev_actor WHERE actor_name = %s),
                (SELECT COUNT(*) FROM archive_userindex JOIN actor ON actor_id = ar_actor WHERE actor_name = %s)
        """, (user, user))
        live, deleted = cursor.fetchone()

        text = f'{{{{Adminstats/Core\n|edits={live}\n|ed={live + deleted}\n'
        for field, (wanted, wanted_action) in fields.items():
            total = sum(
                count for kind, action, count in logs
                if kind == wanted and wanted_action in (None, action)
            )
            text += f'|{field}={total}\n'
        texts[user] = text + '|style={{{style|}}}}}'

for user, text in texts.items():
    page = pywikibot.Page(site, f'Template:Adminstats/{user}')
    if page.text.strip() != text:
        page.text = text
        page.save('Updating Adminstats (bot)', minor=True)
