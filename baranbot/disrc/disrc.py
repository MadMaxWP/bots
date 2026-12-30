import html
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import quote

import pywikibot
import requests
import toolforge
from pywikibot.comms.eventstreams import EventStreams

webhook = os.environ['DISRC_WEBHOOK']
site = pywikibot.Site('meta', 'meta')
images = 'https://upload.wikimedia.org/wikipedia/commons/thumb/'

colors = {
    'error': 0xE74C3C, 'warning': 0xF1C40F, 'success': 0x2ECC71, 'progressive': 0x3366CC, 'placeholder': 0x72777D,
}
# the color is the last part of the icon name
icons = {
    'block': 'e/e1/Codex_icon_block_color-error',
    'unblock': 'c/c5/Codex_icon_unBlock_color-success',
    'gblock': 'c/c6/Codex_icon_globe_color-error',
    'gunblock': 'c/c4/Codex_icon_globe_color-success',
    'configure': 'b/be/Codex_icon_configure_color-warning',
    'lock': 'c/c2/Codex_icon_linkSecure_color-warning',
    'unlock': 'e/e7/Codex_icon_unLock_color-success',
    'rights': '7/77/Codex_icon_userRights_color-progressive',
    'protect': '7/74/Codex_icon_lock_color-placeholder',
    'unprotect': 'e/e5/Codex_icon_unLock_color-placeholder',
    'delete': 'f/f0/Codex_icon_trash_color-error',
    'revision': 'd/d7/Codex_icon_trash_color-warning',
    'restore': '0/07/Codex_icon_restore_color-success',
    'other': '6/60/Codex_icon_infoFilled_color-progressive',
    'rename': '8/81/Codex_icon_userGroup_color-success',
}
# None is for every other action of that log
log_icons = {
    'gblblock': {'gblock': 'gblock', 'gunblock': 'gunblock', None: 'configure'},
    'block': {'block': 'block', 'unblock': 'unblock', None: 'configure'},
    'delete': {'restore': 'restore', 'revision': 'revision', None: 'delete'},
    'protect': {'protect': 'protect', 'unprotect': 'unprotect', None: 'configure'},
    'renameuser': {None: 'rename'},
    'rights': {None: 'rights'},
    'gblrights': {
        'deleteset': 'delete', 'setrename': 'rename', 'groupprms3': 'configure', 'setchange': 'configure',
        'setnewtype': 'configure', None: 'rights',
    },
}
log_names = {
    'gblblock': {
        'gblock': 'Globally blocked user', 'gunblock': 'Removed global block', None: 'Modified global block',
    },
    'rights': {None: 'Changed user rights'},
    'gblrights': {
        'usergroups': 'Changed global group membership',
        'groupprms2': 'Changed global group permissions',
        'groupprms3': 'Changed restricted wiki set',
        'newset': 'Created wiki set',
        'deleteset': 'Deleted wiki set',
        'setchange': 'Modified wiki set',
        'setrename': 'Renamed wiki set',
        'setnewtype': 'Changed wiki set type',
        None: 'Changed global rights',
    },
}

groups = {'steward': set(), 'global-sysop': set()}
with toolforge.connect('centralauth') as db, db.cursor() as cursor:
    cursor.execute("""
        SELECT gu_name, gug_group
        FROM global_user_groups
        JOIN globaluser ON gu_id = gug_user
        WHERE gug_group IN ('global-sysop', 'steward')
    """)
    for name, group in cursor.fetchall():
        groups[group.decode()].add(name.decode())

settings = json.loads(Path(os.environ['TOOL_DATA_DIR'], 'global_privileged_users.json').read_text())['users']
wikiset = site.simple_request(
    action='query', list='wikisets', wsfrom='Opted-out of global sysop wikis', wsprop='wikisincluded',
).submit()['query']['wikisets'][0]
gs_wikis = set(wikiset['wikisincluded'].values())
seen = set()

