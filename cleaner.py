import os
import sys
import time
from pathlib import Path

from toolforge_weld.api_client import ToolforgeClient
from toolforge_weld.config import load_config
from toolforge_weld.kubernetes_config import Kubeconfig

home = Path(os.environ['TOOL_DATA_DIR'])
tool = home.name
client = ToolforgeClient(
    server=load_config('jobs').api_gateway.url,
    kubeconfig=Kubeconfig.load(home / '.kube/config'),
    user_agent='bots-cleaner',
)
jobs = f'/jobs/v1/tool/{tool}/jobs'
remove = {name for name in sys.argv[1:] if name.strip() and name != 'cleaner'}

# old jobs that were not made from this repo use other images, leave them alone
found = {job['name'] for job in client.get(jobs)['jobs'] if job['imagename'].startswith(f'tool-{tool}/')} & remove
if not found:
    sys.exit()

# a deploy can be going on, with a new list for this job. wait for it and only
# delete what is on the new list too
time.sleep(150)
current = {job['name']: job for job in client.get(jobs)['jobs']}
wanted = set((current['cleaner'].get('cmd') or '').split())
for name in sorted(found & wanted & set(current)):
    if current[name]['imagename'].startswith(f'tool-{tool}/'):
        client.delete(f'{jobs}/{name}')
        print('deleted', name)
