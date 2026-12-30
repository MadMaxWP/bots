"""Runs a script and stops it when it has saved enough edits, for bot trials.

The count stays in the home of the tool, so it goes on over all runs.
"""
import os
import runpy
import sys
from pathlib import Path

from pywikibot.data.api import Request

name, limit, script = sys.argv[1], int(sys.argv[2]), sys.argv[3]
file = Path(os.environ['TOOL_DATA_DIR'], 'trials', name)
done = int(file.read_text()) if file.exists() else 0
actions = {'edit', 'move', 'upload', 'rollback', 'delete', 'protect', 'patrol', 'pagetriageaction', 'markfortranslation'}
submit = Request.submit


def counted(request):
    global done
    if request.action not in actions:
        return submit(request)
    if done >= limit:
        sys.exit(f'{name}: {done} edits done, the limit is {limit}')
    result = submit(request)
    # an edit that changed nothing does not count
    if request.action != 'edit' or 'newrevid' in result.get('edit', {}):
        done += 1
        file.parent.mkdir(exist_ok=True)
        file.write_text(str(done))
    return result


if done >= limit:
    print(f'{name}: {done} edits done, the limit is {limit}')
    sys.exit()
Request.submit = counted
sys.argv = sys.argv[3:]
runpy.run_path(script, run_name='__main__')
