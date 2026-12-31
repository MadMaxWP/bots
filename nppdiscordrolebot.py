import asyncio
import json
import logging
import os
import time

import discord
import mwparserfromhell
import requests
import toolforge
from discord import app_commands
from discord.ext import tasks

discord_token = os.environ["DISCORD_TOKEN"]
wikiauth_api_key = os.environ["WIKIAUTHBOT_API_KEY"]
guild_id = 420022602199990272
authenticated_role_id = 1006065019353583656
afc_role_id = 1573269085574144090
admin_role_id = 1050803922442395698
npp_role_id = 420024524336136203
log_channel_id = 1006064013198766131
json_file = os.path.join(os.environ["TOOL_DATA_DIR"], "authenticated_users.json")
exemptions_file = os.path.join(os.environ["TOOL_DATA_DIR"], "role_exemptions.json")
user_agent = "DreamRimmer bot (https://meta.wikimedia.org/wiki/User:Max)"

intents = discord.Intents.default()
intents.members = True

client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)

def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        return default


# write to a temp file first so a crash never leaves half a file behind
def save_json(path, data):
    with open(path + ".tmp", "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)

    os.chmod(path + ".tmp", 0o600)
    os.replace(path + ".tmp", path)


authenticated_users = load_json(json_file, [])
exemptions = load_json(exemptions_file, {})

session = requests.Session()
session.headers.update({
    "Authorization": wikiauth_api_key,
    "User-Agent": user_agent,
})

startup_synced = False
sync_lock = asyncio.Lock()
sync_status = {"time": None, "changes": None, "error": None}


def fetch_usernames(global_ids):
    usernames = {}
    connection = toolforge.connect("centralauth")

    try:
        with connection.cursor() as cursor:
            for start in range(0, len(global_ids), 50):
                batch = global_ids[start:start + 50]
                cursor.execute(
                    f"""
                    SELECT gu_id, gu_name AS username
                    FROM globaluser
                    WHERE gu_id IN ({','.join(['%s'] * len(batch))})
                    """,
                    batch,
                )

                # gu_name is varbinary on the replicas
                for gu_id, username in cursor.fetchall():
                    usernames[int(gu_id)] = username.decode("utf-8") if isinstance(username, bytes) else username
    finally:
        connection.close()

    return usernames


def fetch_participants():
    response = requests.get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "prop": "revisions",
            "rvprop": "content",
            "rvslots": "main",
            "titles": "Wikipedia:WikiProject Articles for creation/Participants",
        },
        headers={"User-Agent": user_agent},
        timeout=30,
    )
    response.raise_for_status()
    wikitext = response.json()["query"]["pages"][0]["revisions"][0]["slots"]["main"]["content"]

    # first letter of template names is case-insensitive
    participants = {
        str(template.get(1).value).strip().replace("_", " ")
        for template in mwparserfromhell.parse(wikitext).filter_templates()
        if template.name.strip() in {"userAFCH", "UserAFCH", "userAFCP", "UserAFCP"}
        and template.has(1)
    }

    # avoid mass role removal if the page is blanked or changes format
    if not participants:
        raise RuntimeError("Participants page returned no users")

    return participants


def fetch_group_members():
    groups = {"sysop": set(), "patroller": set()}
    connection = toolforge.connect("enwiki")

    try:
        with connection.cursor() as cursor:
            # skip expired temporary group memberships
            cursor.execute(
                """
                SELECT u.user_name, ug.ug_group
                FROM user u
                JOIN user_groups ug ON ug.ug_user = u.user_id
                WHERE ug.ug_group IN ('sysop', 'patroller')
                AND (ug.ug_expiry IS NULL OR ug.ug_expiry > DATE_FORMAT(UTC_TIMESTAMP(), '%Y%m%d%H%i%s'))
                """
            )

            for username, group in cursor.fetchall():
                username = username.decode("utf-8") if isinstance(username, bytes) else username
                group = group.decode("utf-8") if isinstance(group, bytes) else group
                groups[group].add(username)
    finally:
        connection.close()

    if not groups["sysop"] or not groups["patroller"]:
        raise RuntimeError("enwiki returned no sysops or patrollers")

    return groups


