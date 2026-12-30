import os
import sys
from pathlib import Path

from toolforge_weld.api_client import ToolforgeClient
from toolforge_weld.config import load_config
from toolforge_weld.kubernetes_config import Kubeconfig

home = Path(os.environ['TOOL_DATA_DIR'])
tool = home.name
remove = {name for name in sys.argv[1:] if name.strip() and name != 'cleaner'}
if not remove:
    sys.exit()

client = ToolforgeClient(
    server=load_config('jobs').api_gateway.url,
    kubeconfig=Kubeconfig.load(home / '.kube/config'),
    user_agent='bots-cleaner',
)
jobs = f'/jobs/v1/tool/{tool}/jobs'
for job in client.get(jobs)['jobs']:
    # old jobs that were not made from this repo use other images, leave them alone
    if job['name'] in remove and job['imagename'].startswith(f'tool-{tool}/'):
        client.delete(f'{jobs}/{job["name"]}')
        print('deleted', job['name'])
