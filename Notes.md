# Notes

## New task

1. Put the script in the folder of the bot, like `baranbot/python`. If it runs all the time, give it its own folder.
2. New package? Add it to `requirements.txt` in that folder.
3. New wiki? Add it to `user-config.py` in the home of the tool.
4. Add the task to `tasks.yaml`:

```yaml
  mytask:
    enabled: true
    about: What it does, for the homepage.
    page: https://en.wikipedia.org/wiki/Page_it_updates
    switch: https://en.wikipedia.org/wiki/User:DreamRimmer_bot/Switch/mytask
    code: baranbot/python
    run: python mytask.py
    schedule: "20 * * * *"
    emails: onfailure
    retry: 1
```

5. In trial? Add `edits: 100` or `days: 7`. It stops after 100 edits, or 7 days after its first run. Add `brfa` with the full link too, then the homepage shows what is left and a list of the edits to paste there. It finds them by the BRFA link in the summary. Edits on English Wikipedia get the `bot trial` tag. Remove both lines when approved.
6. Always the same few pages? Add `max_edits: 10`, and a run that makes more edits is stopped. Not for tasks that can get a backlog.
7. Push, then see its logs on the homepage after the first run.

`schedule` is in UTC. Leave out `schedule` and `retry` if it runs all the time, and `page` if there is none.

## Stop or remove a task

Set `enabled: false`, or delete it from `tasks.yaml`. The job goes away in about 10 minutes.

On-wiki, anyone can stop a task by writing `false` on its `switch` page. The task runs if the page doesn't exist, is empty or says `true`. The `switch` at the top of each bot stops all its tasks.

## Alerts on Discord

A message comes when a task fails twice in a row, runs too long, reaches `max_edits` or doesn't start. It needs a webhook, once in each tool:

    toolforge envvars create ALERT_WEBHOOK

## Run by hand

A task: `toolforge jobs restart mytask`

A script that is not in `tasks.yaml`:

    toolforge jobs run once --image tool-baranbot/afd:latest --mount all --command "env PYWIKIBOT_DIR=$HOME python script.py"

`afd` is the first enabled task of that folder. For galaxybots it's `tool-galaxybots/afcreports`, for barantask `tool-barantask/trwikisandbox`.

## New wiki on the homepage

Add a line to `wikis` of the bot in `shared/web/app.py`:

    'Hindi Wikipedia': 'hi.wikipedia.org',

## Logs on the homepage

Each run ends with a line that says `done` or `failed`. Bots that run all the time only show `running` and the kind of error. Passwords, tokens, emails, IPs and Discord IDs are shown as `***`, the rules are in `scripts/common.py`. The logs are public, so scripts should not print anything else that is private.

To hide them everywhere set `show_logs = False` in `shared/web/app.py`, for one bot set its `'logs': False` there, and for one task add `logs: false` in `tasks.yaml`.

## New tool

1. `tasks.yaml`: add the tool with its tasks, and copy `web` and `logrotate` from another one.
2. `shared/web/app.py`: add it to `bots`.
3. `.github/workflows/deploy.yml`: add `NEWTOOL_TOKEN` next to the others.
4. `settings.py` in maxtools: add it to `bots`.
5. In the home of the tool: `user-config.py` and its password file.
6. Push. The tool is skipped this time, but its config is made.
7. In the tool: `curl https://raw.githubusercontent.com/MadMaxWP/bots/deploy/NEWTOOL.yaml | toolforge config create`
8. In the tool: `toolforge deploy token create`, and save the token on GitHub as the secret `NEWTOOL_TOKEN`.
9. Run the deploy again from the Actions tab.

## Credits

`afd.py` is based on Mathbot by Oleg Alexandrov, and `redirectpatroller.py` on DannyS712 bot III by DannyS712.
