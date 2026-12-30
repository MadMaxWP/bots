import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pywikibot
import toolforge

pywikibot.config.put_throttle = 0
site = pywikibot.Site('en', 'wikipedia')
request_link = '[[Wikipedia:Bots/Requests for approval/DreamRimmer bot II 3|bot]]'

if 'run' not in pywikibot.Page(site, 'User:DreamRimmer bot II/Task3Switch').text:
    sys.exit()

ignore_page = pywikibot.Page(site, 'User:Max/G13IGNORE.json')
ignored = {item['title'] for item in json.loads(ignore_page.text).get('ignored_drafts', [])}

# no human edit in 6 months and never at mfd
old_page = """
    p.page_is_redirect = 0
    AND NOT EXISTS (
        SELECT 1 FROM page mfd
        WHERE mfd.page_namespace = 4
        AND mfd.page_title = CONCAT(
            'Miscellany_for_deletion/', IF(p.page_namespace = 2, 'User:', 'Draft:'), p.page_title
        )
    )
    AND (
        SELECT MAX(rev_timestamp)
        FROM revision
        JOIN actor ON actor_id = rev_actor
        WHERE rev_page = p.page_id
        AND actor_name NOT IN ('CommonsDelinker', 'Qwerfjkl_(bot)')
        AND NOT EXISTS (SELECT 1 FROM user_groups WHERE ug_user = actor_user AND ug_group = 'bot')
    ) < DATE_SUB(NOW(), INTERVAL 6 MONTH)
"""
afc_drafts = f"""
    SELECT DISTINCT CONCAT(IF(p.page_namespace = 2, 'User:', 'Draft:'), REPLACE(p.page_title, '_', ' ')) AS title
    FROM linktarget
    JOIN templatelinks ON tl_target_id = lt_id
    JOIN page p ON p.page_id = tl_from
    WHERE lt_namespace = 10
    AND lt_title IN ('AFC_submission', 'AfC_submission')
    AND p.page_namespace IN (2, 118)
    AND {old_page}
    ORDER BY title
"""
all_drafts = f"""
    SELECT CONCAT('Draft:', REPLACE(p.page_title, '_', ' ')) AS title
    FROM page p
    WHERE p.page_namespace = 118
    AND NOT EXISTS (
        SELECT 1 FROM categorylinks
        JOIN linktarget ON lt_id = cl_target_id
        WHERE cl_from = p.page_id
        AND lt_namespace = 14
        AND lt_title = 'All_drafts_subject_to_special_procedures'
    )
    AND {old_page}
    ORDER BY title
"""
# leave drafts alone for 6 months after they are restored
restored_drafts = """
    SELECT DISTINCT CONCAT(IF(log_namespace = 2, 'User:', 'Draft:'), REPLACE(log_title, '_', ' '))
    FROM logging
    WHERE log_type = 'delete' AND log_action = 'restore' AND log_namespace IN (2, 118)
    AND log_timestamp > DATE_FORMAT(NOW() - INTERVAL 6 MONTH, '%Y%m%d%H%i%s')
"""

with toolforge.connect('enwiki') as db, db.cursor() as cursor:
    afc, others, restored = [], [], []
    for query, titles in ((afc_drafts, afc), (all_drafts, others), (restored_drafts, restored)):
        cursor.execute(query)
        titles += [row[0].decode() if isinstance(row[0], bytes) else row[0] for row in cursor.fetchall()]

skip = ignored.union(restored)
drafts = [title for title in dict.fromkeys(afc + others) if title not in skip]

for title in drafts:
    draft = pywikibot.Page(site, title)
    if not draft.exists():
        continue
    if not any(tag in draft.text for tag in ('{{db-g13', '{{db-draft', '{{db-afc')):
        draft.text = f'{{{{db-g13|ts={draft.latest_revision.timestamp:%Y%m%d%H%M%S}}}}}\n{draft.text}'
        draft.save(f'Marking for G13 deletion ({request_link})', minor=False, bot=True, force=True)

    talk = pywikibot.Page(site, f'User talk:{draft.oldest_revision.user}')
    if talk.isRedirectPage():
        talk = talk.getRedirectTarget()
    # opted out, or told already
    if '{{User:DreamRimmer bot II/NoG13Delivery}}' in talk.text or f'==Your draft article, [[{title}]]==' in talk.text:
        continue
    talk.text += f'\n\n{{{{subst:Db-draft-notice|{title}}}}} ~~~~\n'
    talk.save(
        f'Notification: speedy deletion nomination of [[{title}]] ({request_link})',
        minor=False, bot=True, force=True,
    )

text = (
    f'This report updated at {datetime.now(timezone.utc):%H:%M, %d %B %Y (UTC)} '
    '([[toolforge:maxtools/reports/g13/|Run real-time report]])\n\n'
)
if drafts:
    text += "'''The following drafts have not been edited by a human editor in over six months.'''\n\n"
    for title in drafts:
        text += f'* [[{title}]] <small>([[Special:PageHistory/{title}|edit history]])</small>\n'
else:
    text += "'''<span style=\"color:red;\">No drafts eligible for G13 this hour.</span>'''"

Path(os.environ['TOOL_DATA_DIR'], 'g13_report.txt').write_text(text)
report = pywikibot.Page(site, 'User:DreamRimmer bot II/Reports/G13 eligible drafts')
report.text = text
report.save(f'Update G13 reports ({request_link})', minor=False, bot=True)
