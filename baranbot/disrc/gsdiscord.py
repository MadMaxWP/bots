import hashlib
import html
import json
import os
import re
import resource
import time
import urllib.parse
from collections import OrderedDict

import requests
from pywikibot.comms.eventstreams import EventStreams

# set with: toolforge envvars create DISCORD_WEBHOOK
webhook = os.environ.get("DISCORD_WEBHOOK")
if not webhook:
    raise SystemExit("DISCORD_WEBHOOK is not set")

config_page = "User:DreamRimmer_bot/GlobalSysopStats/user-config.json"
wikiset_name = "Opted-out of global sysop wikis"
refresh_every = 30 * 60

wiki_logs = {"delete", "block", "protect", "merge", "import", "abusefilter", "move"}
meta_logs = {"rights", "gblblock", "globalauth", "gblrights", "renameuser", "gblrename"}

http = requests.Session()
http.headers["User-Agent"] = "DreamRimmer bot (https://meta.wikimedia.org/wiki/User:Max)"

colors = {
    "error": 0xD73333,
    "warning": 0xEDAB00,
    "success": 0x14866D,
    "progressive": 0x3366CC,
}

# same icons as the web app's live feed. (type, action) first, then just type
icons = {
    ("delete", "delete"): ("trash", "error"),
    ("delete", "delete_redir"): ("trash", "error"),
    ("delete", "delete_redir2"): ("trash", "error"),
    ("delete", "restore"): ("restore", "success"),
    ("delete", "revision"): ("eyeClosed", "warning"),
    ("delete", "event"): ("eyeClosed", "warning"),
    ("block", "block"): ("block", "error"),
    ("block", "unblock"): ("unBlock", "success"),
    ("block", "reblock"): ("settings", "warning"),
    ("protect", "protect"): ("lock", "warning"),
    ("protect", "unprotect"): ("unLock", "success"),
    ("protect", "modify"): ("settings", "warning"),
    ("protect", "move_prot"): ("settings", "warning"),
    ("gblblock", "gblock"): ("globe", "error"),
    ("gblblock", "gunblock"): ("globe", "success"),
    ("gblblock", "modify"): ("globe", "warning"),
    ("globalauth", "lock"): ("lock", "warning"),
    ("globalauth", "unlock"): ("unLock", "success"),
    "delete": ("trash", "error"),
    "block": ("block", "error"),
    "protect": ("lock", "warning"),
    "merge": ("merge", "progressive"),
    "import": ("download", "progressive"),
    "abusefilter": ("funnel", "progressive"),
    "move": ("move", "progressive"),
    "rights": ("userRights", "progressive"),
    "gblrights": ("userGroup", "progressive"),
    "gblblock": ("globe", "warning"),
    "globalauth": ("lock", "warning"),
    "renameuser": ("userAvatar", "progressive"),
    "gblrename": ("userAvatar", "progressive"),
}
fallback_icon = ("infoFilled", "progressive")

# same names as the web app
labels = {
    ("delete", "delete"): "Deletion",
    ("delete", "delete_redir"): "Deletion",
    ("delete", "delete_redir2"): "Deletion",
    ("delete", "restore"): "Undeletion",
    ("delete", "revision"): "Revision deletion",
    ("delete", "event"): "Log deletion",
    ("block", "block"): "Block",
    ("block", "unblock"): "Unblock",
    ("block", "reblock"): "Block change",
    ("protect", "protect"): "Protection",
    ("protect", "unprotect"): "Unprotection",
    ("protect", "modify"): "Protection change",
    ("protect", "move_prot"): "Protection move",
    ("merge", "merge"): "History merge",
    ("gblblock", "gblock"): "Global block",
    ("gblblock", "gunblock"): "Global unblock",
    ("gblblock", "modify"): "Global block change",
    ("rights", "rights"): "Rights change",
    ("gblrights", "usergroups"): "Global rights change",
    ("gblrights", "groupprms2"): "Global group permissions change",
    ("gblrights", "groupprms3"): "Global group wiki set change",
    ("gblrights", "newset"): "Wiki set created",
    ("gblrights", "deleteset"): "Wiki set deleted",
    ("gblrights", "setchange"): "Wiki set change",
    ("gblrights", "setrename"): "Wiki set renamed",
    ("gblrights", "setnewtype"): "Wiki set type change",
    ("gblrename", "rename"): "Global rename",
}
type_labels = {
    "delete": "Deletion", "block": "Block", "protect": "Protection", "merge": "History merge",
    "import": "Import", "abusefilter": "AbuseFilter", "move": "Move", "rights": "Rights change",
    "gblrights": "Global rights change", "gblblock": "Global block", "globalauth": "Global lock/status change",
    "renameuser": "Rename", "gblrename": "Global rename",
}

wikilink_re = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
markdown_re = re.compile(r"([\\*_~`|>\[\]])")

