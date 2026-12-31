import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import plan


class PlanTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        for code, file in (('a/py', 'requirements.txt'), ('a/php', 'composer.json'), ('a/js', 'package.json')):
            (self.base / code).mkdir(parents=True)
            (self.base / code / file).touch()
        (self.base / 'a/py/requirements.txt').write_text('pywikibot==11\n')

    def load(self, text):
        (self.base / 'tasks.yaml').write_text(text)
        return plan.load(self.base)

    def test_config(self):
        tasks = self.load('''
a:
  switch: https://w.org/wiki/User:A/All
  one: {enabled: true, code: a/py, run: python one.py, schedule: "@hourly"}
  two: {enabled: true, code: a/py, run: python two.py, schedule: "@daily", edits: 100, days: 7, max_edits: 50}
  three: {enabled: true, code: a/js, run: node three.js, about: Third., port: 8000, publish: /}
  four: {enabled: true, code: a/py, run: python four.py x, switch: https://w.org/wiki/User:A/B}
  quiet: {enabled: false}
''')['a']
        parts = plan.config('a', tasks, ['gone', 'one', 'quiet'], 'me/bots', self.base)['components']
        self.assertEqual(list(parts), ['cleaner', 'one', 'two', 'three', 'four'])
        self.assertEqual(parts['cleaner']['run']['command'], 'python cleaner.py gone quiet')
        self.assertEqual(parts['one']['build']['ref'], 'build/a-py')
        self.assertEqual(parts['one']['run']['command'], 'env PYWIKIBOT_DIR=/data/project/a python start.py --name one --timeout 21600 one.py')
        self.assertEqual(parts['three']['run'], {'command': 'node three.js', 'mount': 'all', 'port': 8000, 'publish': '/'})
        self.assertEqual(parts['two']['run']['command'], 'env PYWIKIBOT_DIR=/data/project/a python start.py --name two --edits 100 --days 7 --max-edits 50 --timeout 21600 two.py')
        self.assertEqual(parts['one']['run']['timeout'], 21600)
        self.assertNotIn('timeout', parts['three']['run'])
        self.assertTrue(parts['four']['run']['command'].endswith(
            'python start.py --name four --switch https://w.org/wiki/User:A/All --switch https://w.org/wiki/User:A/B --always four.py x'
        ))
        self.assertEqual(parts['two']['build'], {'reuse_from': 'one'})
        self.assertEqual(parts['three']['component_type'], 'continuous')

    def test_bad(self):
        for task in (
            'Afd: {enabled: false}',
            'off: {enabled: false}',
            'switch: User:A/B',
            'x: {enabled: true, code: a/py, run: python x.py, schedule: "@daily", max_edits: 0}',
            'cleaner: {enabled: false}',
            'x: {enabled: "yes"}',
            'x: {enabled: true}',
            'x: {enabled: true, code: a/no, run: x}',
            'x: {enabled: true, code: ../a, run: x}',
            'x: {enabled: true, code: a/py, run: x, timeout: 5}',
            'x: {enabled: false, shedule: "@daily"}',
            'x: {enabled: true, code: a/py, run: x, publish: /}',
            'x: {enabled: true, code: a/py, run: x, logs: "no"}',
            'x: {enabled: true, code: a/py, run: python x.py, schedule: "@daily", edits: many}',
            'x: {enabled: true, code: a/py, run: python x.py, schedule: "@daily", days: week}',
            'x: {enabled: true, code: a/py, run: python x.py, days: 7}',
            'x: {enabled: true, code: a/py, run: python x.py, switch: User:A/B}',
            'x: {enabled: true, code: a/js, run: node x.js, switch: "https://w.org/wiki/A"}',
            'x: {enabled: true, code: a/js, run: node x.js, schedule: "@daily", edits: 100}',
            'x: {enabled: true, code: a/py, run: x, port: 8000, schedule: "@daily"}',
            'x: {enabled: true, code: a/py, run: x, page: w:Main Page}',
            'x: {enabled: true, code: a/py, run: x, brfa: DreamRimmer bot 10}',
            'x: {enabled: true, code: a/py, run: x, brfa: exemptt}',
        ):
            with self.subTest(task), self.assertRaises(plan.BadTasks):
                self.load('a:\n  ' + task)

    def test_real_file(self):
        plan.codes(plan.load())
