import time
from datetime import datetime, timezone

import pywikibot
import toolforge

site = pywikibot.Site('en', 'wikipedia')
periods = {
    'Last 24 hours': 1,
    'Last 7 days': 7,
    'Last 1 month': 30,
    'Last 3 months': 90,
    'Last 6 months': 180,
    'Last 1 year': 365,
}
headers = (
    'Rank', 'Reviews', 'Reviewer', 'Accept', 'Decline', 'Comment', 'Reject',
    'Accept %', 'Decline %', 'Comment %', 'Reject %',
)
query = """
    SELECT
        ROW_NUMBER() OVER (ORDER BY reviews DESC) AS place, reviews, reviewer,
        accepted, declined, commented, rejected,
        CONCAT(ROUND(accepted * 100 / reviews, 1), '%'),
        CONCAT(ROUND(declined * 100 / reviews, 1), '%'),
        CONCAT(ROUND(commented * 100 / reviews, 1), '%'),
        CONCAT(ROUND(rejected * 100 / reviews, 1), '%')
    FROM (
        SELECT *, accepted + declined + commented + rejected AS reviews
        FROM (
            SELECT
                actor_name AS reviewer,
                SUM(comment_text LIKE '%Publishing accepted%') AS accepted,
                SUM(comment_text LIKE 'Declining submission:%') AS declined,
                SUM(comment_text LIKE 'Commenting on submission%') AS commented,
                SUM(comment_text LIKE 'Rejecting submission:%') AS rejected
            FROM revision_userindex
            JOIN actor ON actor_id = rev_actor
            JOIN comment ON comment_id = rev_comment_id
            JOIN page ON page_id = rev_page
            WHERE page_namespace IN (2, 118)
            AND rev_timestamp >= NOW() - INTERVAL {} DAY
            AND (
                comment_text LIKE '%Publishing accepted%'
                OR comment_text LIKE 'Declining submission:%'
                OR comment_text LIKE 'Commenting on submission%'
                OR comment_text LIKE 'Rejecting submission:%'
            )
            GROUP BY rev_actor
        ) AS counts
    ) AS totals
    ORDER BY place
    LIMIT 100
"""

updated = f'{datetime.now(timezone.utc):%H:%M, %d %B %Y (UTC)}'
bot = site.username()
text = (
    f"__TOC__\n\n<div style='font-size:24px'>Top AfC reviewers as of {updated}</div>\n\n"
    'Please note the following:\n'
    '* Due to technical restrictions, deleted reviews are not counted.\n'
    '* The report is limited to the top 100 reviewers for each time period.\n\n'
    f'Updated by [[User:{bot}]] ([[User talk:{bot}|talk]]) {updated}\n\n'
)

with toolforge.connect('enwiki', cluster='analytics') as db, db.cursor() as cursor:
    for title, days in periods.items():
        started = time.monotonic()
        cursor.execute(query.format(days))
        rows = cursor.fetchall()
        text += f'== {title} ==\nQuery runtime: {time.monotonic() - started:.2f} s\n'
        text += '{| class="wikitable sortable"\n|-\n' + ''.join(f'! {header}\n' for header in headers)
        for row in rows:
            cells = [cell.decode() if isinstance(cell, bytes) else cell for cell in row]
            history = f"https://apersonbot.toolforge.org/afchistory/index.html?user={cells[2].replace(' ', '_')}"
            cells[2] = f'[[User:{cells[2]}|{cells[2]}]] ([{history} reviews])'
            text += '|-\n' + ''.join(f'| {cell}\n' for cell in cells)
        text += '|}\n\n'

page = pywikibot.Page(site, 'User:DreamRimmer bot II/Reports/Top AfC reviewers')
page.text = text
page.save('update AfC reports (bot)', minor=False, bot=True)