# not every colour of every icon is on commons, missing ones fall back to the info icon
missing_icons = set()
for name, color in set(icons.values()) | {fallback_icon}:
    f = f"Codex_icon_{name}_color-{color}.svg"
    h = hashlib.md5(f.encode()).hexdigest()
    try:
        if not http.head(f"https://upload.wikimedia.org/wikipedia/commons/thumb/{h[0]}/{h[:2]}/{f}/250px-{f}.png", timeout=10).ok:
            missing_icons.add((name, color))
            print("icon missing on commons:", f)
    except requests.RequestException:
        pass

stewards, gsysops, local_wikis, gs_wikis = set(), set(), {}, set()
loaded = posted = 0
seen = OrderedDict()
# where to go on when the stream breaks
last = None

while True:
    try:
        stream = EventStreams(streams=["mediawiki.recentchange"], since=last)
        stream.register_filter(type="log")
        print("listening to the stream")

        for change in stream:
            last = (change.get("meta") or {}).get("dt") or last
            if time.time() - loaded > refresh_every:
                try:
                    r = http.get("https://meta.wikimedia.org/w/index.php", params={"title": config_page, "action": "raw"}, timeout=60)
                    r.raise_for_status()
                    new_stewards, new_gsysops, new_local = set(), set(), {}
                    for user, d in (json.loads(r.text).get("users") or {}).items():
                        groups = d.get("global_groups") or []
                        if "steward" in groups:
                            new_stewards.add(user)
                        if "global-sysop" in groups:
                            new_gsysops.add(user)
                        # no "to" means it's still going
                        new_local[user] = {
                            wiki for wiki, periods in (d.get("local_sysop_wikis") or {}).items()
                            if any(not x.get("to") or x.get("to") == "present" for x in periods)
                        }

                    new_wikis, cont = set(), {}
                    while True:
                        params = {"action": "query", "list": "wikisets", "wsprop": "wikisincluded", "wslimit": "max", "format": "json", **cont}
                        data = http.get("https://meta.wikimedia.org/w/api.php", params=params, timeout=60).json()
                        for ws in data["query"]["wikisets"]:
                            if ws["name"] == wikiset_name:
                                inc = ws.get("wikisincluded") or {}
                                new_wikis.update(inc.values() if isinstance(inc, dict) else inc)
                        if "continue" not in data:
                            break
                        cont = data["continue"]

                    if new_stewards and new_wikis:
                        stewards, gsysops, local_wikis, gs_wikis = new_stewards, new_gsysops, new_local, new_wikis
                        memory = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
                        print(
                            f"loaded {len(stewards)} stewards, {len(gsysops)} global sysops, {len(gs_wikis)} gs wikis."
                            f" {posted} posted since the last time, {memory} MB of memory"
                        )
                        posted = 0
                    else:
                        print("the user list or the wiki set is empty, keeping the old lists")
                    loaded = time.time()
                except Exception as e:
                    # keep the old lists, try again in 5 minutes
                    print("refresh failed:", type(e).__name__, e)
                    loaded = time.time() - refresh_every + 300
                    if not stewards:
                        time.sleep(30)
                        continue

            try:
                wiki = change.get("wiki")
                domain = (change.get("meta") or {}).get("domain")
                user = (change.get("user") or "").split("@")[0].split("~")[0]
                log_id = change.get("log_id")
                t = change.get("log_type")
                a = change.get("log_action")
                if domain == "canary" or not wiki or not user or not log_id:
                    continue

                is_steward = user in stewards
                if not (is_steward or user in gsysops):
                    continue

                if wiki == "metawiki":
                    if not is_steward or t not in meta_logs:
                        continue
                else:
                    if wiki not in gs_wikis or t not in wiki_logs:
                        continue
                    if wiki in local_wikis.get(user, set()):
                        continue
                    # a steward moving user or user talk pages is a rename
                    if t == "move" and is_steward and change.get("namespace") in (2, 3):
                        continue

                if (wiki, log_id) in seen:
                    continue
                seen[(wiki, log_id)] = True
                if len(seen) > 5000:
                    seen.popitem(last=False)

                p = change.get("log_params")
                if not isinstance(p, dict):
                    p = {}
                label = labels.get((t, a)) or type_labels.get(t) or f"{t}/{a}"
                details = None
                icon_key = (t, a)

                if t == "globalauth":
                    added, removed = set(p.get("added") or []), set(p.get("removed") or [])
                    if "locked" in added:
                        label, icon_key = "Global lock", (t, "lock")
                    elif "locked" in removed:
                        label, icon_key = "Global unlock", (t, "unlock")
                    else:
                        label = "Global status change"
                        details = f"Added: {', '.join(sorted(added)) or '(none)'}\nRemoved: {', '.join(sorted(removed)) or '(none)'}"
                elif (t == "rights") or (t == "gblrights" and a == "usergroups"):
                    # groups can be plain names or {"group": ..., "expiry": ...}
                    old = {g.get("group", "") if isinstance(g, dict) else str(g) for g in (p.get("oldgroups") or p.get("oldGroups") or [])}
                    new = {g.get("group", "") if isinstance(g, dict) else str(g) for g in (p.get("newgroups") or p.get("newGroups") or [])}
                    details = f"Added: {', '.join(sorted(new - old)) or '(none)'}\nRemoved: {', '.join(sorted(old - new)) or '(none)'}"
                elif t == "gblrights" and a == "groupprms2":
                    details = f"Added: {', '.join(p.get('addRights') or []) or '(none)'}\nRemoved: {', '.join(p.get('removeRights') or []) or '(none)'}"
                elif t in ("gblrename", "renameuser") and p.get("olduser") and p.get("newuser"):
                    details = f"{p['olduser']} → {p['newuser']}"
                elif t == "block" and a in ("block", "reblock"):
                    flags = p.get("flags")
                    bits = [p.get("duration")] + ([flags] if isinstance(flags, str) else list(flags or []))
                    bits = [b for b in bits if b]
                    if bits:
                        details = "Duration: " + ", ".join(bits)
                elif t == "protect" and a in ("protect", "modify") and p.get("description"):
                    details = p["description"]

                name, color = icons.get(icon_key) or icons.get(t) or fallback_icon
                shown = fallback_icon if (name, color) in missing_icons else (name, color)
                f = f"Codex_icon_{shown[0]}_color-{shown[1]}.svg"
                h = hashlib.md5(f.encode()).hexdigest()
                icon_url = f"https://upload.wikimedia.org/wikipedia/commons/thumb/{h[0]}/{h[:2]}/{f}/250px-{f}.png"

                # [[links]] in the summary become discord links, everything else is escaped
                comment = html.unescape(change.get("comment") or "").replace("\n", " ").strip()
                parts, last = [], 0
                for m in wikilink_re.finditer(comment):
                    parts.append(markdown_re.sub(r"\\\1", comment[last:m.start()]))
                    title = m.group(1).strip()
                    text = markdown_re.sub(r"\\\1", (m.group(2) or title).strip())
                    parts.append(f"[{text}](https://{domain}/wiki/{urllib.parse.quote(title.replace(' ', '_'), safe='/:')})")
                    last = m.end()
                parts.append(markdown_re.sub(r"\\\1", comment[last:]))
                reason = f"*{''.join(parts)}*" if comment else "—"

                safe_user = markdown_re.sub(r"\\\1", user)
                user_url = f"https://{domain}/wiki/" + urllib.parse.quote("User:" + user.replace(" ", "_"), safe="/:")
                fields = [
                    {"name": "User", "value": f"[{safe_user}]({user_url})", "inline": True},
                    {"name": "Role", "value": "Steward" if is_steward else "Global sysop", "inline": True},
                    {"name": "Wiki", "value": f"[{wiki}](https://{domain}/)", "inline": True},
                    {"name": "Action", "value": label, "inline": True},
                    # discord limit is 1024 per field
                    {"name": "Reason", "value": reason[:1023] + ("…" if len(reason) > 1023 else ""), "inline": False},
                ]
                if details:
                    details = markdown_re.sub(r"\\\1", details)
                    fields.append({"name": "Details", "value": details[:1024], "inline": False})

                payload = {
                    "username": "MadMax",
                    "avatar_url": "https://upload.wikimedia.org/wikipedia/commons/thumb/5/57/Meta-Wiki_Global_sysop-2000px.png/500px-Meta-Wiki_Global_sysop-2000px.png",
                    "embeds": [{
                        "color": colors[color],
                        "author": {
                            "name": (change.get("title") or label).replace("_", " ")[:256],
                            "url": f"https://{domain}/wiki/Special:Redirect/logid/{log_id}",
                            "icon_url": icon_url,
                        },
                        "fields": fields,
                        "timestamp": change["meta"]["dt"],
                    }],
                }

                # wait and retry when discord rate limits us
                for attempt in range(5):
                    try:
                        r = http.post(webhook, json=payload, timeout=20)
                    except requests.RequestException as e:
                        # the error text can have the webhook in it
                        print("discord unreachable:", type(e).__name__)
                        time.sleep(5)
                        continue
                    if r.status_code == 429:
                        try:
                            time.sleep(float(r.json().get("retry_after", 2)) + 0.5)
                        except ValueError:
                            time.sleep(2)
                        continue
                    if r.status_code >= 500:
                        print("discord is down:", r.status_code)
                        time.sleep(5)
                        continue
                    if r.ok:
                        posted += 1
                    else:
                        print("discord error:", r.status_code, r.text[:300])
                    break
                else:
                    print("gave up on", wiki, "log", log_id)

            except Exception as e:
                # one odd event shouldn't stop the bot
                print("skipped an event:", type(e).__name__, e)

    except KeyboardInterrupt:
        break
    except Exception as e:
        print("stream stopped, restarting in 30s:", type(e).__name__, e)
        time.sleep(30)
