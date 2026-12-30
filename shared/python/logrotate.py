import gzip
import os
import shutil
from pathlib import Path

home = Path(os.environ['TOOL_DATA_DIR'])
max_size = 5 * 1024 * 1024

for log in [*home.glob('*.*'), *home.glob('logs/*.*')]:
    if log.suffix not in ('.out', '.err', '.log') or log.is_symlink() or log.stat().st_size < max_size:
        continue
    # keep 3 old copies, 1 is the newest
    for number in (2, 1):
        old = log.with_name(f'{log.name}.{number}.gz')
        if old.exists():
            old.replace(log.with_name(f'{log.name}.{number + 1}.gz'))
    with log.open('rb') as source, gzip.open(f'{log}.1.gz', 'wb') as target:
        shutil.copyfileobj(source, target)
    # empty it and not delete it, a running job may still write here
    os.truncate(log, 0)
    print('rotated', log.name)
