"""Run a bot script without saving anything, and show what it would change.

python scripts/trial.py baranbot/python/afd.py

With the time of an old edit it goes back to that moment, runs the script on the pages
as they were, and compares with what the bot really saved. Works for scripts without a database.

python scripts/trial.py baranbot/python/srparchive.py 2026-12-30T07:05:21Z
"""
import datetime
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
from pywikibot import pagegenerators
from pywikibot.exceptions import NoPageError
from pywikibot.page import BasePage
from pywikibot.site import APISite

out = Path(os.environ['TOOL_DATA_DIR'], f'trial-{script.stem}.txt').open('w', encoding='utf-8')
real_request = APISite.simple_request
counts = {'pages': 0, 'actions': 0}
past = {}


def text_at(page, moment):
    key = page.title(), moment
    if key not in past:
        fresh = pywikibot.Page(page.site, page.title())
        try:
            revision = next(iter(fresh.revisions(total=1, content=True, starttime=moment)), None)
        except NoPageError:
            revision = None
        past[key] = revision and (revision.text or '')
    return past[key]


def old_get(page, *args, **kwargs):
    text = text_at(page, before)
    if text is None:
        raise NoPageError(page)
    return text


def save(page, summary=None, *args, **kwargs):
    # in the past: the page a minute later, after the real edit
    now = (text_at(page, after) or '') if times else pywikibot.Page(page.site, page.title()).text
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
    if times and now.rstrip() == new:
        print(f'{page.title()}: SAME as the real edit | {summary}')
        return
    print(f'{page.title()}: +{added} -{removed} lines, +{len(came)} -{len(gone)} without the order | {summary}')
    for sign, rows in (('-', gone), ('+', came)):
        for row in rows[:15]:
            print(f'    {sign} {row[:200]}')
    print(f'\n##### {page.title()}\nsummary: {summary}\n\nwithout the order:', *(f'- {row}' for row in gone), *(f'+ {row}' for row in came),
          '\nall changes:', *lines, sep='\n', file=out, flush=True)


def simple_request(site, **kwargs):
    # these only read, everything else is blocked
    if kwargs['action'] in ('query', 'wbgetentities', 'sitematrix', 'parse', 'expandtemplates', 'compare'):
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

times = sys.argv[2:]
if times:
    BasePage.get = old_get
    pagegenerators.PreloadingGenerator = lambda pages, *args, **kwargs: pages
real_datetime = datetime.datetime

try:
    for time in times or [None]:
        if time:
            moment = pywikibot.Timestamp.fromISOformat(time)
            before, after = moment - datetime.timedelta(seconds=1), moment + datetime.timedelta(seconds=60)

            class OldTime(real_datetime):
                @classmethod
                def now(cls, tz=None):
                    then = real_datetime.fromisoformat(time.replace('Z', '+00:00'))
                    return then if tz else then.replace(tzinfo=None)

            datetime.datetime = OldTime
            print(f'\n{time}')
            print(f'\n\n========== {time}', file=out)
        try:
            runpy.run_path(str(script), run_name='__main__')
        except SystemExit as error:
            print('the script stopped early', error.code or '')
        finally:
            datetime.datetime = real_datetime
finally:
    print(f'\nnothing was saved. {counts["pages"]} pages, {counts["actions"]} other actions, full changes in {out.name}')
