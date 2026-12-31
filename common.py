"""For start.py and the homepage: stars over private things in logs, and messages on Discord."""
import json
import os
import re
import urllib.request

# passwords and tokens of the tool
secrets = sorted(
    (value for name, value in os.environ.items() if len(value) > 5 and re.search('TOKEN|KEY|PASSWORD|SECRET|WEBHOOK|_USER$', name)),
    key=len, reverse=True,
)
private = [
    # discord webhooks
    re.compile(r'https?://[^\s/]*discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\S+'),
    # token=..., password: ... and so on
    re.compile(r'''(?i)(?:token|password|passwd|secret|api_?key|authorization|cookie)['"]?\s*[=:]\s*\S.*'''),
    # long random strings
    re.compile(r'\b[0-9a-fA-F]{32,}\b'),
    # name of a bot password, like Bot@name
    re.compile(r'(?<=[Bb]ot)(?: I+)?@[^\s\'",]+'),
    # email
    re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+'),
    # ip
    re.compile(r'(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.]*\d)'),
    re.compile(r'(?i)(?<!\w)(?:[0-9a-f]{1,4}:){3,7}[0-9a-f:]*'),
    # discord id
    re.compile(r'\b\d{17,20}\b'),
]


names = {'edit': 'edit', 'pagetriageaction': 'review', 'markfortranslation': 'mark'}


# {'edit': 3} is 3 edits
def in_words(made):
    return ', '.join(f'{count} {names.get(action, action)}{"" if count == 1 else "s"}' for action, count in made.items())


def hide(text):
    for value in secrets:
        text = text.replace(value, '***')
    for rule in private:
        text = rule.sub('***', text)
    return text


# goes to the channel of ALERT_WEBHOOK, or nowhere if the tool doesn't have it
def alert(text):
    if not os.environ.get('ALERT_WEBHOOK'):
        return
    request = urllib.request.Request(
        os.environ['ALERT_WEBHOOK'],
        data=json.dumps({'content': text[:1900], 'allowed_mentions': {'parse': []}}).encode(),
        headers={'Content-Type': 'application/json', 'User-Agent': 'DreamRimmer bot (https://meta.wikimedia.org/wiki/User:Max)'},
    )
    try:
        urllib.request.urlopen(request, timeout=10).close()
    except (OSError, ValueError) as error:
        print('could not send the alert:', type(error).__name__, flush=True)
