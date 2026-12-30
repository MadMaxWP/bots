"""Starts a task, unless its switch page says false.

Without a page, or when it's empty or says true, the task runs. For bot trials,
--edits stops it after that many edits and --days that many days after its first run.
The count and the start stay in the home of the tool.
"""
import argparse
import json
import os
import re
import runpy
import signal
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('--name')
parser.add_argument('--switch')
parser.add_argument('--edits', type=int)
parser.add_argument('--days', type=int)
parser.add_argument('--always', action='store_true')
parser.add_argument('script', nargs=argparse.REMAINDER)
options = parser.parse_args()
actions = {'edit', 'move', 'upload', 'rollback', 'delete', 'protect', 'patrol', 'pagetriageaction', 'markfortranslation'}
wait = float(os.environ.get('SWITCH_WAIT', 60))


def stopped():
    host, title = re.fullmatch('https://([^/]+)/wiki/(.+)', options.switch).groups()
    query = urllib.parse.urlencode({
        'action': 'query', 'prop': 'revisions', 'rvprop': 'content', 'rvslots': 'main',
        'titles': urllib.parse.unquote(title), 'format': 'json', 'formatversion': 2,
    })
    request = urllib.request.Request(
        f'{os.environ.get("SWITCH_API", f"https://{host}")}/w/api.php?{query}',
        headers={'User-Agent': 'DreamRimmer bot (https://meta.wikimedia.org/wiki/User:Max)'},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        page = json.load(response)['query']['pages'][0]
    if 'missing' in page:
        return False
    text = re.sub('<!--.*?-->', '', page['revisions'][0]['slots']['main']['content'], flags=re.S)
    return bool(re.match(r'\W*false\b', text, re.I))


# without an answer from the wiki it's safer not to start
def check():
    for number in range(4):
        try:
            return stopped()
        except (OSError, ValueError, KeyError) as error:
            print('could not read the switch page:', error, flush=True)
            time.sleep(wait / 6 * number)
    return True


# for tasks that run all the time. kubernetes starts it again, and then it waits
def watch():
    while True:
        time.sleep(wait * 5)
        try:
            if stopped():
                print('stopped by', options.switch, flush=True)
                os._exit(0)
        except (OSError, ValueError, KeyError):
            pass


def bye(*_):
    os.write(1, b'toolforge asked to stop, bye\n')
    os._exit(0)


# toolforge asks a job to stop before a restart. without an answer it kills it and sends a failed mail
if options.always:
    signal.signal(signal.SIGTERM, bye)
if options.switch and check():
    print('not running, see', options.switch, flush=True)
    if not options.always:
        sys.exit()
    while check():
        time.sleep(wait * 5)
if options.switch and options.always:
    threading.Thread(target=watch, daemon=True).start()

file = Path(os.environ.get('TOOL_DATA_DIR', '.'), 'trials', options.name)
done = int(file.read_text()) if options.edits and file.exists() else 0
checked = time.monotonic()


def counted(request):
    global done, checked
    if request.action not in actions:
        return submit(request)
    if options.edits and done >= options.edits:
        sys.exit(f'{options.name}: {done} edits done, the limit is {options.edits}')
    # look again now and then, so a long run can be stopped too
    if options.switch and time.monotonic() - checked > wait:
        if check():
            sys.exit(f'stopped by {options.switch}')
        checked = time.monotonic()
    result = submit(request)
    # an edit that changed nothing does not count
    if options.edits and (request.action != 'edit' or 'newrevid' in result.get('edit', {})):
        done += 1
        file.parent.mkdir(exist_ok=True)
        file.write_text(str(done))
    return result


if options.edits and done >= options.edits:
    print(f'{options.name}: {done} edits done, the limit is {options.edits}')
    sys.exit()
if options.days:
    first = file.with_name(f'{options.name}.start')
    if not first.exists():
        first.parent.mkdir(exist_ok=True)
        first.write_text(str(int(time.time())))
    if time.time() - int(first.read_text()) >= options.days * 86400:
        print(f'{options.name}: the trial of {options.days} days is over')
        sys.exit()
sys.argv = options.script
if not options.always:
    try:
        from pywikibot.data.api import Request
    except ModuleNotFoundError:
        pass
    else:
        submit = Request.submit
        Request.submit = counted
runpy.run_path(options.script[0], run_name='__main__')
