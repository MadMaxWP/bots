import re
from pathlib import Path

import yaml

root = Path(__file__).resolve().parent.parent
name_rule = re.compile(r'[a-z0-9]([-a-z0-9]*[a-z0-9])?([.][a-z0-9]([-a-z0-9]*[a-z0-9])?)*')
switch_rule = re.compile(r'https://[a-z0-9.-]+/wiki/[^\s\'"]+')
languages = {'requirements.txt': 'python', 'composer.json': 'php', 'package.json': 'node'}
allowed = {
    'enabled', 'about', 'page', 'code', 'run', 'schedule', 'mount', 'memory', 'cpu', 'emails', 'timeout', 'retry',
    'replicas', 'port', 'publish', 'health_check_http', 'edits', 'days', 'max_edits', 'logs', 'switch', 'brfa',
}
# a stuck job would keep the next runs from starting
longest = 6 * 3600
only_scheduled = {'timeout', 'retry'}
only_continuous = {'replicas', 'port', 'publish', 'health_check_http'}


class BadTasks(Exception):
    pass


def check_task(tool, name, task, base):
    where = f'{tool}/{name}'
    if name == 'cleaner':
        raise BadTasks(f'{where}: the name cleaner is taken')
    if not isinstance(name, str) or len(name) > 52 or not name_rule.fullmatch(name):
        raise BadTasks(f'{where}: use small letters, numbers, - and . only, 52 at most')
    if not isinstance(task, dict):
        raise BadTasks(f'{where}: nothing is set')
    if unknown := set(task) - allowed:
        raise BadTasks(f'{where}: unknown {", ".join(sorted(unknown))}')
    if not isinstance(task.get('enabled'), bool):
        raise BadTasks(f'{where}: enabled must be true or false')
    if not task['enabled'] and 'code' not in task:
        return
    for key in ('code', 'run'):
        if not isinstance(task.get(key), str) or not task[key].strip():
            raise BadTasks(f'{where}: {key} is missing')
    if 'schedule' not in task and only_scheduled & set(task):
        raise BadTasks(f'{where}: timeout and retry need a schedule')
    if 'schedule' in task and (wrong := only_continuous & set(task)):
        raise BadTasks(f'{where}: {", ".join(sorted(wrong))} is not for scheduled tasks')
    if not isinstance(task.get('logs', True), bool):
        raise BadTasks(f'{where}: logs must be true or false')
    if 'publish' in task and 'port' not in task:
        raise BadTasks(f'{where}: publish needs a port')
    if not str(task.get('page', 'https://')).startswith('https://'):
        raise BadTasks(f'{where}: page must be a full link')
    check_code(where, task['code'], base)
    if 'switch' in task:
        if not switch_rule.fullmatch(str(task['switch'])):
            raise BadTasks(f'{where}: switch must be the full link of a page')
        if not task['run'].startswith('python '):
            raise BadTasks(f'{where}: switch only works for python')
    if 'brfa' in task and task['brfa'] != 'exempt' and not switch_rule.fullmatch(str(task['brfa'])):
        raise BadTasks(f'{where}: brfa must be the full link of a page, or exempt')
    if 'days' in task:
        if 'schedule' not in task:
            raise BadTasks(f'{where}: days needs a schedule')
        if type(task['days']) is not int or task['days'] < 1:
            raise BadTasks(f'{where}: days must be a number')
        if not task['run'].startswith('python ') or task.get('mount', 'all') != 'all':
            raise BadTasks(f'{where}: days only works for python with mount all')
    for key in ('edits', 'max_edits'):
        if key not in task:
            continue
        if 'schedule' not in task:
            raise BadTasks(f'{where}: {key} needs a schedule')
        if type(task[key]) is not int or task[key] < 1:
            raise BadTasks(f'{where}: {key} must be a number')
        if not task['run'].startswith('python ') or not uses_pywikibot(base / task['code']) or task.get('mount', 'all') != 'all':
            raise BadTasks(f'{where}: {key} only works for pywikibot scripts with mount all')


def check_code(where, code, base):
    folder = (base / code).resolve()
    if not folder.is_relative_to(base.resolve()) or folder == base.resolve() or not folder.is_dir():
        raise BadTasks(f'{where}: no folder {code}')
    found = {language for file, language in languages.items() if (folder / file).exists()}
    if not found:
        raise BadTasks(f'{where}: {code} needs requirements.txt, composer.json or package.json')
    if {'python', 'php'} <= found:
        raise BadTasks(f'{where}: python and php can not share a folder')


