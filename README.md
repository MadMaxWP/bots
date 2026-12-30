# bots

Code of [DreamRimmer bot](https://en.wikipedia.org/wiki/User:DreamRimmer_bot), [DreamRimmer bot II](https://en.wikipedia.org/wiki/User:DreamRimmer_bot_II) and [DreamRimmer bot III](https://en.wikipedia.org/wiki/User:DreamRimmer_bot_III). They run on Toolforge.

| Bot | Tool |
|---|---|
| DreamRimmer bot | [baranbot](https://baranbot.toolforge.org/) |
| DreamRimmer bot II | [galaxybots](https://galaxybots.toolforge.org/) |
| DreamRimmer bot III | [barantask](https://barantask.toolforge.org/) |

All tasks are in `tasks.yaml`. A push to main puts the changes live.

```yaml
baranbot:
  afd:
    enabled: true
    code: baranbot/python
    run: python afd.py
    schedule: "@hourly"
```

- `enabled: false` stops the task and deletes its job. `true` brings it back.
- Removing the task from the file deletes its job too.
- No `schedule` means the task runs all the time.
- `code` is the folder of the script. It needs `requirements.txt` for Python, `composer.json` for PHP or `package.json` for Node.js.
- Tasks can share a folder. A task that runs all the time is better in its own folder, or it restarts with every change there.
- `about` and `page` are for the homepage of the tool: what the task does and the page it updates.
- `edits: 100` is for bot trials. The task stops after 100 edits in total, over all runs. The count is in `trials/NAME` in the home of the tool.
- Optional: `memory`, `cpu`, `timeout`, `retry`, `emails`, `replicas`, `mount`.

It can take 10 minutes for a job to be deleted.

Logs of a task: `toolforge jobs logs NAME`. The `logrotate` task keeps the older log files in the home of each tool small.

Passwords are not here. They stay in each tool.

`afd.py` is a rewrite of the Mathbot script by [Oleg Alexandrov](https://en.wikipedia.org/wiki/User:Oleg_Alexandrov). `redirectpatroller.py` is a rewrite of the DannyS712 bot III script by [DannyS712](https://en.wikipedia.org/wiki/User:DannyS712).
