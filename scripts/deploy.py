import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

import yaml

api = os.environ.get('TOOLFORGE_API', 'https://api.svc.toolforge.org')
pause = float(os.environ.get('PAUSE', 15))


def call(url, token, body=None):
    request = urllib.request.Request(f'{url}?token={token}', headers={'User-Agent': 'bots-deploy'})
    if body is not None:
        request.data = json.dumps(body).encode()
        request.add_header('Content-Type', 'application/json')
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.load(response)['data']
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode(errors='replace').replace(token, '***')


def short(config):
    return {name: (part['run'].get('command'), part['run'].get('schedule')) for name, part in config['components'].items()}


def deploy(tool, token, want, message):
    url = f'{api}/components/v1/tool/{tool}/deployment'
    for _ in range(40):
        status, data = call(url, token, {'description': message})
        if status == 409:
            print(tool, 'another deploy is running, waiting')
            time.sleep(pause)
            continue
        if status != 200:
            print(tool, 'failed:', status, data)
            return False
        done = wait(tool, f'{url}/{data["deploy_id"]}', token)
        # github can serve the old file for some minutes
        if short(data['tool_config']) != short(want):
            print(tool, 'got the old settings, trying again')
            time.sleep(pause * 2)
            continue
        return done
    print(tool, 'gave up')
    return False


def wait(tool, url, token):
    for _ in range(240):
        time.sleep(pause)
        status, data = call(url, token)
        if status != 200:
            print(tool, 'status', status)
            continue
        if data['status'] in ('pending', 'running', 'cancelling'):
            continue
        print(tool, data['status'])
        for name, run in data['runs'].items():
            print(' ', name, run['run_status'], run.get('run_long_status', ''))
        if data['status'] != 'successful':
            print(' ', data.get('long_status', ''))
        return data['status'] == 'successful'
    print(tool, 'took too long')
    return False


def main():
    subprocess.run(['git', 'fetch', '-q', 'origin', 'deploy'], check=True)
    message = subprocess.check_output(['git', 'log', '-1', '--format=%h %s'], text=True).strip()
    files = subprocess.check_output(['git', 'ls-tree', '--name-only', 'FETCH_HEAD'], text=True).split()
    good = True
    for file in files:
        if not file.endswith('.yaml'):
            continue
        tool = file.removesuffix('.yaml')
        secret = tool.upper().replace('-', '_') + '_TOKEN'
        token = os.environ.get(secret)
        if not token:
            print(tool, f'skipped, no {secret} secret')
            continue
        want = yaml.safe_load(subprocess.check_output(['git', 'show', f'FETCH_HEAD:{file}'], text=True))
        good = deploy(tool, token, want, message) and good
    sys.exit(not good)


main()
