import hashlib
import json
import os
import re
import secrets
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote

import requests
import urllib3
import yaml
from flask import Flask, abort, jsonify, redirect, render_template, send_from_directory

from common import alert, hide, in_words

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

folder = Path(__file__).resolve().parent
home = Path(os.environ['TOOL_DATA_DIR'])
tool = home.name
source = 'https://github.com/MadMaxWP/bots'
maxtools = 'https://maxtools.toolforge.org'

# False hides the logs on all homepages. for one bot change its 'logs' below,
# for one task add logs: false in tasks.yaml
show_logs = True

bots = {
    'baranbot': {
        'name': 'DreamRimmer bot',
        'logs': True,
        'wikis': {'English Wikipedia': 'en.wikipedia.org', 'Meta-Wiki': 'meta.wikimedia.org'},
        'moved': [('Anti-vandalism statistics', '', f'{maxtools}/tools/avs/')],
    },
    'galaxybots': {
        'name': 'DreamRimmer bot II',
        'logs': True,
        'wikis': {'English Wikipedia': 'en.wikipedia.org'},
        'moved': [
            ('G13 eligible drafts', 'g13reports', f'{maxtools}/reports/g13/'),
            ('IP range calculator', 'iprangecalculator', f'{maxtools}/tools/ip-range-calculator/'),
        ],
    },
    'barantask': {
        'name': 'DreamRimmer bot III',
        'logs': True,
        'wikis': {'Turkish Wikipedia': 'tr.wikipedia.org'},
        'moved': [],
    },
}
bot = bots[tool]

# publish.py puts tasks.yaml and common.py next to this file
tasks_file = next(path for path in (folder / 'tasks.yaml', folder.parent.parent / 'tasks.yaml') if path.exists())
tasks = yaml.safe_load(tasks_file.read_text())[tool]
main_switch = tasks.pop('switch', '')
tasks = {name: task for name, task in tasks.items() if task['enabled']}
for task in tasks.values():
    if task.get('brfa') == 'exempt':
        del task['brfa']

