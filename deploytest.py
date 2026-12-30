from datetime import datetime, timezone

print('it works', datetime.now(timezone.utc).isoformat(timespec='seconds'))
