# Notes

Things I forget. All tasks are in `tasks.yaml`, a push to main deploys by itself.

## New task

Script goes in `baranbot/python`, `galaxybots/python` or `barantask/python`. If it runs all the time it needs its own folder with `requirements.txt` and `.python-version`.

New package: add it to `requirements.txt` there, with the version.
New wiki: add it to `~/user-config.py` in the tool too.

Then in `tasks.yaml`:

```yaml
  mytask:
    enabled: true
    about: What it does, for the homepage.
    page: https://en.wikipedia.org/wiki/Page_it_updates
    switch: https://en.wikipedia.org/wiki/User:DreamRimmer_bot/Switch/mytask
    code: baranbot/python
    run: python mytask.py
    brfa: https://en.wikipedia.org/wiki/Wikipedia:Bots/Requests_for_approval/DreamRimmer_bot_11
    schedule: "20 * * * *"
    timeout: 3600
    emails: onfailure
    retry: 1
```

- `schedule` is UTC, so Indian time minus 5:30. No `schedule`, `timeout` and `retry` for one that runs all the time.
- `brfa: exempt` if it only edits userspace.
- `max_edits: 10` stops a run that edits more than that. Only for tasks with the same few pages every time, not where a backlog can come.
- `logs: false` hides its logs.

Push, then look at the homepage after the first run.

## Trial

Add `days: 7` or `edits: 100`, or both, it stops at whichever comes first. Days count from the first run.

- Summary must have the BRFA link, the list of edits is made from it.
- `bot trial` tag is added by itself on enwiki.
- Homepage shows what is left. The Edits link there gives the list to paste in the BRFA with `{{BotTrialComplete}}`.
- Extended: make the number bigger, it goes on from the old count.
- New trial from zero: delete `~/trials/mytask` and `~/trials/mytask.start` in the tool.
- Approved: remove `days` / `edits`, keep `brfa`.

On PAWS the tag has to be added by hand: `page.save(summary, tags='bot trial')`

## Stop something

- One task from the wiki: `false` on its switch page. Remove it to start again.
- All tasks of a bot: `false` on `User:DreamRimmer bot/Switch` on Meta, same for II and III.
- For longer: `enabled: false` and push. The job is gone in about 10 minutes.
- For ever: delete it from `tasks.yaml`, and the script.

A switch page that doesn't exist or is empty means run. If the wiki doesn't answer, that run is skipped.

## Table on User:DreamRimmer bot/tasks

`brfatable` does it every hour at :50. Switch is `User:DreamRimmer bot/Switch/brfatable`.

A new BRFA gets a row when it's in one of the first three sections of WP:BRFA. Status comes from the last template in the BRFA. After approval:

- on in `tasks.yaml`: Running
- `enabled: false`: Paused
- deleted from here: Completed if one-time, or else Stopped
- never was here: stays Approved, unless the BRFA has the comment below with `runs`

Comment for the BRFA, under `{{Newbot}}`. All lines are optional, without it the text of the form is used:

    <!-- bot table
    description: Remove an old parameter
    period: One-time
    language: Python
    runs: PAWS
    notes:
    -->

With `runs` it looks at the edits that link the BRFA. One-time and no edit for 7 days is Completed. Period `As needed` is always Active.

What I write myself:

- a status I change by hand stays
- `<!-- manual -->` in a row: bot doesn't touch the row
- `<!-- skip: DreamRimmer bot 12 -->` above the table: no row for it. For userspace tasks the task name, like `<!-- skip: ew -->`

It stops without saving if I change the columns or break a row.

## When something fails

Homepage shows Done, Failed, Stopped or Switched off for the last run, and the logs. Last line of a run is `done` or `failed`. The Discord bots only show `running` and the kind of error.

Discord message comes when a task fails twice in a row, takes too long, hits `max_edits` or didn't start, then again every 6 hours, and once when it works again. Needs the webhook in each tool:

    toolforge envvars create ALERT_WEBHOOK

Exit code 137 is a restart or no memory left. If it's memory, add `memory: 1Gi`.

Logs are public. Passwords, tokens, mails, IPs and Discord IDs become `***` (`scripts/common.py`), names don't.

Last result of each task is in `~/state`, trial counts in `~/trials`.

## Run by hand

    toolforge jobs restart mytask

A script that isn't in `tasks.yaml`, from the home of the tool:

    toolforge jobs run once --image tool-baranbot/afd:latest --mount all --command "env PYWIKIBOT_DIR=$HOME python script.py"

For II it's `tool-galaxybots/afcreports`, for III `tool-barantask/trwikisandbox`. It's always the first enabled task of the folder.

To see what a script would change, without saving:

    python scripts/trial.py baranbot/python/afd.py

## What restarts after a push

Scheduled tasks just use the new code next time. The Discord bots restart if their folder, `scripts/start.py` or `scripts/common.py` changed. A change in `tasks.yaml` restarts the homepages.

## Homepage

`shared/web/app.py`. New wiki for a bot: a line in its `wikis`. Hide all logs: `show_logs = False`, or `'logs': False` for one bot.

## New tool

1. `tasks.yaml`: add the tool and its tasks, copy `web` and `logrotate` from another one.
2. `shared/web/app.py`: add it to `bots`.
3. `baranbot/python/brfatable.py`: add it to `tools`, and the bot to `order`.
4. `.github/workflows/deploy.yml`: add `NEWTOOL_TOKEN` next to the others.
5. `settings.py` in maxtools: add it to `bots`.
6. In the home of the tool: `user-config.py` and its password file.
7. Push. The tool is skipped this time, but its config is made.
8. In the tool: `curl https://raw.githubusercontent.com/MadMaxWP/bots/deploy/NEWTOOL.yaml | toolforge config create`
9. In the tool: `toolforge deploy token create`, and save the token on GitHub as the secret `NEWTOOL_TOKEN`.
10. Run the deploy again from the Actions tab.

If a bot is renamed, add the old name to `names` in `brfatable.py`.

## Credits

`afd.py` is based on Mathbot by Oleg Alexandrov, and `redirectpatroller.py` on DannyS712 bot III by DannyS712.
