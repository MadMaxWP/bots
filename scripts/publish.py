import json
import os
import subprocess
import tempfile

import yaml

import plan


def git(*args, stdin=None, env=None):
    return subprocess.run(
        ['git', *args], cwd=plan.root, input=stdin, env={**os.environ, **(env or {})},
        capture_output=True, text=True, check=True,
    ).stdout.strip()


def exists(ref):
    return subprocess.run(['git', 'rev-parse', '-q', '--verify', ref], cwd=plan.root, capture_output=True).returncode == 0


# makes a commit out of files without touching the checkout
def push(name, message, files, start=None):
    with tempfile.TemporaryDirectory() as folder:
        env = {'GIT_INDEX_FILE': f'{folder}/index'}
        git('read-tree', *([start] if start else ['--empty']), env=env)
        for path, text in files.items():
            blob = git('hash-object', '-w', '--stdin', stdin=text)
            git('update-index', '--add', '--cacheinfo', f'100644,{blob},{path}', env=env)
        tree = git('write-tree', env=env)
    remote = f'refs/remotes/origin/{name}'
    parent = []
    if exists(remote):
        if git('rev-parse', f'{remote}^{{tree}}') == tree:
            print(name, 'no change')
            return
        parent = ['-p', git('rev-parse', remote)]
    commit = git('commit-tree', tree, *parent, '-m', message)
    git('push', '-q', 'origin', f'{commit}:refs/heads/{name}')
    print(name, 'updated')


def main():
    repo = os.environ['GITHUB_REPOSITORY']
    tools = plan.load()
    git('fetch', '-q', '--prune', 'origin', '+refs/heads/*:refs/remotes/origin/*')
    message = git('log', '-1', '--format=%s')

    for code in plan.codes(tools):
        # toolforge wants a Procfile, the real commands are in tasks.yaml
        extra = {} if exists(f'HEAD:{code}/Procfile') else {'Procfile': 'nothing: true\n'}
        # the homepage shows the tasks
        if code == 'shared/web':
            extra['tasks.yaml'] = (plan.root / 'tasks.yaml').read_text()
            extra['common.py'] = (plan.root / 'scripts/common.py').read_text()
        if any(task.get('code') == code and plan.starter(task) for tasks in tools.values() for task in tasks.values()):
            for file in ('start.py', 'common.py'):
                extra[file] = (plan.root / 'scripts' / file).read_text()
        push(plan.branch(code), message, extra, f'HEAD:{code}')

    known = {}
    if exists('refs/remotes/origin/deploy'):
        known = json.loads(git('show', 'refs/remotes/origin/deploy:known.json'))
    files = {}
    for tool in tools.keys() | known.keys():
        tasks = tools.get(tool, {})
        known[tool] = sorted({*known.get(tool, []), *tasks})
        files[f'{tool}.yaml'] = yaml.safe_dump(plan.config(tool, tasks, known[tool], repo), sort_keys=False)
    files['known.json'] = json.dumps(known, indent=1, sort_keys=True) + '\n'
    push('deploy', message, files)


main()
