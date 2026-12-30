import pywikibot
import toolforge

site = pywikibot.Site('meta', 'meta')
sections = {
    'Deletions': ('delete', 'delete'),
    'Undeletions': ('delete', 'restore'),
    'Revision deletions': ('delete', 'revision'),
    'Protections': ('protect', 'protect'),
    'Unprotections': ('protect', 'unprotect'),
    'Protection modifications': ('protect', 'modify'),
    'Blocks': ('block', 'block'),
    'Unblocks': ('block', 'unblock'),
    'Block modifications': ('block', 'reblock'),
    'User renames': ('renameuser', 'renameuser'),
    'User rights modifications': ('rights', 'rights'),
    'Whitelistings': ('gblblock', 'whitelist'),
    'De-whitelistings': ('gblblock', 'dwhitelist'),
    'Page history merges': ('merge', 'merge'),
    'Inter-wiki imports': ('import', 'interwiki'),
}

text = '{{User:Max/AdminStats/header}}\n'
with toolforge.connect('metawiki', cluster='analytics') as db, db.cursor() as cursor:
    for name, log in sections.items():
        cursor.execute("""
            SELECT actor_name, COUNT(*) AS total
            FROM logging
            JOIN actor ON actor_id = log_actor
            WHERE log_type = %s AND log_action = %s
            GROUP BY actor_name
            ORDER BY total DESC, actor_name
            LIMIT 500
        """, log)
        rows = '\n'.join(
            f'|| {number} || {user.decode()} || {total}\n|- '
            for number, (user, total) in enumerate(cursor.fetchall(), 1)
        )
        text += f'''
<div class="NavFrame collapsed" style="text-align:left">
<div class="NavHead" style="font-size: 10pt;"> {name}</div>
<div class="NavContent">
<div style="text-align: left;">
{{| class="wikitable sortable" style="width:23em;"
|- style="white-space:nowrap;"
! No.
! User
! Count
|- 
{rows}
|}}
</div>

</div>

</div>
'''

page = pywikibot.Page(site, 'User:Max/AdminStats')
page.text = text
page.save('updating statistics (bot)', minor=False, bot=True)
