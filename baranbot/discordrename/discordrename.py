import json
import os
import re
import resource
import time

import requests
from requests_sse import EventSource, InvalidStatusCodeError

webhook = os.environ['RENAME_WEBHOOK']
stream_url = 'https://stream.wikimedia.org/v2/stream/mediawiki.recentchange'
headers = {'User-Agent': 'DreamRimmer bot (https://meta.wikimedia.org/wiki/User:Max)'}
seen = set()
last_id = None
posted, told = 0, time.time()

# connects again when nothing comes for a minute
while True:
    try:
        with EventSource(stream_url, headers=headers, timeout=60, latest_event_id=last_id) as stream:
            print('listening to the stream')
            for event in stream:
                last_id = event.last_event_id or last_id
                if time.time() - told > 3600:
                    memory = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
                    print(f'still listening. {posted} renames posted in the last hour, {memory} MB of memory')
                    posted, told = 0, time.time()
                if event.type != 'message':
                    continue
                try:
                    change = json.loads(event.data)
                except ValueError:
                    continue
                if change.get('wiki') != 'metawiki' or change['meta']['domain'] == 'canary':
                    continue
                if (change.get('log_type'), change.get('log_action')) != ('gblrename', 'rename'):
                    continue
                # hidden log entries have no details
                if change['log_id'] in seen or not isinstance(change.get('log_params'), dict):
                    continue
                if len(seen) > 5000:
                    seen.clear()
                seen.add(change['log_id'])

                try:
                    params = change['log_params']
                    old_name, new_name, renamer = params['olduser'], params['newuser'], change['user']
                    vanished = new_name.startswith('Renamed user ')
                    request = re.search(r'request/(\d+)', change.get('log_action_comment') or '')
                    flags = [
                        f'• {label}'
                        for flag, label in (('movepages', 'Move pages'), ('suppressredirects', 'Suppress redirects'))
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

                    # too many at once, discord says how long to wait
                    for attempt in range(5):
                        try:
                            response = requests.post(webhook, json={'embeds': [embed]}, timeout=20)
                        except requests.RequestException as error:
                            # the error text can have the webhook in it
                            print('discord unreachable:', type(error).__name__)
                            time.sleep(5)
                            continue
                        if response.status_code == 429:
                            try:
                                time.sleep(float(response.json().get('retry_after', 2)) + 0.5)
                            except ValueError:
                                time.sleep(2)
                            continue
                        if response.status_code >= 500:
                            print('discord is down:', response.status_code)
                            time.sleep(5)
                            continue
                        if response.ok:
                            posted += 1
                        else:
                            print('discord error:', response.status_code, response.text[:300])
                        break
                    else:
                        print('gave up on log', change['log_id'])
                except Exception as error:
                    # one odd rename shouldn't stop the bot. no names in the logs, they are public
                    print('skipped log', change['log_id'], type(error).__name__)
    except Exception as error:
        print('stream stopped, trying again in 30 seconds:', type(error).__name__, error)
        # the place to go on from is too old
        if isinstance(error, InvalidStatusCodeError) and error.status_code == 400:
            last_id = None
    time.sleep(30)
