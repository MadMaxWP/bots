import hashlib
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
    return response.json()


def load_jobs():
    return {job['name']: job for job in ask(f'/jobs/v1/tool/{tool}/jobs', include_unset='true')['jobs']}


def clean(text):
    for value in hidden:
        text = text.replace(value, '***')
    return secret_like.sub('***', text)[:1000]


# last 100 lines of a job, dbreports runs only once a week
def load_logs(name):
    since = (date.today() - timedelta(days=14)).isoformat()
    found = ask(f'/logs/v1/tool/{tool}/job/{name}/logs', lines=100, direction='newest_first', since=since)
    return [{'at': line['datetime'], 'text': clean(line['message'])} for line in reversed(found['data']['logs'][:100])]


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


def has_logs(name):
    return show_logs and bot['logs'] and tasks.get(name, {}).get('logs', True)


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


@app.get('/api/logs/<name>')
def logs(name):
    if not has_logs(name) or (name not in tasks and name not in (live_jobs()[1] or {})):
        abort(404)
    at, lines = saved_logs.get(name, (0, None))
    if time.time() - at > 30:
        # one at a time, so many visitors can't block the page. the browser asks again
        if not log_lock.acquire(blocking=False):
            return jsonify(error='Busy, please try again.'), 503
        try:
            at, lines = saved_logs.get(name, (0, None))
            if time.time() - at > 30:
                lines = load_logs(name)
        except (requests.RequestException, OSError, ValueError, KeyError, TypeError) as error:
            app.logger.warning('could not load the logs of %s: %s', name, error)
            lines = [] if getattr(getattr(error, 'response', None), 'status_code', None) == 404 else None
        finally:
            log_lock.release()
        saved_logs[name] = (time.time(), lines)
    if lines is None:
        return jsonify(error='Toolforge did not answer.'), 502
    return jsonify(lines=lines)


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