async def post_log(text):
    channel = client.get_channel(log_channel_id)

    if channel is None:
        return

    try:
        await channel.send(text, allowed_mentions=discord.AllowedMentions(users=True, roles=False, everyone=False))
    except discord.HTTPException:
        pass


async def log_role_change(member, role, action):
    await post_log(f"{member.mention} {action} the **{role.name}** role")


def save_exemptions():
    save_json(exemptions_file, exemptions)


async def cache_global_id(member):
    if str(member.id) in {user["discord_id"] for user in authenticated_users}:
        return

    try:
        response = await asyncio.to_thread(
            session.get,
            f"https://wikiauthbot-ng.toolforge.org/whois/{member.id}",
            timeout=15,
        )
    except requests.RequestException:
        return

    if (
        response.status_code == 200
        and response.text.strip().isdigit()
        and str(member.id) not in {user["discord_id"] for user in authenticated_users}
    ):
        authenticated_users.append({
            "discord_id": str(member.id),
            "global_id": response.text.strip(),
        })

        save_json(json_file, authenticated_users)


async def run_sync():
    async with sync_lock:
        try:
            guild = client.get_guild(guild_id)
            members = [member async for member in guild.fetch_members(limit=None)]

            for member in members:
                if authenticated_role_id in {role.id for role in member.roles}:
                    await cache_global_id(member)

            usernames = await asyncio.to_thread(
                fetch_usernames,
                sorted({int(user["global_id"]) for user in authenticated_users}),
            ) if authenticated_users else {}
            participants = await asyncio.to_thread(fetch_participants)
            groups = await asyncio.to_thread(fetch_group_members)

            # one role per member: admin first, then npp, then afc
            eligible_names = {
                admin_role_id: groups["sysop"],
                npp_role_id: groups["patroller"] - groups["sysop"],
                afc_role_id: participants - groups["patroller"] - groups["sysop"],
            }

            member_usernames = {
                user["discord_id"]: usernames[int(user["global_id"])].replace("_", " ")
                for user in authenticated_users
                if int(user["global_id"]) in usernames
            }

            changes = {role_id: {"added": 0, "removed": 0, "failed": 0} for role_id in eligible_names}
            cached_ids = {user["discord_id"] for user in authenticated_users}
            deauthed_ids = set()

            for member in members:
                member_roles = {role.id for role in member.roles}
                authenticated = authenticated_role_id in member_roles

                # deauthenticated members lose their managed roles and their saved global id
                if not authenticated and str(member.id) in cached_ids:
                    deauthed_ids.add(str(member.id))
                    username = None
                else:
                    username = member_usernames.get(str(member.id))

                    if username is None:
                        continue

                for role_id, names in eligible_names.items():
                    if str(role_id) in exemptions.get(str(member.id), []):
                        continue

                    role = guild.get_role(role_id)

                    if authenticated and username in names and role_id not in member_roles:
                        action = "got"
                    elif role_id in member_roles and username not in names:
                        action = "lost"
                    else:
                        continue

                    try:
                        if action == "got":
                            await member.add_roles(role, reason=f"User:{username}")
                        else:
                            await member.remove_roles(role, reason=f"User:{username}" if username else "Deauthenticated")
                    except discord.HTTPException:
                        changes[role_id]["failed"] += 1
                        continue

                    await log_role_change(member, role, action)
                    changes[role_id]["added" if action == "got" else "removed"] += 1

            if deauthed_ids:
                authenticated_users[:] = [user for user in authenticated_users if user["discord_id"] not in deauthed_ids]
                save_json(json_file, authenticated_users)

        except Exception as error:
            sync_status.update(time=int(time.time()), changes=None, error=f"{type(error).__name__}: {error}")
            print("error: sync failed,", type(error).__name__)
            raise

        sync_status.update(time=int(time.time()), changes=changes, error=None)
        return changes


