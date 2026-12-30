import hashlib
import json
import os
import re
import secrets
import threading
import time
from datetime import date, timedelta
from pathlib import Path

import requests
import urllib3
import yaml
from flask import Flask, abort, jsonify, redirect, render_template, send_from_directory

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

# publish.py puts a copy of tasks.yaml next to this file
tasks_file = next(path for path in (folder / 'tasks.yaml', folder.parent.parent / 'tasks.yaml') if path.exists())
tasks = {name: task for name, task in yaml.safe_load(tasks_file.read_text())[tool].items() if task['enabled']}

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

app = Flask(__name__)
# file times are all 1980 on the build service, so the links change with the files
version = hashlib.sha1(b''.join(path.read_bytes() for path in sorted((folder / 'static').iterdir()))).hexdigest()[:10]
lock = threading.Lock()
last = {'at': 0, 'jobs': None}
log_lock = threading.Lock()
saved_logs = {}

# passwords and tokens of the tool, never shown in logs
hidden = sorted(
    (value for name, value in os.environ.items() if len(value) > 5 and re.search('TOKEN|KEY|PASSWORD|SECRET|WEBHOOK|_USER$', name)),
    key=len, reverse=True,
)
secret_like = re.compile(
    r'https?://[^\s/]*discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\S+'
    r'|(?i:(?:token|password|passwd|secret|api_?key|authorization|cookie)[\'"]?\s*[=:]\s*)\S.*'
    r'|\b[0-9a-f]{32,}\b'
)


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


def clean(text):
    for value in hidden:
        text = text.replace(value, '***')
    return secret_like.sub('***', text)[:1000]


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
            app.logger.warning('logs of %s since %s: %s %s', name, since, error, clean(answer.text[:300]) if answer is not None else '')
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
    return [clean(line) for line in lines]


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
            last.update(at=time.time(), jobs=jobs)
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
    return {
        'name': name,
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


@app.get('/')
def index():
    nonce = secrets.token_urlsafe(16)
    data = {
        'tool': tool, 'name': bot['name'], 'source': source, 'logo': f'/static/logo.svg?{version}',
        'wikis': [{'name': name, 'url': f'https://{host}/wiki/'} for name, host in bot['wikis'].items()],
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
