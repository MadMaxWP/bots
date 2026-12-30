import json
import os
from datetime import datetime, timezone
from pathlib import Path

import phpserialize
import pymysql
import pywikibot
import toolforge

site = pywikibot.Site('meta', 'meta')
now = datetime.now(timezone.utc)
now_text = f'{now:%Y%m%d%H%M%S}'
kinds = {'global': ('global-sysop', 'steward'), 'local': ('sysop', 'eliminator')}

people, expiries = {}, {}
with toolforge.connect('centralauth') as db, db.cursor() as cursor:
    cursor.execute("""
        SELECT gu_name, gug_group, gug_expiry
        FROM global_user_groups
        JOIN globaluser ON gu_id = gug_user
        WHERE gug_group IN ('steward', 'global-sysop')
        AND (gug_expiry IS NULL OR gug_expiry > %s)
        ORDER BY gu_name, gug_group
    """, (now_text,))
    for name, group, expiry in cursor.fetchall():
        name, group = name.decode(), group.decode()
        people.setdefault(name, {'global_groups': [], 'global_group_history': {}, 'local_sysop_wikis': {}})
        people[name]['global_groups'].append(group)
        expiries[name, group] = expiry.decode() if expiry else None
names = {name.replace(' ', '_'): name for name in people}

with toolforge.connect('meta') as db, db.cursor() as cursor:
    cursor.execute('SELECT dbname FROM wiki ORDER BY dbname')
    wikis = [row[0].decode() if isinstance(row[0], bytes) else row[0] for row in cursor.fetchall()]

for kind, wiki in [('global', 'metawiki'), *(('local', wiki) for wiki in wikis)]:
    try:
        with toolforge.connect(wiki) as db, db.cursor() as cursor:
            cursor.execute("""
                SELECT log_id, log_title, log_timestamp, log_params
                FROM logging
                WHERE log_namespace = 2 AND log_title IN %s AND log_params IS NOT NULL
                AND ((log_type = 'rights' AND log_action = 'rights') OR (log_type = %s AND log_action = 'usergroups'))
                ORDER BY log_title, log_timestamp, log_id
            """, (list(names), 'gblrights' if kind == 'global' else 'rights'))
            logs = cursor.fetchall()
    except pymysql.MySQLError as error:
        # no such database, everything else is a real problem
        if error.args[0] in (1044, 1049, 1146):
            continue
        raise

    running, periods = {}, {}
    for log_id, name, time, params in logs:
        name, time = names[name.decode()], time.decode()
        try:
            params = phpserialize.loads(params, decode_strings=True)
        except ValueError:
            # old logs, the groups are on two lines
            old, _, new = params.decode('utf-8', 'replace').strip().rpartition('\n')
            params = {'oldgroups': old, 'newgroups': new}
        values = [*params.values(), [], [], []]
        old, new, metadata = [
            next((params[key] for key in keys if key in params), values[number])
            for number, keys in enumerate((
                ('oldGroups', '4::oldgroups', 'oldgroups'),
                ('newGroups', '5::newgroups', 'newgroups'),
                ('newMetadata', 'newmetadata'),
            ))
        ]
        old, new, metadata = [
            item.split(',') if isinstance(item, str) else list(item.values()) if isinstance(item, dict) else item or []
            for item in (old, new, metadata)
        ]
        old, new = [
            [group.strip().lower().replace('_', '-').replace(' ', '-').replace('sysops', 'sysop') for group in groups]
            for groups in (old, new)
        ]
        new_expiries = {
            group: data.get('expiry') if isinstance(data, dict) else None
            for group, data in zip(new, [*metadata, *[None] * len(new)])
        }

        for group in kinds[kind]:
            key = name, group
            if key in running and (group in old) != (group in new):
                # it ended here, or earlier if it had expired
                start, end, log = running.pop(key)
                # given again without an end, only the last one counts
                if group in old or (end and end <= time):
                    periods.setdefault(key, []).append((start, min(end or time, time), log))
            if group in new and group not in old:
                running[key] = (time, new_expiries[group], log_id)
            elif group in new and key in running:
                running[key] = (running[key][0], new_expiries[group], running[key][2])

    for key, (start, end, log) in running.items():
        end = end or (expiries.get(key) if kind == 'global' else None)
        periods.setdefault(key, []).append((start, end if end and end <= now_text else 'present', log))

    history = {}
    for (name, group), items in periods.items():
        for start, end, log in items:
            entry = {'from': start, 'to': end, 'log': f'Special:Redirect/logid/{log}'}
            if group == 'eliminator':
                entry['note'] = 'Eliminator'
            history.setdefault((name, group if kind == 'global' else wiki), []).append(entry)
    for (name, key), entries in sorted(history.items()):
        merged = []
        for entry in sorted(entries, key=lambda entry: entry['from']):
            if merged and entry['from'] <= merged[-1]['to']:
                merged[-1]['to'] = max(merged[-1]['to'], entry['to'])
            else:
                merged.append(entry)
        for entry in merged:
            for side in ('from', 'to'):
                if entry[side] != 'present':
                    entry[side] = f'{datetime.strptime(entry[side], "%Y%m%d%H%M%S"):%Y-%m-%dT%H:%M:%SZ}'
        people[name]['global_group_history' if kind == 'global' else 'local_sysop_wikis'][key] = merged

text = json.dumps({'generated_at': f'{now:%Y-%m-%dT%H:%M:%SZ}', 'users': people}, indent=2, ensure_ascii=False)
Path(os.environ['TOOL_DATA_DIR'], 'global_privileged_users.json').write_text(text)
page = pywikibot.Page(site, 'User:DreamRimmer bot/GlobalSysopStats/user-config.json')
page.text = text
page.save('Update statistics (bot)')
