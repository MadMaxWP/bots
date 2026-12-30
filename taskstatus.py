import os
from datetime import datetime, timezone
from pathlib import Path

import pymysql
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

home = Path(os.environ['TOOL_DATA_DIR'])
tool = home.name

response = requests.get(
    f'https://api.svc.tools.eqiad1.wikimedia.cloud:30003/jobs/v1/tool/{tool}/jobs',
    params={'include_unset': 'true'},
    cert=(str(home / '.toolskube/client.crt'), str(home / '.toolskube/client.key')),
    verify=False,
    timeout=30,
)
response.raise_for_status()

now = datetime.now(timezone.utc).replace(tzinfo=None)
rows = []
for job in response.json()['jobs']:
    status = job.get('status') or {}
    # always running jobs have no last or next run
    last_run, next_run = [
        datetime.fromisoformat(status[key]).replace(tzinfo=None) if status.get(key) else None
        for key in ('previous_schedule', 'next_schedule')
    ]
    rows.append((
        tool, job['name'], job.get('job_type'), job.get('status_short', status.get('short')),
        last_run, next_run, job.get('schedule'), now,
    ))

# toolforge.toolsdb() would log in as this tool, we need the maxtools login
db = pymysql.connect(
    host='tools.db.svc.wikimedia.cloud',
    database='s58018__maxtools_p',
    read_default_file=str(home / '.maxtools.cnf'),
    charset='utf8mb4',
)
with db, db.cursor() as cursor:
    cursor.execute('DELETE FROM task_status WHERE tool_name = %s', (tool,))
    cursor.executemany(
        'INSERT INTO task_status (tool_name, job_name, job_type, status, last_activity, next_run, schedule, updated_at)'
        ' VALUES (%s, %s, %s, %s, %s, %s, %s, %s)',
        rows,
    )
    db.commit()
print(tool, len(rows), 'jobs updated')
