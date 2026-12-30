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

5. In trial? Add `edits: 100` or `days: 7`. It stops after 100 edits, or 7 days after its first run. Remove the line when approved.
6. Push, then see `toolforge jobs logs mytask` after the first run.

`schedule` is in UTC. Leave out `schedule` and `retry` if it runs all the time, and `page` if there is none.

## Stop or remove a task

Set `enabled: false`, or delete it from `tasks.yaml`. The job goes away in about 10 minutes.

On-wiki, anyone can stop a task by writing `false` on its `switch` page. The task runs if the page doesn't exist, is empty or says `true`.

## Run by hand

A task: `toolforge jobs restart mytask`

A script that is not in `tasks.yaml`:

    toolforge jobs run once --image tool-baranbot/afd:latest --mount all --command "env PYWIKIBOT_DIR=$HOME python script.py"

`afd` is the first enabled task of that folder. For galaxybots it's `tool-galaxybots/afcreports`, for barantask `tool-barantask/trwikisandbox`.

## New wiki on the homepage

Add a line to `wikis` of the bot in `shared/web/app.py`:

    'Hindi Wikipedia': 'hi.wikipedia.org',

## Logs on the homepage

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