for change in EventStreams(streams=['mediawiki.recentchange']):
    if change['meta']['domain'] == 'canary' or change.get('type') != 'log' or not change.get('log_id'):
        continue
    wiki, log_type, action = change['wiki'], change['log_type'], change['log_action']
    # abuse filter blocks and similar have more after the name
    user = change['user'].split('@')[0].split('~')[0]
    steward = user in groups['steward']
    if not steward and user not in groups['global-sysop']:
        continue
    if wiki == 'metawiki':
        if not steward or log_type not in ('rights', 'gblblock', 'globalauth', 'gblrights', 'renameuser'):
            continue
    elif (
        wiki not in gs_wikis or log_type in ('renameuser', 'thanks')
        or wiki in settings.get(user, {}).get('local_sysop_wikis', [])
    ):
        continue

    if (wiki, change['log_id']) in seen:
        continue
    if len(seen) > 5000:
        seen.clear()
    seen.add((wiki, change['log_id']))

    reason = html.unescape(change.get('comment') or '')
    # pages moved by a rename
    if log_type == 'move' and (
        'Automatically moved page while renaming the user' in reason
        or (reason.count('«') >= 2 and reason.count('»') >= 2)
    ):
        continue

    domain = change['meta']['domain']
    reason = reason.replace('\n', ' ').strip()[:1000]
    linked = reason
    for link, title, label in re.findall(r'(\[\[([^\]|]+)(?:\|([^\]]+))?\]\])', reason):
        target = quote(title.strip().replace(' ', '_'))
        linked = linked.replace(link, f'[{(label or title).strip()}](https://{domain}/wiki/{target})')
    # discord takes 1024 characters
    if len(linked) < 1020:
        reason = linked

    params = change.get('log_params') or {}
    details = ''
    if log_type == 'globalauth':
        if 'locked' in params.get('added', []):
            icon, name = 'lock', 'Globally locked account'
        elif 'locked' in params.get('removed', []):
            icon, name = 'unlock', 'Globally unlocked account'
        else:
            icon, name = 'other', 'Changed global authentication status'
    else:
        choices = log_icons.get(log_type, {None: 'other'})
        icon = choices.get(action, choices[None])
        choices = log_names.get(log_type, {None: f'{log_type}:{action}'})
        name = choices.get(action, choices[None])

    if log_type == 'rights' or (log_type, action) == ('gblrights', 'usergroups'):
        old = set(params.get('oldgroups') or params.get('oldGroups') or [])
        new = set(params.get('newgroups') or params.get('newGroups') or [])
        removed, added = ', '.join(sorted(old - new)) or '(none)', ', '.join(sorted(new - old)) or '(none)'
        details = f'Removed: {removed}\nAdded: {added}'
    elif (log_type, action) == ('gblrights', 'groupprms2'):
        added = ', '.join(params.get('addRights', [])) or '(none)'
        removed = ', '.join(params.get('removeRights', [])) or '(none)'
        details = f'Added: {added}\nRemoved: {removed}'

    fields = [
        {'name': 'User', 'value': f'[{user}](https://{domain}/wiki/User:{user.replace(" ", "_")})', 'inline': True},
        {'name': 'Role', 'value': 'Steward' if steward else 'Global sysop', 'inline': True},
        {'name': 'Wiki', 'value': wiki, 'inline': True},
        {'name': 'Action', 'value': name, 'inline': True},
        {'name': 'Reason', 'value': f'*{reason}*' if reason else '—', 'inline': True},
    ]
    if details:
        fields.append({'name': 'Details', 'value': details[:1024], 'inline': False})
    file = icons[icon].split('/')[-1]
    message = {
        'username': 'MadMax',
        'avatar_url': f'{images}5/57/Meta-Wiki_Global_sysop-2000px.png/500px-Meta-Wiki_Global_sysop-2000px.png',
        'embeds': [{
            'color': colors[file.split('-')[-1]],
            'author': {
                'name': change.get('title', '').replace('_', ' '),
                'url': f'https://{domain}/wiki/Special:Redirect/logid/{change["log_id"]}',
                'icon_url': f'{images}{icons[icon]}.svg/250px-{file}.svg.png',
            },
            'fields': fields,
            'timestamp': change['meta']['dt'],
        }],
    }

    try:
        response = requests.post(webhook, json=message, timeout=20)
        # too many at once, discord says how long to wait
        while response.status_code == 429:
            time.sleep(response.json()['retry_after'])
            response = requests.post(webhook, json=message, timeout=20)
    except requests.RequestException as error:
        # the error text can have the webhook in it
        print('discord error', type(error).__name__)
    else:
        if not response.ok:
            print('discord error', response.status_code, response.text)
