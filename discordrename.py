import json
import os
import re
import time

import requests
from requests_sse import EventSource

webhook = os.environ['RENAME_WEBHOOK']
stream_url = 'https://stream.wikimedia.org/v2/stream/mediawiki.recentchange'
headers = {'User-Agent': 'DreamRimmer bot (https://meta.wikimedia.org/wiki/User:Max)'}
seen = set()

# connects again when nothing comes for a minute
with EventSource(stream_url, headers=headers, timeout=60) as stream:
    for event in stream:
        if event.type != 'message':
            continue
        try:
            change = json.loads(event.data)
        except ValueError:
            continue
        if change['meta']['domain'] == 'canary' or change.get('wiki') != 'metawiki':
            continue
        if (change.get('log_type'), change.get('log_action')) != ('gblrename', 'rename') or change['log_id'] in seen:
            continue
        # hidden log entries have no details
        if not isinstance(change.get('log_params'), dict):
            continue
        if len(seen) > 5000:
            seen.clear()
        seen.add(change['log_id'])

        params = change['log_params']
        old_name, new_name, renamer = params['olduser'], params['newuser'], change['user']
        vanished = new_name.startswith('Renamed user ')
        request = re.search(r'request/(\d+)', change.get('log_action_comment') or '')
        flags = [
            f'• {label}' for flag, label in (('movepages', 'Move pages'), ('suppressredirects', 'Suppress redirects'))
            if params.get(flag)
        ]
        meta = 'https://meta.wikimedia.org/wiki/'

        embed = {
            'color': 0x6B7281 if vanished else 0x3366CC,
            'url': f'{meta}Special:Redirect/logid/{change["log_id"]}',
            'description': f'**{old_name}** → **{new_name}**',
            'fields': [
                {'name': 'Renamer', 'value': f'[{renamer}]({meta}User:{renamer.replace(" ", "_")})', 'inline': True},
                {
                    'name': 'CentralAuth',
                    'value': f'[View]({meta}Special:CentralAuth/{new_name.replace(" ", "_")})',
                    'inline': True,
                },
                {
                    'name': 'Request',
                    'value': f'[#{request[1]}]({meta}Special:GlobalRenameQueue/request/{request[1]})'
                    if request else 'Unknown',
                    'inline': True,
                },
                {'name': 'Flags', 'value': '\n'.join(flags) or 'None', 'inline': False},
            ],
            'footer': {'text': 'Vanish' if vanished else 'Rename'},
            'timestamp': change['meta']['dt'],
        }

        try:
            response = requests.post(webhook, json={'embeds': [embed]}, timeout=20)
            # too many at once, discord says how long to wait
            while response.status_code == 429:
                time.sleep(response.json().get('retry_after', 2))
                response = requests.post(webhook, json={'embeds': [embed]}, timeout=20)
        except requests.RequestException as error:
            # the error text can have the webhook in it
            print('discord error', type(error).__name__)
        else:
            if not response.ok:
                print('discord error', response.status_code, response.text)