cdn = 'https://tools-static.wmflabs.org'
assets = {
    'vue': f'{cdn}/cdnjs/ajax/libs/vue/3.5.44/vue.esm-browser.prod.min.js',
    'codex': f'{cdn}/cdnjs/ajax/libs/codex/2.7.0/codex.min.js',
    'codex_css': f'{cdn}/cdnjs/ajax/libs/codex/2.7.0/codex.style.css',
    'icons': f'{cdn}/cdnjs/ajax/libs/codex-icons/2.7.0/codex-icons.min.js',
    'tokens': f'{cdn}/cdnjs/ajax/libs/codex-design-tokens/2.7.0/theme-wikimedia-ui.css',
    'dark': f'{cdn}/cdnjs/ajax/libs/codex-design-tokens/2.7.0/theme-wikimedia-ui-mode-dark.css',
}
page_rules = (
    f"default-src 'none'; script-src 'self' {cdn} 'unsafe-eval' 'nonce-{{nonce}}'; style-src 'self' {cdn} 'unsafe-inline'; "
    "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)

agent = {'User-Agent': 'DreamRimmer bot (https://meta.wikimedia.org/wiki/User:Max)'}
app = Flask(__name__)
# file times are all 1980 on the build service, so the links change with the files
version = hashlib.sha1(b''.join(path.read_bytes() for path in sorted((folder / 'static').iterdir()))).hexdigest()[:10]
lock = threading.Lock()
last = {'at': 0, 'jobs': None, 'runs': {}, 'trials': {}}
log_lock = threading.Lock()
public = re.compile(r'running$|not running|stopped by |toolforge asked|could not read|error: |crashed:|failed after |  \S+\.py line \d')
saved_logs = {}
saved_diffs = {}


def ask(path, **params):
    response = requests.get(
        os.environ.get('JOBS_API', 'https://api.svc.tools.eqiad1.wikimedia.cloud:30003') + path,
        params=params,
        cert=(str(home / '.toolskube/client.crt'), str(home / '.toolskube/client.key')),
        verify=False,
        timeout=20,
    )
    response.raise_for_status()
    return response


def load_jobs():
    return {job['name']: job for job in ask(f'/jobs/v1/tool/{tool}/jobs', include_unset='true').json()['jobs']}


# start.py writes how the last run of each task went
def load_runs():
    runs = {}
    for name in tasks:
        try:
            runs[name] = json.loads((home / 'state' / f'{name}.json').read_text())
        except (OSError, ValueError):
            pass
    return runs


# when a trial started and how much of it is left. start.py keeps the count
def load_trials():
    trials = {}
    for name, task in tasks.items():
        if not {'edits', 'days'} & set(task):
            continue
        file = home / 'trials' / name
        try:
            start = int(file.with_name(f'{name}.start').read_text())
        except (OSError, ValueError):
            trials[name] = {'start': None, 'left': 'not started'}
            continue
        left = []
        over = False
        if 'days' in task:
            hours = (start + task['days'] * 86400 - time.time()) / 3600
            over = hours <= 0
            number, unit = (round(hours / 24), 'day') if hours >= 36 else (max(1, round(hours)), 'hour')
            left.append(f'{number} {unit}{"" if number == 1 else "s"}')
        if 'edits' in task:
            try:
                number = max(0, task['edits'] - int(file.read_text()))
            except (OSError, ValueError):
                number = task['edits']
            over = over or not number
            left.append(f'{number} of {task["edits"]} edits')
        trials[name] = {'start': start, 'left': 'over' if over else ' and '.join(left) + ' left'}
    return trials


# edits since the start of the trial that link the brfa in their summary, ready to paste there
def load_diffs(name):
    brfa = tasks[name]['brfa']
    wiki, title = brfa.split('/wiki/', 1)
    link = re.compile(rf'\[\[{re.escape(unquote(title).replace("_", " "))}[|\]]')
    # tasks with the same brfa share one list
    starts = [trial['start'] for other, trial in load_trials().items() if tasks[other].get('brfa') == brfa and trial['start']]
    if not starts:
        return 'The trial has not started.'
    edits = []
    params = {
        'action': 'query', 'list': 'usercontribs', 'ucuser': bot['name'], 'ucprop': 'ids|title|timestamp|comment', 'ucdir': 'newer',
        'ucstart': min(starts), 'uclimit': 500, 'format': 'json', 'formatversion': 2,
    }
    more = {}
    for _ in range(20):
        response = requests.get(f'{wiki}/w/api.php', params={**params, **more}, headers=agent, timeout=20)
        response.raise_for_status()
        answer = response.json()
        edits += [edit for edit in answer['query']['usercontribs'] if link.search(edit.get('comment', '').replace('_', ' '))]
        more = answer.get('continue')
        if not more:
            break
    if not edits:
        return 'No edits yet.'
    rows = [f'* [[Special:Diff/{edit["revid"]}|{edit["title"]}]] ({edit["timestamp"][:16].replace("T", " ")})' for edit in edits]
    return '\n'.join([f'{len(edits)} edit{"" if len(edits) == 1 else "s"} in the trial:', *rows])


# last 100 lines of a job, like tail. toolforge wants a start time (or it gives one hour
# only), so it goes further back until there are 100
def load_logs(name):
    lines, problem = None, None
    for since in ('24h', *((date.today() - timedelta(days=days)).isoformat() for days in (7, 30))):
        try:
            found = ask(f'/logs/v1/tool/{tool}/job/{name}/logs', lines=100, direction='newest_first', since=since)
            lines = [f'{line["datetime"][:19].replace("T", " ")} {line["message"]}' for line in found.json()['data']['logs'][:100]][::-1]
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            answer = getattr(error, 'response', None)
            # it says not found when there is nothing in that time
            if answer is not None and answer.status_code == 404:
                lines = lines or []
                continue
            problem = problem or error
            app.logger.warning('logs of %s since %s: %s %s', name, since, error, hide(answer.text[:300]) if answer is not None else '')
            break
        if len(lines) >= 100:
            break
    if lines is None:
        # the older way
        try:
            text = ask(f'/jobs/v1/tool/{tool}/jobs/{name}/logs', lines=100, follow='false').text
        except requests.RequestException as error:
            app.logger.warning('logs of %s the older way: %s', name, error)
            raise problem from None
        lines = []
        for line in text.splitlines()[-100:]:
            try:
                line = json.loads(line)
                lines.append(f'{line["datetime"][:19].replace("T", " ")} {line["message"]}')
            except (ValueError, KeyError, TypeError):
                lines.append(str(line))
    # bots that run all the time post in private channels, so only show that they run, and errors
    if not tasks[name].get('schedule'):
        lines = [line for line in lines if public.match(line[20:])]
    return [hide(line)[:1000] for line in lines]


# asks toolforge once a minute at most, however many people have the page open
def live_jobs():
    # someone else is already asking, use what we have
    if not lock.acquire(blocking=False):
        return last['at'], last['jobs']
    try:
        if time.time() - last['at'] > 60:
            try:
                jobs = load_jobs()
            except (requests.RequestException, OSError, ValueError, KeyError, TypeError) as error:
                app.logger.warning('could not load the jobs: %s', error)
                jobs = None
            last.update(at=time.time(), jobs=jobs, runs=load_runs(), trials=load_trials())
        return last['at'], last['jobs']
    finally:
        lock.release()


# only the tasks of the bot, not web, cleaner and so on
def has_logs(name):
    task = tasks.get(name)
    return bool(task) and show_logs and bot['logs'] and task.get('logs', True) and not task['code'].startswith('shared/')


def make_row(name, job):
    task = tasks.get(name, {})
    status = (job or {}).get('status') or {}
    code = task.get('code', 'cleaner' if name == 'cleaner' else '')
    script = next((word for word in task.get('run', '').split() if word.endswith(('.py', '.php', '.js'))), '')
    run = last['runs'].get(name, {}) if task.get('schedule') else {}
    return {
        'name': name,
        'trial': last['trials'].get(name, {}).get('left', ''),
        'diffs': bool(task.get('brfa')) and name in last['trials'],
        'brfa': task.get('brfa', ''),
        'result': run.get('result', ''),
        'info': in_words(run.get('made', {})),
        'about': task.get('about', 'Deletes the jobs of removed tasks.' if name == 'cleaner' else ''),
        'page': task.get('page', ''),
        'switch': task.get('switch', ''),
        'code': f'{source}/tree/main/{code}/{script}'.rstrip('/') if code else '',
        'own': bool(task) and not code.startswith('shared/'),
        'schedule': (job or {}).get('schedule') or task.get('schedule', ''),
        'status': status.get('short') or '',
        'logs': has_logs(name),
        'last': status.get('previous_schedule'),
        'next': status.get('next_schedule'),
    }


# a task can also fail before its script starts, then there is no log at all
def look_for_missing():
    told = {}
    while True:
        time.sleep(600)
        try:
            _, found = live_jobs()
            for name, job in (found or {}).items():
                due, run = ((job.get('status') or {}).get('previous_schedule'), last['runs'].get(name))
                if not due or not run or run['result'] == 'running' or told.get(name) == due:
                    continue
                planned = datetime.fromisoformat(due).timestamp()
                if run['start'] < planned - 60 and time.time() - planned > 1800:
                    told[name] = due
                    alert(f'**{name}**: did not start at {due[11:16]} UTC\n<https://{tool}.toolforge.org/>')
        except Exception as error:
            app.logger.warning('could not look for missing runs: %s', type(error).__name__)


threading.Thread(target=look_for_missing, daemon=True).start()


@app.get('/')
def index():
    nonce = secrets.token_urlsafe(16)
    data = {
        'tool': tool, 'name': bot['name'], 'source': source, 'logo': f'/static/logo.svg?{version}',
        'wikis': [{'name': name, 'url': f'https://{host}/wiki/'} for name, host in bot['wikis'].items()],
        'switch': main_switch,
        'moved': [{'name': name, 'url': url} for name, path, url in bot['moved']],
    }
    return render_template('index.html', assets=assets, data=data, version=version, nonce=nonce), 200, {
        'Cache-Control': 'no-cache', 'Content-Security-Policy': page_rules.format(nonce=nonce),
    }


@app.get('/api/jobs')
def jobs():
    checked, found = live_jobs()
    if not checked:
        return jsonify(error='Busy, please try again.'), 503
    names = [*tasks, *sorted(set(found or {}) - set(tasks))]
    return jsonify(checked=int(checked), live=found is not None, jobs=[make_row(name, (found or {}).get(name)) for name in names])


@app.get('/logs/<name>')
def logs(name):
    if not has_logs(name):
        abort(404)
    plain = {'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-cache'}
    at, text = saved_logs.get(name, (0, None))
    if time.time() - at > 30:
        # one at a time, so many visitors can't block the page
        if not log_lock.acquire(blocking=False):
            return 'Loading...', 503, {**plain, 'Refresh': '2'}
        try:
            text = '\n'.join(load_logs(name)) or 'No logs.'
        except requests.RequestException as error:
            code = getattr(getattr(error, 'response', None), 'status_code', None)
            text = f'The logs could not be loaded{f" ({code})" if code else ""}. Please try again later.'
        except (OSError, ValueError, KeyError, TypeError) as error:
            app.logger.warning('logs of %s: %s', name, error)
            text = 'The logs could not be loaded. Please try again later.'
        finally:
            log_lock.release()
        saved_logs[name] = (time.time(), text)
    return f'{name}, {bot["name"]}\nLast 100 lines, times are in UTC\n\n{text}\n', 200, plain


@app.get('/trial/<name>')
def trial(name):
    if 'brfa' not in tasks.get(name, {}) or not {'edits', 'days'} & set(tasks[name]):
        abort(404)
    plain = {'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-cache'}
    at, text = saved_diffs.get(name, (0, None))
    if time.time() - at > 300:
        if not log_lock.acquire(blocking=False):
            return 'Loading...', 503, {**plain, 'Refresh': '2'}
        try:
            text = load_diffs(name)
            saved_diffs[name] = (time.time(), text)
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            app.logger.warning('diffs of %s: %s', name, error)
            text = 'The edits could not be loaded. Please try again later.'
        finally:
            log_lock.release()
    return f'{text}\n', 200, plain


@app.get('/healthz')
def health():
    return 'ok'


@app.get('/favicon.ico')
def favicon():
    return send_from_directory(app.static_folder, 'logo.svg')


# old links
@app.get('/<path:path>')
def moved(path):
    for _, old, url in bot['moved']:
        if old and path.strip('/').lower() == old:
            return redirect(url)
    abort(404)


@app.after_request
def add_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    return response
