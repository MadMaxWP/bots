import hashlib
import os
import secrets
import threading
import time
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

bots = {
    'baranbot': {
        'name': 'DreamRimmer bot',
        'wikis': {'English Wikipedia': 'en.wikipedia.org', 'Meta-Wiki': 'meta.wikimedia.org'},
        'moved': [('Anti-vandalism statistics', '', f'{maxtools}/tools/avs/')],
    },
    'galaxybots': {
        'name': 'DreamRimmer bot II',
        'wikis': {'English Wikipedia': 'en.wikipedia.org'},
        'moved': [
            ('G13 eligible drafts', 'g13reports', f'{maxtools}/reports/g13/'),
            ('IP range calculator', 'iprangecalculator', f'{maxtools}/tools/ip-range-calculator/'),
        ],
    },
    'barantask': {
        'name': 'DreamRimmer bot III',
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


def load_jobs():
    response = requests.get(
        os.environ.get('JOBS_API', 'https://api.svc.tools.eqiad1.wikimedia.cloud:30003') + f'/jobs/v1/tool/{tool}/jobs',
        params={'include_unset': 'true'},
        cert=(str(home / '.toolskube/client.crt'), str(home / '.toolskube/client.key')),
        verify=False,
        timeout=20,
    )
    response.raise_for_status()
    return {job['name']: job for job in response.json()['jobs']}


# asks toolforge once a minute at most, however many people have the page open
def live_jobs():
    with lock:
        if time.time() - last['at'] > 60:
            last['at'] = time.time()
            try:
                last['jobs'] = load_jobs()
            except (requests.RequestException, OSError, ValueError, KeyError) as error:
                app.logger.warning('could not load the jobs: %s', error)
                last['jobs'] = None
        return last['at'], last['jobs']


def make_row(name, job):
    task = tasks.get(name, {})
    status = (job or {}).get('status') or {}
    code = task.get('code', 'cleaner' if name == 'cleaner' else '')
    script = next((word for word in task.get('run', '').split() if word.endswith(('.py', '.php', '.js'))), '')
    return {
        'name': name,
        'about': task.get('about', 'Deletes the jobs of removed tasks.' if name == 'cleaner' else ''),
        'page': task.get('page', ''),
        'code': f'{source}/tree/main/{code}/{script}'.rstrip('/') if code else '',
        'own': bool(task) and not code.startswith('shared/'),
        'schedule': (job or {}).get('schedule') or task.get('schedule', ''),
        'status': status.get('short') or '',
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
    names = [*tasks, *sorted(set(found or {}) - set(tasks))]
    return jsonify(checked=int(checked), live=found is not None, jobs=[make_row(name, (found or {}).get(name)) for name in names])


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