def load(base=root):
    tools = yaml.safe_load((base / 'tasks.yaml').read_text())
    if not isinstance(tools, dict) or not tools:
        raise BadTasks('tasks.yaml is empty')
    for tool, tasks in tools.items():
        if tasks is None:
            tools[tool] = tasks = {}
        # stops all tasks of the tool that have a switch of their own
        switch = tasks.pop('switch', None)
        if switch is not None and not switch_rule.fullmatch(str(switch)):
            raise BadTasks(f'{tool}: switch must be the full link of a page')
        for name, task in (tasks or {}).items():
            check_task(tool, name, task, base)
            if switch and 'switch' in task:
                task['main_switch'] = switch
        if sum(task['enabled'] and 'publish' in task for task in (tasks or {}).values()) > 1:
            raise BadTasks(f'{tool}: only one task can have publish')
    return tools


def branch(code):
    return 'build/' + code.replace('/', '-')


def codes(tools):
    used = {task['code'] for tasks in tools.values() for task in tasks.values() if task['enabled']}
    used.add('cleaner')
    names = [branch(code) for code in used]
    if len(names) != len(set(names)):
        raise BadTasks('two code folders end up with the same branch name')
    return sorted(used)


# python tasks go through start.py
def starter(task):
    return task.get('run', '').startswith('python ')


def uses_pywikibot(folder):
    file = folder / 'requirements.txt'
    return file.exists() and 'pywikibot' in file.read_text().lower()


def config(tool, tasks, known, repo, base=root):
    on = {name: task for name, task in tasks.items() if task['enabled']}
    remove = sorted(set(known) - set(on))
    # first, so a task that is back on is off the list before it starts
    components = {
        'cleaner': {
            'component_type': 'scheduled',
            'build': {'repository': f'https://github.com/{repo}', 'ref': branch('cleaner')},
            'run': {
                'command': ' '.join(['python', 'cleaner.py', *remove]),
                'schedule': '*/5 * * * *',
                'mount': 'all',
                'timeout': 240,
                'emails': 'none',
            },
        }
    }
    builders = {}
    for name, task in on.items():
        if task['code'] in builders:
            build = {'reuse_from': builders[task['code']]}
        else:
            build = {'repository': f'https://github.com/{repo}', 'ref': branch(task['code'])}
            builders[task['code']] = name
        run = {'command': task['run'], 'mount': task.get('mount', 'all')}
        if starter(task):
            extra = ''
            for key in ('main_switch', 'switch'):
                if key in task:
                    extra += f' --switch {task[key]}'
            if 'edits' in task:
                extra += f' --edits {task["edits"]}'
            if 'days' in task:
                extra += f' --days {task["days"]}'
            if 'max_edits' in task:
                extra += f' --max-edits {task["max_edits"]}'
            if 'schedule' in task:
                extra += f' --timeout {task.get("timeout", longest)}'
            else:
                extra += ' --always'
            run['command'] = f'python start.py --name {name}{extra} {task["run"].removeprefix("python ")}'
        # the login stays in user-config.py in the tool's home
        if run['mount'] == 'all' and uses_pywikibot(base / task['code']):
            run['command'] = f'env PYWIKIBOT_DIR=/data/project/{tool} {run["command"]}'
        for key in (
            'schedule', 'memory', 'cpu', 'emails', 'timeout', 'retry', 'replicas', 'port', 'publish', 'health_check_http',
        ):
            if key in task:
                run[key] = str(task[key]) if key in ('memory', 'cpu') else task[key]
        kind = 'scheduled' if 'schedule' in task else 'continuous'
        if kind == 'scheduled':
            run.setdefault('timeout', longest)
        components[name] = {'component_type': kind, 'build': build, 'run': run}
    return {
        'config_version': 'v1',
        'source_url': f'https://raw.githubusercontent.com/{repo}/deploy/{tool}.yaml',
        'components': components,
    }


if __name__ == '__main__':
    for tool, tasks in load().items():
        print(tool, 'on:', ' '.join(name for name, task in tasks.items() if task['enabled']) or 'nothing')
