import json
import re
from unicodedata import category, normalize

import pywikibot
import toolforge

site = pywikibot.Site('en', 'wikipedia')
letters = str.maketrans({'æ': 'ae', 'œ': 'oe', 'ø': 'o', 'ð': 'd', 'đ': 'd', 'ħ': 'h', 'ł': 'l'})

with toolforge.connect('enwiki') as db, db.cursor() as cursor:
    # unreviewed redirects, tag 9 is the start of the page text
    cursor.execute("""
        SELECT page_id, page_title, ptrpt_value, actor_name
        FROM page
        JOIN pagetriage_page ON ptrp_page_id = page_id
        JOIN pagetriage_page_tags ON ptrpt_page_id = page_id
        JOIN revision ON rev_id = page_latest
        JOIN actor ON actor_id = rev_actor
        WHERE ptrp_reviewed = 0 AND ptrpt_tag_id = 9 AND page_namespace = 0 AND page_is_redirect = 1
    """)
    redirects = cursor.fetchall()

    cursor.execute("""
        SELECT user_name
        FROM user
        JOIN user_groups ON ug_user = user_id
        WHERE ug_group = 'sysop'
        AND user_id NOT IN (SELECT ug_user FROM user_groups WHERE ug_group = 'autoreviewer')
    """)
    trusted = {row[0].decode() for row in cursor.fetchall()}

lists = pywikibot.Page(site, 'Wikipedia:New pages patrol/Redirect autopatrol list').text
listed, excluded = [
    re.findall(
        r'^\* \{\{user2\|(.*?)\}\}$',
        lists.split(f'<!-- DannyS712 bot III: {name} list start -->')[-1]
        .split(f'<!-- DannyS712 bot III: {name} list end -->')[0],
        re.M,
    )
    for name in ('autopatrol', 'do-not-autopatrol')
]
trusted = (trusted | set(listed)) - set(excluded)

patrol = []
for page_id, title, target, user in redirects:
    title, user = title.decode().replace('_', ' '), user.decode()
    target = re.sub(r'REDIRECT\s*', '', target.decode(), count=1, flags=re.I)

    if user in trusted:
        reason = 'Autopatrol redirect'
    elif target == re.sub(r' \(disambiguation\)', '', title, count=1, flags=re.I):
        reason = 'Rule A'
    else:
        reason = None
        for rule, *names in (
            ('Rule B', target, title),
            ('Rule C', f'{target}s', title),
            ('Rule C', f'{target}es', title),
            ('Rule D', *[re.sub("[’'‘ʻ]", "'", name) for name in (target, title)]),
            ('Rule E', target, re.sub(r'(\w*), (\w*)', r'\2 \1', title, count=1, flags=re.A)),
            ('Rule F', target, f'List of {title}'),
            ('Rule G', *[re.sub('[ -]', '', name) for name in (target, title)]),
            ('Rule H', *[re.sub(r' vs?\.? ', 'v.', name) for name in (target, title)]),
            ('Rule I', target.removeprefix('The '), title.removeprefix('The ')),
            ('Rule J', *[re.sub('[-‒–—―]', '-', name) for name in (target, title)]),
            ('K', target.replace('SC', 'S.C.'), title.replace('SC', 'S.C.')),
            ('K', target.replace('FC', 'F.C.'), title.replace('FC', 'F.C.')),
            ('K', target.replace('UK', 'U.K.'), title.replace('UK', 'U.K.')),
            ('K', target.replace('&', 'and'), title.replace('&', 'and')),
            ('K', target.replace('USA', 'U.S.A.'), title.replace('USA', 'U.S.A.')),
            ('K', target.replace('US', 'U.S.'), title.replace('US', 'U.S.')),
        ):
            # same letters, ignoring case and accents
            keys = []
            for name in names:
                plain = ''
                for letter in normalize('NFC', name):
                    parts = normalize('NFKD', letter)
                    # these are letters of their own and not an accent
                    if letter in 'Йй' or (len(parts) > 1 and parts[0] == ' '):
                        parts = letter
                    plain += ''.join(
                        part for part in parts
                        if not '\u0300' <= part <= '\u0362' and category(part) not in ('Cc', 'Cf', 'Me')
                    )
                keys.append(plain.casefold().translate(letters))
            if keys[0] == keys[1]:
                reason = rule
                break
    if reason:
        patrol.append({'pageid': page_id, 'title': title, 'target': target, 'user': user, 'reason': reason})

report = pywikibot.Page(site, 'User:DreamRimmer bot/Redirects.json')
report.text = json.dumps(patrol, ensure_ascii=False)
report.save('Redirects to patrol (bot)', minor=False)

for redirect in patrol:
    try:
        site.simple_request(
            action='pagetriageaction', pageid=redirect['pageid'], reviewed=1, token=site.tokens['csrf'],
        ).submit()
    except pywikibot.exceptions.APIError as error:
        print(redirect['title'], error)
