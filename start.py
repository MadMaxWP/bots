"""Starts a task, unless a switch page says false, and logs how it went.

Without a page, or when it's empty or says true, the task runs. For bot trials,
--edits stops it after that many edits and --days that many days after its first run.
--max-edits is the limit of one run. The counts and the last result stay in the home of the tool.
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
import traceback
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

from common import alert, hide, in_words

parser = argparse.ArgumentParser()
parser.add_argument('--name')
parser.add_argument('--switch', action='append', default=[])
parser.add_argument('--edits', type=int)
parser.add_argument('--days', type=int)
parser.add_argument('--max-edits', type=int)
parser.add_argument('--timeout', type=int)
parser.add_argument('--always', action='store_true')
parser.add_argument('script', nargs=argparse.REMAINDER)
options = parser.parse_args()
actions = {'edit', 'move', 'upload', 'rollback', 'delete', 'protect', 'patrol', 'pagetriageaction', 'markfortranslation'}
# these can have a tag
tag_actions = {'edit', 'move', 'upload', 'rollback', 'delete', 'protect', 'patrol'}
wait = float(os.environ.get('SWITCH_WAIT', 60))
home = Path(os.environ.get('TOOL_DATA_DIR', '.'))
started = time.time()
made = Counter()


# everything the task prints goes through here
class Stars:
    def __init__(self, stream):
        self.stream = stream
        self.rest = ''

    def write(self, text):
        *lines, self.rest = (self.rest + text).split('\n')
        for line in lines:
            self.stream.write(hide(line)[:2000] + '\n')
        if lines:
            self.stream.flush()
        return len(text)

    def end(self):
        if self.rest:
            self.write('\n')

    def __getattr__(self, name):
        return getattr(self.stream, name)


# pywikibot uses the ones with __
sys.stdout = sys.__stdout__ = Stars(sys.stdout)
sys.stderr = sys.__stderr__ = Stars(sys.stderr)

state_file = home / 'state' / f'{options.name}.json'
try:
    state = json.loads(state_file.read_text())
except (OSError, ValueError):
    state = {}


def save(result, note=''):
    state.update(start=int(started), seconds=int(time.time() - started), result=result, note=note, made=dict(made))
    try:
        state_file.parent.mkdir(exist_ok=True)
        new = state_file.with_suffix('.new')
        new.write_text(json.dumps(state))
        new.replace(state_file)
    except OSError as error:
        print('could not save the result:', type(error).__name__)


def how_long():
    seconds = time.time() - started
    text = f'{seconds:.0f} s' if seconds < 120 else f'{seconds / 60:.0f} min'
    return f'{text}, {in_words(made)}' if made else text


# until it works again, a task is only told about every 6 hours
def tell(note):
    if time.time() - state.get('told', 0) < 6 * 3600:
        return
    state['told'] = int(time.time())
    page = f'https://{home.name}.toolforge.org/' + (f'logs/{options.name}' if options.switch else '')
    alert(f'**{options.name}**: {note}\n<{page}>')


# most problems are gone on the second try, so one failure alone is only logged
def failed(note, now=False):
    note = hide(note)[:500]
    print(f'failed after {how_long()}: {note}')
    state['fails'] = 1 if options.always and time.time() - started > 3600 else state.get('fails', 0) + 1
    if now or state['fails'] > 1:
        tell(note)
    save('failed', note)


def worked():
    print('done,', how_long())
    if state.pop('told', None):
        alert(f'**{options.name}** works again')
    state['fails'] = 0
    save('done')


# only the lines of the script and the last one, the rest is inside libraries
def show(error):
    frames = traceback.extract_tb(error.__traceback__)
    own = [
        frame for frame in frames
        if not re.search(r'site-packages|/lib/python|^<frozen', frame.filename) and Path(frame.filename).name != 'start.py'
    ]
    if frames[-1] not in own and not frames[-1].filename.startswith('<frozen'):
        own.append(frames[-1])
    print('crashed:')
    for frame in own:
        print(f'  {Path(frame.filename).name} line {frame.lineno}: {frame.line}')
    before = error.__cause__ or (None if error.__suppress_context__ else error.__context__)
    if before and not options.always:
        print('  first', type(before).__name__, str(before)[:500])


class Stop(BaseException):
    pass


# the link of the page that says false
def stopped():
    for link in options.switch:
        host, title = re.fullmatch('https://([^/]+)/wiki/(.+)', link).groups()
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
            continue
        text = re.sub('<!--.*?-->', '', page['revisions'][0]['slots']['main']['content'], flags=re.S)
        if re.match(r'\W*false\b', text, re.I):
            return link


# without an answer from the wiki it's safer not to start
def check():
    for number in range(4):
        try:
            return stopped()
        except (OSError, ValueError, KeyError) as error:
            print('could not read the switch page:', error)
            time.sleep(wait / 6 * number)
    return 'no answer'


# for tasks that run all the time. kubernetes starts it again, and then it waits
def watch():
    told = time.time()
    while True:
        time.sleep(wait * 5)
        if time.time() - told > wait * 60:
            told = time.time()
            print('running')
        try:
            if link := stopped():
                print('stopped by', link)
                os._exit(0)
        except (OSError, ValueError, KeyError):
            pass


# toolforge asks a job to stop before a restart and when it runs too long.
# without an answer it kills it and sends a failed mail
def bye(*_):
    os.write(1, b'toolforge asked to stop, bye\n')
    if options.always:
        os._exit(0)
    if options.timeout and time.time() - started > options.timeout - 30:
        note = f'it ran longer than {options.timeout // 60} minutes and was stopped'
        os.write(1, f'{note}\n'.encode())
        state['fails'] = state.get('fails', 0) + 1
        tell(note)
        save('failed', note)
        os._exit(1)
    save('stopped')
    os._exit(0)


def counted(request):
    global done, checked
    if request.action not in actions:
        return submit(request)
    if options.edits and done >= options.edits:
        raise Stop(f'{done} edits done, the limit of the trial is {options.edits}')
    if options.max_edits and made.total() >= options.max_edits:
        note = f'stopped after {made.total()} edits, the limit of one run'
        tell(note)
        raise Stop(note)
    # look again now and then, so a long run can be stopped too
    if options.switch and time.monotonic() - checked > wait:
        if link := check():
            raise Stop(f'stopped, see {link}')
        checked = time.monotonic()
    tagged = (options.edits or options.days) and request.action in tag_actions and request.site.hostname() == 'en.wikipedia.org'
    if tagged:
        request['tags'] = 'bot trial'
    try:
        result = submit(request)
    except APIError as error:
        # nothing was saved. better without the tag than not at all
        if not tagged or not re.search('tag', error.code):
            raise
        print('could not add the bot trial tag:', error.code)
        del request['tags']
        result = submit(request)
    # an edit that changed nothing does not count
    if request.action != 'edit' or 'newrevid' in result.get('edit', {}):
        made[request.action] += 1
        if options.edits:
            done += 1
            file.parent.mkdir(exist_ok=True)
            file.write_text(str(done))
    return result


signal.signal(signal.SIGTERM, bye)
if state.get('result') == 'running' and not options.always:
    print('the last run ended without a word, maybe out of memory')
    tell('the last run was killed, maybe out of memory')

if options.switch and (link := check()):
    if link != 'no answer':
        print('not running, see', link)
    if not options.always:
        if link == 'no answer':
            failed('could not read the switch page')
        else:
            save('off')
        sys.exit()
    while check():
        time.sleep(wait * 5)
if options.switch and options.always:
    threading.Thread(target=watch, daemon=True).start()

file = home / 'trials' / options.name
done = int(file.read_text()) if options.edits and file.exists() else 0
checked = time.monotonic()
# the first run of a trial
first = file.with_name(f'{options.name}.start')
if (options.edits or options.days) and not first.exists():
    first.parent.mkdir(exist_ok=True)
    first.write_text(str(int(time.time())))
if options.edits and done >= options.edits:
    print(f'the trial is over, {done} edits done')
    save('off')
    sys.exit()
if options.days:
    if time.time() - int(first.read_text()) >= options.days * 86400:
        print(f'the trial of {options.days} days is over')
        save('off')
        sys.exit()

save('running')
if options.always:
    print('running')
sys.argv = options.script
code = 0
try:
    if not options.always:
        try:
            from pywikibot.data.api import Request
            from pywikibot.exceptions import APIError
        except ModuleNotFoundError:
            pass
        else:
            submit = Request.submit
            Request.submit = counted
    runpy.run_path(options.script[0], run_name='__main__')
except Stop as stop:
    print(stop)
    save('stopped', hide(str(stop)))
except SystemExit as error:
    if error.code:
        failed(str(error.code))
        code = 1
    else:
        worked()
except BaseException as error:
    show(error)
    # these are bots of private channels, so only the kind of error
    failed(type(error).__name__ if options.always else f'{type(error).__name__}: {error}')
    code = 1
else:
    worked()
sys.stdout.end()
sys.stderr.end()
sys.exit(code)