rolebot = app_commands.Group(
    name="rolebot",
    description="Wikipedia role tools",
    default_permissions=discord.Permissions(manage_roles=True),
    guild_only=True,
)


def add_role_fields(embed, changes, show_members):
    guild = client.get_guild(guild_id)

    for role_id in (afc_role_id, admin_role_id, npp_role_id):
        role = guild.get_role(role_id)
        lines = []

        if show_members:
            lines.append(f"Members: **{len(role.members)}**")

        if changes is not None:
            lines.append(f"Added: **{changes[role_id]['added']}**")
            lines.append(f"Removed: **{changes[role_id]['removed']}**")

            if changes[role_id]["failed"]:
                lines.append(f"Failed: **{changes[role_id]['failed']}**")

        embed.add_field(name=role.name, value="\n".join(lines), inline=True)


@rolebot.command(name="sync", description="Run role sync now")
async def sync_command(interaction: discord.Interaction):
    if sync_lock.locked():
        embed = discord.Embed(
            title="Sync already running",
            description="Hang on, try again in a bit.",
            color=0xCCCCCC,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    await interaction.response.defer(ephemeral=True, thinking=True)
    started = time.monotonic()

    try:
        changes = await run_sync()
    except Exception as error:
        embed = discord.Embed(
            title="Sync failed",
            description=f"```{type(error).__name__}: {error}```",
            color=0xED4245,
        )
        await interaction.followup.send(embed=embed, ephemeral=True)
        return

    total = sum(change["added"] + change["removed"] for change in changes.values())
    failed = sum(change["failed"] for change in changes.values())
    description = f"{total} role change{'' if total == 1 else 's'}" if total else "Everything is already up to date"

    if failed:
        description += f"\n{failed} change{'' if failed == 1 else 's'} failed, check the bot's role position and permissions"

    embed = discord.Embed(
        title="Sync done",
        description=description,
        color=0xED4245 if failed else 0xCCCCCC,
    )
    add_role_fields(embed, changes, show_members=False)
    embed.set_footer(text=f"Took {round(time.monotonic() - started)}s")
    await interaction.followup.send(embed=embed, ephemeral=True)


managed_roles = [
    app_commands.Choice(name="AFC reviewer", value=str(afc_role_id)),
    app_commands.Choice(name="Admin", value=str(admin_role_id)),
    app_commands.Choice(name="New pages patrol", value=str(npp_role_id)),
    app_commands.Choice(name="All roles", value="all"),
]


def chosen_roles(role):
    if role.value == "all":
        return [str(afc_role_id), str(admin_role_id), str(npp_role_id)], "**all roles**"

    return [role.value], f"**{role.name}**"


@rolebot.command(name="exempt", description="Stop the bot from adding or removing a role for a member")
@app_commands.describe(user="Member to exempt", role="Role the bot should leave alone")
@app_commands.choices(role=managed_roles)
async def exempt_command(interaction: discord.Interaction, user: discord.Member, role: app_commands.Choice[str]):
    role_ids, label = chosen_roles(role)
    member_exemptions = exemptions.get(str(user.id), [])
    new_ids = [role_id for role_id in role_ids if role_id not in member_exemptions]

    if not new_ids:
        embed = discord.Embed(
            title="Already exempt",
            description=f"{user.mention} is already exempt from {label}.",
            color=0xCCCCCC,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    exemptions[str(user.id)] = member_exemptions + new_ids
    save_exemptions()

    embed = discord.Embed(
        title="Exemption added",
        description=f"{user.mention} is now exempt from {label}. The bot won't add or remove it until the exemption is removed.",
        color=0xCCCCCC,
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)
    await post_log(f"{interaction.user.mention} exempted {user.mention} from {label}")


@rolebot.command(name="unexempt", description="Let the bot manage a role for a member again")
@app_commands.describe(user="Member to unexempt", role="Role the bot should manage again")
@app_commands.choices(role=managed_roles)
async def unexempt_command(interaction: discord.Interaction, user: discord.Member, role: app_commands.Choice[str]):
    role_ids, label = chosen_roles(role)
    member_exemptions = exemptions.get(str(user.id), [])

    if not any(role_id in member_exemptions for role_id in role_ids):
        embed = discord.Embed(
            title="Not exempt",
            description=f"{user.mention} isn't exempt from {label}.",
            color=0xCCCCCC,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    remaining = [role_id for role_id in member_exemptions if role_id not in role_ids]

    if remaining:
        exemptions[str(user.id)] = remaining
    else:
        del exemptions[str(user.id)]

    save_exemptions()

    embed = discord.Embed(
        title="Exemption removed",
        description=f"{user.mention} is back to normal for {label}. The next sync will update it.",
        color=0xCCCCCC,
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)
    await post_log(f"{interaction.user.mention} removed the exemption from {label} for {user.mention}")


@rolebot.command(name="exemptions", description="List members exempt from role sync")
async def exemptions_command(interaction: discord.Interaction):
    guild = client.get_guild(guild_id)
    lines = []

    for discord_id, role_ids in exemptions.items():
        roles = [guild.get_role(int(role_id)) for role_id in role_ids]
        names = ", ".join(role.name for role in roles if role is not None)
        member = guild.get_member(int(discord_id))
        # embed mentions show as unknown user when the member isn't loaded in the viewer's client
        who = f"{member.mention} ({member.display_name})" if member else f"`{discord_id}` (left the server)"
        lines.append(f"{who}: {names}")

    embed = discord.Embed(
        title="Exemptions",
        description="\n".join(lines)[:4000] if lines else "No one is exempt.",
        color=0xCCCCCC,
    )
    embed.set_footer(text=f"{len(lines)} member{'' if len(lines) == 1 else 's'}")
    await interaction.response.send_message(embed=embed, ephemeral=True)


@rolebot.command(name="status", description="Show role bot status")
async def status_command(interaction: discord.Interaction):
    lines = [f"Status: {'Syncing' if sync_lock.locked() else 'Idle'}"]
    color = 0xCCCCCC

    if sync_status["time"] is None:
        lines.append("Last sync: Never")
    elif sync_status["error"]:
        lines.append(f"Last sync: <t:{sync_status['time']}:R> (failed)")
        lines.append(f"```{sync_status['error']}```")
        color = 0xED4245
    else:
        lines.append(f"Last sync: <t:{sync_status['time']}:R>")

    embed = discord.Embed(title="Role Bot", description="\n".join(lines), color=color)
    add_role_fields(embed, sync_status["changes"], show_members=True)
    embed.set_footer(text=f"Latency: {round(client.latency * 1000)} ms")
    await interaction.response.send_message(embed=embed, ephemeral=True)


tree.add_command(rolebot, guild=discord.Object(guild_id))


@tasks.loop(hours=2)
async def periodic_sync():
    if not sync_lock.locked():
        client.dispatch("authenticated_sync")


@client.event
async def on_ready():
    global startup_synced

    # on_ready also fires on reconnects
    if not startup_synced:
        startup_synced = True
        await tree.sync(guild=discord.Object(guild_id))
        # first run happens right away, then every two hours
        periodic_sync.start()


@client.event
async def on_member_update(before, after):
    if (
        authenticated_role_id not in {role.id for role in before.roles}
        and authenticated_role_id in {role.id for role in after.roles}
    ):
        await cache_global_id(after)
        client.dispatch("authenticated_sync")

    elif (
        authenticated_role_id in {role.id for role in before.roles}
        and authenticated_role_id not in {role.id for role in after.roles}
    ):
        client.dispatch("authenticated_sync")


@client.event
async def on_member_remove(member):
    if str(member.id) in {user["discord_id"] for user in authenticated_users}:
        authenticated_users[:] = [user for user in authenticated_users if user["discord_id"] != str(member.id)]
        save_json(json_file, authenticated_users)


@client.event
async def on_authenticated_sync():
    await run_sync()


client.run(discord_token, log_level=logging.ERROR)
