"""Run a bot script without saving anything, and show what it would change.

python scripts/trial.py baranbot/python/afd.py
"""
import difflib
import os
import re
import runpy
import sys
from collections import Counter
from pathlib import Path

script = Path(sys.argv[1]).resolve()
root = Path(__file__).resolve().parent.parent
if script.parent.relative_to(root).as_posix() not in ('baranbot/python', 'galaxybots/python', 'barantask/python'):
    sys.exit('only for the scripts in the python folder of a bot')

os.environ.setdefault('TOOL_DATA_DIR', str(Path.home()))
os.environ.setdefault('PYWIKIBOT_DIR', os.environ['TOOL_DATA_DIR'])

import pywikibot
from pywikibot.page import BasePage
from pywikibot.site import APISite

out = Path(os.environ['TOOL_DATA_DIR'], f'trial-{script.stem}.txt').open('w', encoding='utf-8')
real_request = APISite.simple_request
counts = {'pages': 0, 'actions': 0}


def save(page, summary=None, *args, **kwargs):
    now = pywikibot.Page(page.site, page.title()).text
    new = page.text.rstrip()
    lines = list(difflib.unified_diff(now.splitlines(), new.splitlines(), 'now', 'new', lineterm='', n=0))
    added = sum(line.startswith('+') for line in lines[2:])
    removed = sum(line.startswith('-') for line in lines[2:])
    counts['pages'] += 1
    if not kwargs.get('force') and not page.botMayEdit():
        summary = 'BOTS NOT ALLOWED HERE, the real run stops with an error'
    # the same lines without their row number, so a new order does not count as a change
    old_rows, new_rows = [
        Counter(re.sub(r'^\|\|? ?\d+ \|\|', '', line).strip() for line in text.splitlines()) for text in (now, new)
    ]
    gone, came = list((old_rows - new_rows).elements()), list((new_rows - old_rows).elements())
    print(f'{page.title()}: +{added} -{removed} lines, +{len(came)} -{len(gone)} without the order | {summary}')
    for sign, rows in (('-', gone), ('+', came)):
        for row in rows[:15]:
            print(f'    {sign} {row[:200]}')
    print(f'\n##### {page.title()}\nsummary: {summary}\n\nwithout the order:', *(f'- {row}' for row in gone), *(f'+ {row}' for row in came),
          '\nall changes:', *lines, sep='\n', file=out, flush=True)


def simple_request(site, **kwargs):
    if kwargs['action'] == 'query':
        return real_request(site, **kwargs)
    kwargs.pop('token', None)
    counts['actions'] += 1
    print('would do', kwargs)
    print('\n##### would do', kwargs, file=out, flush=True)
    return NoRequest()


class NoRequest:
    def submit(self):
        return {}


# the second lock, pywikibot itself does not write either
pywikibot.config.simulate = True
BasePage.save = save
APISite.simple_request = simple_request
Path.write_text = lambda path, *args, **kwargs: print('would write', path)

try:
    runpy.run_path(str(script), run_name='__main__')
finally:
    print(f'\nnothing was saved. {counts["pages"]} pages, {counts["actions"]} other actions, full changes in {out.name}')
