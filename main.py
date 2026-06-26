import discord
from discord.ext import commands, tasks
import os
import sys
import asyncio
import traceback
from pathlib import Path
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv
from collections import defaultdict, deque
import re
import mafic

from nambot.admin_web import AdminWebServer
from nambot.applications import ApplicationManager
from nambot.compat import AppCommandsCompat, attach_tree_compat
from nambot.music import MusicManager
from nambot.storage import BotStorage

BASE_DIR = Path(__file__).resolve().parent

# Load environment variables
load_dotenv(BASE_DIR / ".env")
TOKEN = os.getenv('DISCORD_TOKEN')
MUSIC_BACKEND = os.getenv('MUSIC_BACKEND', 'auto').strip().lower() or 'auto'
_music_enabled_raw = os.getenv('MUSIC_ENABLED', 'true').strip().lower()
MUSIC_ENABLED = _music_enabled_raw in {"1", "true", "yes", "on"}
if MUSIC_BACKEND in {"off", "disabled", "none"}:
    MUSIC_ENABLED = False
DEBUG_GUILD_ID = os.getenv('DEBUG_GUILD_ID', '').strip()
SYNC_COMMANDS_ON_STARTUP = os.getenv('SYNC_COMMANDS_ON_STARTUP', 'false').strip().lower() in {"1", "true", "yes", "on"}
ADMIN_WEB_ENABLED = os.getenv('ADMIN_WEB_ENABLED', 'false').strip().lower() in {"1", "true", "yes", "on"}
ADMIN_WEB_HOST = os.getenv('ADMIN_WEB_HOST', '127.0.0.1').strip() or '127.0.0.1'
ADMIN_WEB_PORT = int(os.getenv('ADMIN_WEB_PORT', '8080').strip() or '8080')
ADMIN_WEB_PASSWORD = os.getenv('ADMIN_WEB_PASSWORD', '').strip()
AUTO_START_LAVALINK = os.getenv('AUTO_START_LAVALINK', 'false').strip().lower() in {"1", "true", "yes", "on"}
LAVALINK_JAR_PATH = os.getenv('LAVALINK_JAR_PATH', 'lavalink/Lavalink.jar').strip() or 'lavalink/Lavalink.jar'
LAVALINK_LOG_PATH = os.getenv('LAVALINK_LOG_PATH', 'lavalink/lavalink.out').strip() or 'lavalink/lavalink.out'
BOT_LOG_PATH = os.getenv('BOT_LOG_PATH', 'logs/bot.log').strip() or 'logs/bot.log'

app_commands = AppCommandsCompat
storage = BotStorage(path=BASE_DIR / "nambot_data.json")
bot_data = storage.data


class TeeStream:
    def __init__(self, *streams):
        self.streams = streams
        self.encoding = getattr(streams[0], "encoding", "utf-8")

    def write(self, data):
        for stream in self.streams:
            stream.write(data)
        return len(data)

    def flush(self):
        for stream in self.streams:
            stream.flush()

    def isatty(self):
        return any(getattr(stream, "isatty", lambda: False)() for stream in self.streams)


bot_log_handle = None


def initialize_file_logging():
    global bot_log_handle

    log_path = Path(BOT_LOG_PATH)
    if not log_path.is_absolute():
        log_path = BASE_DIR / log_path
    log_path.parent.mkdir(parents=True, exist_ok=True)
    bot_log_handle = open(log_path, "a", encoding="utf-8", buffering=1)
    sys.stdout = TeeStream(sys.__stdout__, bot_log_handle)
    sys.stderr = TeeStream(sys.__stderr__, bot_log_handle)
    print(f"[startup] File logging enabled at {log_path}", flush=True)


initialize_file_logging()

def save_data(data=None):
    storage.save()

def get_guild_data(guild_id):
    return storage.get_guild_data(guild_id)

def startup_log(message):
    print(f"[startup] {message}", flush=True)


def timeout_until(minutes):
    return datetime.now(timezone.utc) + timedelta(minutes=minutes)


def music_disabled_message():
    return "Music is disabled in the environment configuration."


async def safe_interaction_defer(interaction: discord.Interaction, *, ephemeral=False):
    if interaction.response.is_done():
        return True
    try:
        await interaction.response.defer(ephemeral=ephemeral)
        return True
    except (discord.NotFound, discord.HTTPException):
        return interaction.response.is_done()


async def safe_interaction_send(interaction: discord.Interaction, content=None, *, embed=None, ephemeral=False):
    try:
        if interaction.response.is_done():
            await interaction.followup.send(content, embed=embed, ephemeral=ephemeral)
        else:
            await interaction.response.send_message(content, embed=embed, ephemeral=ephemeral)
        return True
    except (discord.NotFound, discord.HTTPException):
        return False


def unwrap_interaction_error(error):
    return getattr(error, "original", error)


def is_known_interaction_error(error):
    original = unwrap_interaction_error(error)
    if isinstance(original, discord.NotFound) and getattr(original, "code", None) == 10062:
        return True
    if isinstance(original, discord.HTTPException) and getattr(original, "code", None) == 40060:
        return True
    return False


def get_token_error(token):
    if not token:
        return "DISCORD_TOKEN not found in .env"

    normalized = token.strip()
    placeholder_markers = (
        "put_your",
        "your_",
        "replace",
        "example",
        "token_here",
        "discord_token",
        "their",
        "bot_token",
    )

    if any(marker in normalized.lower() for marker in placeholder_markers):
        return "DISCORD_TOKEN in .env still looks like a placeholder, not a real Discord bot token"

    if any(ch.isspace() for ch in normalized):
        return "DISCORD_TOKEN contains whitespace; paste the token on a single line with no spaces"

    if len(normalized) < 50:
        return "DISCORD_TOKEN is much shorter than a real Discord bot token"

    return None

# Intents
intents = discord.Intents.all()
debug_guilds = [int(DEBUG_GUILD_ID)] if DEBUG_GUILD_ID.isdigit() else None
bot = discord.Bot(intents=intents, debug_guilds=debug_guilds, auto_sync_commands=False)
attach_tree_compat(bot)

# Anti-Spam / Anti-Nuke globals
spam_check = defaultdict(lambda: deque(maxlen=10)) # Last 10 messages timestamps (Increased for stricter check)
nuke_check = defaultdict(lambda: deque(maxlen=5)) # Last 5 mod actions timestamps
invites_cache = {} # Cache for tracking invites
recent_mention_messages = {}
rank_cooldowns = {}
recent_ban_actions = {}
recent_kick_actions = {}

# Anti-Nuke: heat trackers for destructive audit-log actions, keyed by executor id
channel_delete_heat = defaultdict(lambda: deque(maxlen=4))
channel_create_heat = defaultdict(lambda: deque(maxlen=4))
channel_update_heat = defaultdict(lambda: deque(maxlen=4))
role_delete_heat = defaultdict(lambda: deque(maxlen=4))
webhook_create_heat = defaultdict(lambda: deque(maxlen=4))

# Anti-Nuke: recently-created channels per executor id, so a flagged nuker's junk
# channels can be deleted (not just the originals restored). List of (channel_id, created_at).
recent_channel_creations = defaultdict(list)
RECENT_CREATION_RETENTION_SECONDS = 60

# Anti-Nuke: tracks (channel_id, content, timestamp, message) per author to catch a
# compromised account blasting the same message into many channels at once
cross_channel_spam_tracker = defaultdict(list)

# Anti-Nuke: guild ids currently being auto-restored, to avoid two simultaneous restores
guilds_restoring = set()

RANK_COOLDOWN_SECONDS = 10
GHOST_PING_WINDOW_SECONDS = 10
GHOST_ACTIVITY_DAYS = 7
MAX_GHOST_PING_LOGS = 200
MAX_MOD_HEAT_HISTORY = 200
MAX_NICKNAME_HISTORY = 50

NUKE_ACTION_THRESHOLD = 4 # Number of destructive actions...
NUKE_ACTION_WINDOW_SECONDS = 10 # ...within this many seconds triggers anti-nuke
NUKE_TIMEOUT_MINUTES = 40319 # ~28 days, the maximum Discord timeout allows
CROSS_CHANNEL_SPAM_WINDOW_SECONDS = 30
CROSS_CHANNEL_SPAM_MIN_CHANNELS = 3
COMPROMISED_ACCOUNT_TIMEOUT_MINUTES = 120
SNAPSHOT_INTERVAL_MINUTES = 20

music_manager = MusicManager(bot)
command_sync_task = None
local_lavalink_process = None
local_lavalink_log_handle = None
_original_bot_close = bot.close


async def _can_connect(host, port, timeout=1.0):
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=timeout)
    except Exception:
        return False
    writer.close()
    try:
        await writer.wait_closed()
    except Exception:
        pass
    return True


async def ensure_local_lavalink():
    global local_lavalink_process, local_lavalink_log_handle

    if not MUSIC_ENABLED or not AUTO_START_LAVALINK or MUSIC_BACKEND not in {"auto", "lavalink"}:
        return

    if await _can_connect(music_manager.lavalink_host, music_manager.lavalink_port):
        startup_log(f"Lavalink already reachable at {music_manager.lavalink_host}:{music_manager.lavalink_port}")
        return

    if local_lavalink_process and local_lavalink_process.returncode is None:
        return

    jar_path = Path(LAVALINK_JAR_PATH)
    if not jar_path.is_absolute():
        jar_path = BASE_DIR / jar_path
    jar_path = jar_path.resolve()
    if not jar_path.exists():
        startup_log(f"Auto-start Lavalink failed: jar not found at {jar_path}")
        return

    log_path = Path(LAVALINK_LOG_PATH)
    if not log_path.is_absolute():
        log_path = BASE_DIR / log_path
    log_path.parent.mkdir(parents=True, exist_ok=True)

    if local_lavalink_log_handle and not local_lavalink_log_handle.closed:
        local_lavalink_log_handle.close()
    local_lavalink_log_handle = open(log_path, "a", encoding="utf-8")

    lavalink_env = os.environ.copy()
    java_tool_options = lavalink_env.get("JAVA_TOOL_OPTIONS", "").strip()
    locale_flags = "-Duser.language=en -Duser.country=US"
    if locale_flags not in java_tool_options:
        java_tool_options = f"{java_tool_options} {locale_flags}".strip()
    lavalink_env["JAVA_TOOL_OPTIONS"] = java_tool_options

    startup_log(f"Auto-starting Lavalink from {jar_path}")
    local_lavalink_process = await asyncio.create_subprocess_exec(
        "java",
        "-jar",
        jar_path.name,
        cwd=str(jar_path.parent),
        env=lavalink_env,
        stdout=local_lavalink_log_handle,
        stderr=asyncio.subprocess.STDOUT,
    )

    for _ in range(40):
        if await _can_connect(music_manager.lavalink_host, music_manager.lavalink_port):
            startup_log(f"Local Lavalink is ready at {music_manager.lavalink_host}:{music_manager.lavalink_port}")
            return
        if local_lavalink_process.returncode is not None:
            startup_log(
                f"Local Lavalink exited early with code {local_lavalink_process.returncode}. "
                f"Check {log_path}"
            )
            return
        await asyncio.sleep(0.5)

    startup_log(f"Timed out waiting for local Lavalink. Check {log_path}")


async def stop_local_lavalink():
    global local_lavalink_process, local_lavalink_log_handle

    process = local_lavalink_process
    local_lavalink_process = None
    if process and process.returncode is None:
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), timeout=10)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()

    if local_lavalink_log_handle and not local_lavalink_log_handle.closed:
        local_lavalink_log_handle.close()
    local_lavalink_log_handle = None

async def _bot_close_with_cleanup(*args, **kwargs):
    try:
        await admin_web.stop()
        await stop_local_lavalink()
        await music_manager.close()
    except Exception as e:
        print(f"Error during cleanup: {e}")
    return await _original_bot_close(*args, **kwargs)

bot.close = _bot_close_with_cleanup

# --- Views for Interactivity ---

class VerifyView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Verify", style=discord.ButtonStyle.green, custom_id="verify_button")
    async def verify(self, button: discord.ui.Button, interaction: discord.Interaction):
        g_data = get_guild_data(interaction.guild_id)
        role_id = g_data['config']['verify_role_id']
        if not role_id:
            await interaction.response.send_message("Verification role not valid. Contact admin.", ephemeral=True)
            return

        role = interaction.guild.get_role(role_id)
        if role:
            try:
                await interaction.user.add_roles(role)
                msg = "You have been verified!"
                
                # Auto Role after verification
                auto_role_id = g_data['config']['auto_role_id']
                if auto_role_id and auto_role_id != role_id:
                    auto_role = interaction.guild.get_role(auto_role_id)
                    if auto_role:
                        await interaction.user.add_roles(auto_role)
                        msg += " (Auto Role added)"
                
                await interaction.response.send_message(msg, ephemeral=True)
            except discord.Forbidden:
                await interaction.response.send_message("❌ Error: I cannot give you this role.\n**Admin:** Please make sure the `NamBot` role is **HIGHER** than the `Verified` role in Server Settings > Roles.", ephemeral=True)
            except Exception as e:
                await interaction.response.send_message(f"Error: {e}", ephemeral=True)
        else:
            await interaction.response.send_message("Role not found.", ephemeral=True)

class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Open Ticket", style=discord.ButtonStyle.blurple, emoji="🎫", custom_id="create_ticket")
    async def create_ticket(self, button: discord.ui.Button, interaction: discord.Interaction):
        g_data = get_guild_data(interaction.guild_id)
        category_id = g_data['config']['ticket_category_id']
        category = interaction.guild.get_channel(category_id) if category_id else None
        
        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True),
            interaction.guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
        }
        
        # Add staff role if configured
        staff_role_id = g_data['config']['staff_role_id']
        if staff_role_id:
            staff_role = interaction.guild.get_role(staff_role_id)
            if staff_role:
                overwrites[staff_role] = discord.PermissionOverwrite(read_messages=True, send_messages=True)

        channel_name = f"ticket-{interaction.user.name}"
        try:
            ticket_channel = await interaction.guild.create_text_channel(name=channel_name, category=category, overwrites=overwrites)
            await interaction.response.send_message(f"Ticket created: {ticket_channel.mention}", ephemeral=True)
            await ticket_channel.send(f"{interaction.user.mention} Welcome to your ticket. Staff will be with you shortly.", view=CloseTicketView())
        except Exception as e:
            await interaction.response.send_message(f"Failed to create ticket: {e}", ephemeral=True)

class CloseTicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Close Ticket", style=discord.ButtonStyle.red, custom_id="close_ticket")
    async def close_ticket(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.send_message("Deleting ticket in 5 seconds...")
        await asyncio.sleep(5)
        await interaction.channel.delete()

# --- Bot Events ---

async def sync_commands_background():
    # Gather all guilds the bot is currently in
    active_guilds = list(bot.guilds)
    if not active_guilds:
        # Fall back to bot.debug_guilds if available and cache is empty
        if bot.debug_guilds:
            startup_log("No active guilds found in cache; syncing to debug_guilds as fallback.")
            target_guild_ids = list(bot.debug_guilds)
        else:
            startup_log("No active guilds or debug guilds found to sync slash commands to.")
            return
    else:
        target_guild_ids = [guild.id for guild in active_guilds]

    guild_info = [f"'{guild.name}' ({guild.id})" for guild in active_guilds]
    startup_log(f"Syncing slash commands fast to active server(s): {', '.join(guild_info) or target_guild_ids}")
    
    try:
        synced = await bot.tree.sync(guild_ids=target_guild_ids)
        startup_log(f"Synced {len(synced)} command(s) instantly to {len(target_guild_ids)} server(s).")
    except discord.Forbidden as exc:
        startup_log(
            f"Failed to sync commands: Discord returned Missing Access (Forbidden). "
            "Ensure the bot is still in those servers and was invited with the applications.commands scope. "
            f"Original error: {exc}"
        )
    except Exception as exc:
        startup_log(f"Failed to sync commands: {exc}")

@bot.event
async def on_ready():
    global command_sync_task
    try:
        startup_log(f"Logged in as {bot.user} (ID: {bot.user.id})")
        startup_log("Registering persistent views")
        bot.add_view(VerifyView())
        bot.add_view(TicketView())
        application_manager.register_persistent_views()
        startup_log("Restoring pending application review views")
        await application_manager.restore_review_views()
        startup_log("Restoring temporary voice channels")
        await restore_temp_voice_channels()
        if MUSIC_ENABLED and AUTO_START_LAVALINK:
            startup_log("Ensuring local Lavalink is running")
            await ensure_local_lavalink()
        if MUSIC_ENABLED:
            startup_log("Initializing music manager")
            await music_manager.on_ready()
        else:
            startup_log("Music system disabled by environment")
        if ADMIN_WEB_ENABLED:
            startup_log("Starting admin web panel")
            await admin_web.start()

        startup_log("Caching invites")
        for guild in bot.guilds:
            try:
                invs = await guild.invites()
                invites_cache[guild.id] = {invite.code: invite for invite in invs}
            except Exception:
                pass

        startup_log("Taking initial anti-nuke snapshot of roles/channels")
        for guild in bot.guilds:
            try:
                snapshot_guild_state(guild)
            except Exception as e:
                startup_log(f"Failed to snapshot guild '{guild.name}': {e}")

        if SYNC_COMMANDS_ON_STARTUP and (command_sync_task is None or command_sync_task.done()):
            command_sync_task = asyncio.create_task(sync_commands_background())
            startup_log("Slash command sync queued in background")
        elif not SYNC_COMMANDS_ON_STARTUP:
            startup_log("Skipping startup slash command sync (SYNC_COMMANDS_ON_STARTUP is disabled)")

        if not auto_announcement.is_running():
            auto_announcement.start()
        if not check_giveaways.is_running():
            check_giveaways.start()
        if not check_timers.is_running():
            check_timers.start()
        if not check_auto_messages.is_running():
            check_auto_messages.start()
        if not check_lockdowns.is_running():
            check_lockdowns.start()
        if not daily_ghost_activity_scan.is_running():
            daily_ghost_activity_scan.start()
        if not periodic_nuke_snapshot.is_running():
            periodic_nuke_snapshot.start()
        startup_log("Background tasks started")
    except Exception as exc:
        startup_log(f"on_ready failed: {exc}")
        raise

@bot.event
async def on_connect():
    startup_log("Discord gateway connected")


@bot.event
async def on_guild_join(guild):
    startup_log(f"Joined new guild: '{guild.name}' ({guild.id}). Syncing slash commands...")
    try:
        synced = await bot.tree.sync(guild_ids=[guild.id])
        startup_log(f"Successfully synced {len(synced)} command(s) instantly to newly joined guild: '{guild.name}'")
    except Exception as exc:
        startup_log(f"Failed to sync slash commands to newly joined guild '{guild.name}': {exc}")


@bot.event
async def on_interaction(interaction):
    startup_log(f"Received interaction: {interaction.type} for {getattr(interaction, 'data', {})} from {interaction.user}")
    await bot.process_application_commands(interaction)

@bot.event
async def on_application_command_error(ctx, error):
    if is_known_interaction_error(error):
        command_name = getattr(getattr(ctx, "command", None), "qualified_name", "unknown")
        startup_log(f"Ignored interaction error for /{command_name}: {unwrap_interaction_error(error)}")
        return
    traceback.print_exception(type(error), error, error.__traceback__)

@bot.event
async def on_member_join(member):
    g_data = get_guild_data(member.guild.id)
    touch_user_activity(g_data, member.id, seen=True)
    # Welcome Message
    channel_id = g_data['config']['welcome_channel_id']
    if channel_id:
        channel = bot.get_channel(channel_id)
        if channel:
            # Prepare Embed Data
            w_title = g_data['config'].get('welcome_title')
            w_desc = g_data['config'].get('welcome_desc')
            w_footer = g_data['config'].get('welcome_footer')
            w_image = g_data['config'].get('welcome_image')
            
            # Format function
            def fmt(s, member):
                if not s: return None
                return s.format(mention=member.mention, user=member.name, server=member.guild.name, members=member.guild.member_count)

            msg_content = g_data['config'].get('welcome_msg') # Text outside (for ping)
            
            # If we have embed fields, build embed
            if w_title or w_desc or w_footer or w_image:
                embed = discord.Embed(color=discord.Color.blue())
                if w_title: embed.title = fmt(w_title, member)
                if w_desc: embed.description = fmt(w_desc, member)
                if w_footer: embed.set_footer(text=fmt(w_footer, member))
                if w_image: embed.set_image(url=w_image)
                
                # If no msg_content set, default to a ping so they see it
                if not msg_content: 
                    msg_content = "{mention}"
                
                try:
                    await channel.send(content=fmt(msg_content, member), embed=embed)
                except Exception as e:
                    print(f"Error sending welcome embed: {e}")
                    # Fallback
                    await channel.send(f"Welcome {member.mention} to {member.guild.name}!")
            else:
                # Old simple text style
                msg_format = msg_content or "Welcome to the server, {mention}!"
                try:
                    await channel.send(fmt(msg_format, member))
                except Exception as e:
                    print(f"Error sending welcome message: {e}")
                    await channel.send(f"Welcome to the server, {member.mention}!")

    # Welcome DM
    dm_format = g_data['config'].get('welcome_dm') or "Welcome to {server}! We're glad to have you here."
    try:
        dm_msg = dm_format.format(mention=member.mention, user=member.name, server=member.guild.name, members=member.guild.member_count)
        await member.send(dm_msg)
    except Exception as e:
        pass # User has DMs closed or format error

    # Invite Tracking
    invites_before_join = invites_cache.get(member.guild.id, {})
    invites_after_join = await member.guild.invites()
    
    used_invite = None
    for invite in invites_after_join:
        if invite.code in invites_before_join:
            if invite.uses > invites_before_join[invite.code].uses:
                used_invite = invite
                break
    
    # Update cache
    invites_cache[member.guild.id] = {invite.code: invite for invite in invites_after_join}
    
    if used_invite:
        log_action(member.guild, f"Member Joined: {member.name} ({member.id}). Invited by: {used_invite.inviter.name} (Code: {used_invite.code})")
    else:
        log_action(member.guild, f"Member Joined: {member.name} ({member.id}). Invite not found (possibly vanity or temporary).")
    role_id = g_data['config']['auto_role_id']
    if role_id:
        role = member.guild.get_role(role_id)
        if role:
            await member.add_roles(role)
    save_data(bot_data)

@bot.event
async def on_member_remove(member):
    g_data = get_guild_data(member.guild.id)
    # Goodbye Message
    channel_id = g_data['config'].get('goodbye_channel_id')
    if channel_id:
        channel = bot.get_channel(channel_id)
        if channel:
             await channel.send(f"Goodbye, {member.name}!")
    
    # Log
    log_action(member.guild, f"Member Left: {member.name} ({member.id})")

    try:
        async for entry in member.guild.audit_logs(limit=4, action=discord.AuditLogAction.kick):
            if not entry.target or entry.target.id != member.id:
                continue
            entry_time = entry.created_at.replace(tzinfo=None)
            if (datetime.now() - entry_time).total_seconds() > 20:
                continue

            kick_key = f"{member.guild.id}:{member.id}"
            command_kick_ts = recent_kick_actions.get(kick_key)
            if command_kick_ts and (now_timestamp() - command_kick_ts) < 20:
                recent_kick_actions.pop(kick_key, None)
                return

            add_mod_heat_action(member.guild.id, member.id, "Kick", 30, entry.user or "Unknown", "Kick detected from audit log/event")
            await application_manager.mirror_penalty_to_voucher(
                member.guild,
                member.id,
                "Kick",
                30,
                entry.user or "Unknown",
                "Kick detected from audit log/event"
            )
            break
    except Exception:
        pass

@bot.event
async def on_invite_create(invite):
    if invite.guild.id not in invites_cache:
        invites_cache[invite.guild.id] = {}
    invites_cache[invite.guild.id][invite.code] = invite
    log_action(invite.guild, f"Invite Created: {invite.code} by {invite.inviter.name}")

@bot.event
async def on_invite_delete(invite):
    if invite.guild.id in invites_cache and invite.code in invites_cache[invite.guild.id]:
        del invites_cache[invite.guild.id][invite.code]
    log_action(invite.guild, f"Invite Deleted: {invite.code}")

@bot.event
async def on_member_update(before, after):
    g_data = get_guild_data(after.guild.id)
    if before.nick != after.nick:
        actor = await fetch_recent_nick_actor(after.guild, after.id)
        nick_history = g_data["nickname_history"].setdefault(str(after.id), [])
        change_ts = now_timestamp()

        if nick_history and nick_history[-1].get("ended_at") is None:
            nick_history[-1]["ended_at"] = change_ts

        if after.nick:
            nick_history.append({
                "nickname": after.nick,
                "set_at": change_ts,
                "ended_at": None,
                "changed_by": str(actor) if actor else "Unknown/self-change"
            })
        g_data["nickname_history"][str(after.id)] = nick_history[-MAX_NICKNAME_HISTORY:]
        save_data(bot_data)
    # Booster Thanks
    if not before.premium_since and after.premium_since:
        channel_id = g_data['config'].get('booster_channel_id') or g_data['config']['welcome_channel_id']
        if channel_id:
            channel = bot.get_channel(channel_id)
            if channel:
                await channel.send(f"Thank you {after.mention} for boosting the server! 🚀")
        log_action(after.guild, f"Member Boosted: {after.name}")

@bot.event
async def on_presence_update(before, after):
    if after.bot or not after.guild:
        return
    if after.status == discord.Status.offline:
        return
    g_data = get_guild_data(after.guild.id)
    touch_user_activity(g_data, after.id, seen=True)

@bot.event
async def on_voice_state_update(member, before, after):
    if member.bot or not member.guild:
        return

    g_data = get_guild_data(member.guild.id)

    if before.channel:
        await cleanup_temp_voice_channel(member.guild, before.channel)

    if not after.channel:
        return
    if not is_join_to_create_channel(after.channel):
        return

    temp_channel_name = build_temp_voice_name(member.guild, member.display_name)
    try:
        temp_channel = await member.guild.create_voice_channel(
            name=temp_channel_name,
            category=after.channel.category,
            bitrate=after.channel.bitrate,
            user_limit=0 if after.channel.user_limit == 1 else after.channel.user_limit,
            position=after.channel.position + 1,
            overwrites=after.channel.overwrites,
            rtc_region=after.channel.rtc_region,
            video_quality_mode=after.channel.video_quality_mode,
            reason=f"Join-to-create channel for {member}"
        )
    except Exception as e:
        try:
            await member.send(f"Failed to create your temporary voice channel: {e}")
        except Exception:
            pass
        return

    g_data["temp_voice_channels"][str(temp_channel.id)] = {
        "owner_id": member.id,
        "created_at": now_timestamp(),
        "source_channel_id": after.channel.id
    }
    save_data(bot_data)

    try:
        await member.move_to(temp_channel, reason="Join-to-create voice channel")
    except Exception:
        del g_data["temp_voice_channels"][str(temp_channel.id)]
        save_data(bot_data)
        try:
            await temp_channel.delete(reason="Failed to move user into temporary voice channel")
        except Exception:
            pass

@bot.event
async def on_member_ban(guild, user):
    log_action(guild, f"Member Banned: {user.name} ({user.id})")
    executor = None

    # Anti-Nuke: Check audit logs to see who banned
    try:
        async for entry in guild.audit_logs(limit=3, action=discord.AuditLogAction.ban):
            if not entry.target or entry.target.id != user.id:
                continue
            executor = entry.user
            if executor.id == bot.user.id:
                return

            check = nuke_check[executor.id]
            check.append(datetime.now())

            if len(check) == 5 and (check[-1] - check[0]).total_seconds() < 10:
                try:
                    await guild.ban(executor, reason="Anti-Nuke: Banning too fast")
                    log_action(guild, f"ANTI-NUKE TRIGGERED: Banned {executor.name} for mass banning.")
                except Exception as e:
                    log_action(guild, f"ANTI-NUKE FAILED: Could not ban {executor.name}: {e}")
            break
    except Exception:
        executor = None

    ban_key = f"{guild.id}:{user.id}"
    command_ban_ts = recent_ban_actions.get(ban_key)
    if command_ban_ts and (now_timestamp() - command_ban_ts) < 20:
        recent_ban_actions.pop(ban_key, None)
        return

    add_mod_heat_action(
        guild.id,
        user.id,
        "Ban",
        40,
        executor or "Unknown",
        "Ban detected from audit log/event"
    )
    await application_manager.mirror_penalty_to_voucher(
        guild,
        user.id,
        "Ban",
        40,
        executor or "Unknown",
        "Ban detected from audit log/event"
    )

@bot.event
async def on_member_unban(guild, user):
    log_action(guild, f"Member Unbanned: {user.name} ({user.id})")

@bot.event
async def on_guild_channel_delete(channel):
    guild = channel.guild
    if not guild:
        return
    log_action(guild, f"Channel Deleted: {channel.name}")
    executor = await is_recent_audit_action(guild, discord.AuditLogAction.channel_delete, channel.id)
    if executor:
        await register_nuke_action(guild, executor, channel_delete_heat, "mass channel deletion")

@bot.event
async def on_guild_channel_create(channel):
    guild = channel.guild
    if not guild:
        return
    executor = await is_recent_audit_action(guild, discord.AuditLogAction.channel_create, channel.id)
    if executor:
        cutoff = now_timestamp() - RECENT_CREATION_RETENTION_SECONDS
        creations = recent_channel_creations[executor.id]
        creations[:] = [c for c in creations if c[1] >= cutoff]
        creations.append((channel.id, now_timestamp()))
        await register_nuke_action(guild, executor, channel_create_heat, "mass channel creation")

@bot.event
async def on_guild_channel_update(before, after):
    guild = after.guild
    if not guild or before.name == after.name:
        return
    executor = await is_recent_audit_action(guild, discord.AuditLogAction.channel_update, after.id)
    if executor:
        await register_nuke_action(guild, executor, channel_update_heat, "mass channel rename")

@bot.event
async def on_guild_role_delete(role):
    guild = role.guild
    if not guild:
        return
    executor = await is_recent_audit_action(guild, discord.AuditLogAction.role_delete, role.id)
    if executor:
        await register_nuke_action(guild, executor, role_delete_heat, "mass role deletion")

@bot.event
async def on_webhooks_update(channel):
    guild = channel.guild
    if not guild:
        return
    executor = await is_recent_audit_action(guild, discord.AuditLogAction.webhook_create, None)
    if executor:
        await register_nuke_action(guild, executor, webhook_create_heat, "mass webhook creation")

@bot.event
async def on_message_delete(message):
    if not message.guild or message.author.bot:
        return

    ghost_data = recent_mention_messages.pop(message.id, None)
    if ghost_data:
        deleted_within = now_timestamp() - ghost_data.get("created_ts", 0)
        if deleted_within <= GHOST_PING_WINDOW_SECONDS and not is_user_whitelisted(message.guild.id, message.author.id):
            pinged_ids = [uid for uid in ghost_data.get("pinged_ids", []) if uid != message.author.id]
            if pinged_ids:
                g_data = get_guild_data(message.guild.id)
                entry = {
                    "timestamp": now_timestamp(),
                    "author_id": message.author.id,
                    "author_name": str(message.author),
                    "channel_id": message.channel.id,
                    "pinged_ids": pinged_ids,
                    "content": message.content or "[No content]"
                }
                g_data["ghost_ping_logs"].append(entry)
                g_data["ghost_ping_logs"] = g_data["ghost_ping_logs"][-MAX_GHOST_PING_LOGS:]
                save_data(bot_data)

                pinged_mentions = ", ".join(f"<@{uid}>" for uid in pinged_ids)
                await send_log(
                    message.guild,
                    f"GHOST PING DETECTED | Sender: {message.author.mention} | Pinged: {pinged_mentions} | "
                    f"Channel: {message.channel.mention} | Content: {entry['content']}"
                )

    log_action(message.guild, f"Message deleted in {message.channel.mention} by {message.author}: {message.content}")

@bot.event
async def on_message(message):
    if message.author.bot:
        return
    if not message.guild:
        return

    g_data = get_guild_data(message.guild.id)
    user_id = str(message.author.id)

    increment_message_count(g_data, message.author.id)
    touch_user_activity(g_data, message.author.id, seen=True, messaged=True)

    if user_id in g_data["ghost_activity_dismissed"]:
        del g_data["ghost_activity_dismissed"][user_id]
        save_data(bot_data)

    cleanup_recent_mention_cache()
    pinged_user_ids = [u.id for u in message.mentions if u.id != message.author.id and not u.bot]
    if pinged_user_ids:
        recent_mention_messages[message.id] = {
            "created_ts": now_timestamp(),
            "guild_id": message.guild.id,
            "channel_id": message.channel.id,
            "author_id": message.author.id,
            "pinged_ids": pinged_user_ids,
            "content": message.content or "[No content]"
        }

    # Anti-Spam
    now = datetime.now()
    check = spam_check[message.author.id]
    check.append(now)
    if len(check) == 10 and (check[-1] - check[0]).total_seconds() < 10:
        try:
            await message.author.timeout(timeout_until(10), reason="Anti-Spam: Sending messages too fast")
            await message.channel.send(f"{message.author.mention} has been timed out for 10 minutes for spamming.", delete_after=10)
            log_action(message.guild, f"Anti-Spam Triggered: {message.author} timed out for 10m.")
            # Purge spam
            await message.channel.purge(limit=10, check=lambda m: m.author == message.author)
        except Exception as e:
            print(f"Failed to timeout spammer: {e}")

    # Anti-Nuke: compromised account posting the same message (text and/or image) into many channels at once
    text_key = message.content.strip().lower()
    attachment_key = tuple(sorted((a.filename, a.size) for a in message.attachments))
    content_key = (text_key, attachment_key)
    if (text_key or attachment_key) and not is_user_whitelisted(message.guild.id, message.author.id):
        tracker = cross_channel_spam_tracker[message.author.id]
        tracker.append((message.channel.id, content_key, now_timestamp(), message))
        cutoff = now_timestamp() - CROSS_CHANNEL_SPAM_WINDOW_SECONDS
        tracker = [t for t in tracker if t[2] >= cutoff]
        cross_channel_spam_tracker[message.author.id] = tracker

        matching = [t for t in tracker if t[1] == content_key]
        distinct_channels = {t[0] for t in matching}
        if len(distinct_channels) >= CROSS_CHANNEL_SPAM_MIN_CHANNELS:
            cross_channel_spam_tracker[message.author.id] = []
            await handle_compromised_account(message.guild, message.author, matching)
            return

    # Leveling
    if user_id not in g_data['levels']:
        g_data['levels'][user_id] = {'xp': 0, 'level': 1}
    
    g_data['levels'][user_id]['xp'] += 10 # 10 XP per message
    xp = g_data['levels'][user_id]['xp']
    lvl = g_data['levels'][user_id]['level']
    
    if xp >= lvl * 100:
        g_data['levels'][user_id]['level'] += 1
        g_data['levels'][user_id]['xp'] = 0
        await message.channel.send(f"Level Up! {message.author.mention} is now level {lvl + 1}!")
        save_data(bot_data)
    else:
        # Save periodically or on every message (simple but IO heavy)
        if xp % 50 == 0: 
            save_data(bot_data)

    # Sticky Messages
    g_data = get_guild_data(message.guild.id)
    sticky = g_data.get('sticky_messages', {}).get(str(message.channel.id))
    if sticky:
        # Avoid infinite loop: don't reply to self sticky
        # But we need to delete the OLD sticky if it wasn't the last message
        # And send a new one.
        
        # Check if the last message in channel was the sticky message sent by bot
        # If so, do nothing.
        # If not, delete old, send new.
        
        # We store the last_msg_id of the sticky message
        last_sticky_id = sticky.get('last_msg_id')
        
        # To avoid rate limits, only update if the last sticky is "buried"
        # Or simple logic: Always delete old, send new.
        if last_sticky_id:
            try:
                old_msg = await message.channel.fetch_message(last_sticky_id)
                await old_msg.delete()
            except:
                pass # Already deleted or not found
        
        # Send new sticky
        try:
            new_msg = await message.channel.send(f"**📌 Sticky Message:**\n{sticky['message']}")
            sticky['last_msg_id'] = new_msg.id
            save_data(bot_data)
        except Exception as e:
            print(f"Failed to send sticky: {e}")

        except Exception as e:
            print(f"Failed to send sticky: {e}")

    # Auto-Replies
    if 'auto_replies' in g_data:
        content = message.content.lower()
        for trigger, response in g_data['auto_replies'].items():
            if trigger.lower() in content:
                await message.channel.send(response)
                # break # Uncomment to only allow one reply per message
                
    # await bot.process_commands(message) # Disabled prefix commands

# Helper for Logging
def log_action(guild, content):
    if not guild: return
    g_data = get_guild_data(guild.id)
    channel_id = g_data['config']['log_channel_id']
    if not channel_id: return
    
    # We need to dispatch a task because this is sync function or we can make it async
    # Since we call it from async functions, better to make it async or use loop
    pass 
    # NOTE: Changed to async capable
    asyncio.create_task(send_log(guild, content))

async def send_log(guild, content):
    if not guild: return
    g_data = get_guild_data(guild.id)
    channel_id = g_data['config']['log_channel_id']
    if not channel_id: return
    channel = guild.get_channel(channel_id)
    if not channel: return
    embed = discord.Embed(description=content, color=discord.Color.blue(), timestamp=datetime.now())
    try:
        await channel.send(embed=embed)
    except (discord.NotFound, discord.Forbidden, discord.HTTPException) as e:
        print(f"[send_log] Could not send to log channel {channel_id} in '{guild.name}': {e}")

music_manager.send_log = send_log

def is_staff(interaction: discord.Interaction):
    # 1. Admin always allowed
    if interaction.user.guild_permissions.administrator:
        return True
    
    # 2. Manage Guild always allowed (fallback)
    if interaction.user.guild_permissions.manage_guild:
        return True

    # 3. Check Staff Role
    g_data = get_guild_data(interaction.guild_id)
    staff_role_id = g_data['config'].get('staff_role_id')
    if staff_role_id:
        role = interaction.guild.get_role(staff_role_id)
        if role and role in interaction.user.roles:
            return True
            
    return False

def is_admin(interaction: discord.Interaction):
    return interaction.user.guild_permissions.administrator

def now_timestamp():
    return datetime.now().timestamp()

def format_ts(timestamp, style="f"):
    if not timestamp:
        return "Unknown"
    try:
        return discord.utils.format_dt(datetime.fromtimestamp(timestamp), style=style)
    except Exception:
        return "Unknown"

def is_user_whitelisted(guild_id, user_id):
    g_data = get_guild_data(guild_id)
    return str(user_id) in g_data.get("whitelist", [])

def serialize_channel_overwrites(channel):
    overwrites = []
    for target, overwrite in channel.overwrites.items():
        allow, deny = overwrite.pair()
        overwrites.append({
            "type": "role" if isinstance(target, discord.Role) else "member",
            "id": target.id,
            "allow": allow.value,
            "deny": deny.value,
        })
    return overwrites

def build_overwrites(guild, overwrite_list, id_map):
    result = {}
    for ow in overwrite_list:
        target_id = id_map.get(ow["id"], ow["id"])
        target = guild.get_role(target_id) if ow["type"] == "role" else guild.get_member(target_id)
        if not target:
            continue
        allow = discord.Permissions(ow["allow"])
        deny = discord.Permissions(ow["deny"])
        result[target] = discord.PermissionOverwrite.from_pair(allow, deny)
    return result

def snapshot_guild_state(guild):
    """Capture roles/channels well enough to recreate them after a nuke wipes the server."""
    roles = []
    for role in guild.roles:
        if role.is_default() or role.managed:
            continue
        roles.append({
            "id": role.id,
            "name": role.name,
            "permissions": role.permissions.value,
            "color": role.color.value,
            "hoist": role.hoist,
            "mentionable": role.mentionable,
            "position": role.position,
        })

    channels = []
    for channel in guild.channels:
        channels.append({
            "id": channel.id,
            "name": channel.name,
            "type": str(channel.type),
            "category_id": channel.category_id,
            "position": channel.position,
            "overwrites": serialize_channel_overwrites(channel),
            "topic": getattr(channel, "topic", None),
            "nsfw": getattr(channel, "nsfw", False),
            "slowmode_delay": getattr(channel, "slowmode_delay", 0),
            "bitrate": getattr(channel, "bitrate", None),
            "user_limit": getattr(channel, "user_limit", None),
        })

    g_data = get_guild_data(guild.id)
    g_data["nuke_snapshot"] = {
        "roles": roles,
        "channels": channels,
        "snapshot_at": now_timestamp(),
    }
    save_data(bot_data)

def remap_guild_config(g_data, id_map):
    """After recreating roles/channels with new ids, repoint every setting that stored the old id."""
    if not id_map:
        return

    config = g_data.get("config", {})
    config_id_fields = [
        "log_channel_id", "welcome_channel_id", "goodbye_channel_id", "verify_role_id",
        "auto_role_id", "announcement_channel_id", "ticket_category_id", "staff_role_id",
        "suggestion_channel_id", "booster_channel_id", "application_panel_channel_id",
        "application_review_channel_id", "application_role_id",
    ]
    for field in config_id_fields:
        old_id = config.get(field)
        if old_id and old_id in id_map and id_map[old_id] != old_id:
            config[field] = id_map[old_id]

    for level_key, role_id in list(g_data.get("rank_roles", {}).items()):
        if role_id in id_map and id_map[role_id] != role_id:
            g_data["rank_roles"][level_key] = id_map[role_id]

    lockdown_channels = g_data.get("lockdown_state", {}).get("channels", {})
    if lockdown_channels:
        g_data["lockdown_state"]["channels"] = {
            str(id_map.get(int(cid), int(cid))): value for cid, value in lockdown_channels.items()
        }

    temp_voice = g_data.get("temp_voice_channels", {})
    if temp_voice:
        remapped = {}
        for cid, value in temp_voice.items():
            if isinstance(value, dict) and value.get("source_channel_id") in id_map:
                value["source_channel_id"] = id_map[value["source_channel_id"]]
            remapped[str(id_map.get(int(cid), int(cid)))] = value
        g_data["temp_voice_channels"] = remapped

    sticky = g_data.get("sticky_messages", {})
    if sticky:
        g_data["sticky_messages"] = {
            str(id_map.get(int(cid), int(cid))): value for cid, value in sticky.items()
        }

async def auto_restore_from_snapshot(guild, reason="Anti-Nuke auto-restore"):
    """Recreate any roles/channels missing since the last snapshot and repoint bot config to the new ids."""
    g_data = get_guild_data(guild.id)
    snapshot = g_data.get("nuke_snapshot") or {}
    snap_roles = snapshot.get("roles", [])
    snap_channels = snapshot.get("channels", [])
    if not snap_roles and not snap_channels:
        return None

    id_map = {}
    recreated_roles = 0
    recreated_channels = 0

    for r_data in sorted(snap_roles, key=lambda r: r["position"]):
        existing = guild.get_role(r_data["id"])
        if existing:
            id_map[r_data["id"]] = existing.id
            continue
        try:
            new_role = await guild.create_role(
                name=r_data["name"],
                permissions=discord.Permissions(r_data["permissions"]),
                color=discord.Color(r_data["color"]),
                hoist=r_data["hoist"],
                mentionable=r_data["mentionable"],
                reason=reason,
            )
            id_map[r_data["id"]] = new_role.id
            recreated_roles += 1
        except Exception as e:
            print(f"[anti-nuke] Failed to recreate role '{r_data['name']}': {e}")

    for r_data in snap_roles:
        role_obj = guild.get_role(id_map.get(r_data["id"]))
        if role_obj:
            try:
                await role_obj.edit(position=r_data["position"], reason=reason)
            except Exception:
                pass

    categories = sorted((c for c in snap_channels if c["type"] == "category"), key=lambda c: c["position"])
    others = sorted((c for c in snap_channels if c["type"] != "category"), key=lambda c: c["position"])

    for c_data in categories:
        existing = guild.get_channel(c_data["id"])
        if existing:
            id_map[c_data["id"]] = existing.id
            continue
        try:
            new_cat = await guild.create_category(
                name=c_data["name"],
                overwrites=build_overwrites(guild, c_data["overwrites"], id_map),
                reason=reason,
            )
            id_map[c_data["id"]] = new_cat.id
            recreated_channels += 1
        except Exception as e:
            print(f"[anti-nuke] Failed to recreate category '{c_data['name']}': {e}")

    for c_data in others:
        existing = guild.get_channel(c_data["id"])
        if existing:
            id_map[c_data["id"]] = existing.id
            continue
        ctype = c_data["type"]
        overwrites = build_overwrites(guild, c_data["overwrites"], id_map)
        category_obj = guild.get_channel(id_map.get(c_data["category_id"], c_data["category_id"])) if c_data["category_id"] else None
        try:
            if "text" in ctype or "news" in ctype:
                new_ch = await guild.create_text_channel(
                    name=c_data["name"], category=category_obj, overwrites=overwrites,
                    topic=c_data.get("topic"), nsfw=c_data.get("nsfw", False),
                    slowmode_delay=c_data.get("slowmode_delay") or 0, reason=reason,
                )
            elif "voice" in ctype:
                new_ch = await guild.create_voice_channel(
                    name=c_data["name"], category=category_obj, overwrites=overwrites,
                    bitrate=c_data.get("bitrate") or 64000, user_limit=c_data.get("user_limit") or 0, reason=reason,
                )
            elif "stage" in ctype:
                new_ch = await guild.create_stage_channel(
                    name=c_data["name"], category=category_obj, overwrites=overwrites, reason=reason,
                )
            elif "forum" in ctype and hasattr(guild, "create_forum_channel"):
                new_ch = await guild.create_forum_channel(
                    name=c_data["name"], category=category_obj, overwrites=overwrites, reason=reason,
                )
            else:
                continue
            id_map[c_data["id"]] = new_ch.id
            recreated_channels += 1
        except Exception as e:
            print(f"[anti-nuke] Failed to recreate channel '{c_data['name']}': {e}")

    for c_data in categories + others:
        channel_obj = guild.get_channel(id_map.get(c_data["id"]))
        if channel_obj:
            try:
                await channel_obj.edit(position=c_data["position"], reason=reason)
            except Exception:
                pass

    remap_guild_config(g_data, id_map)
    save_data(bot_data)
    snapshot_guild_state(guild)

    return {"roles": recreated_roles, "channels": recreated_channels}

async def cleanup_nuker_channels(guild, member):
    """Delete the junk channels a flagged nuker created, instead of leaving them behind."""
    creations = recent_channel_creations.pop(member.id, [])
    if not creations:
        return 0

    cutoff = now_timestamp() - RECENT_CREATION_RETENTION_SECONDS
    deleted = 0
    for channel_id, created_at in creations:
        if created_at < cutoff:
            continue
        channel = guild.get_channel(channel_id)
        if not channel:
            continue
        try:
            await channel.delete(reason=f"Anti-Nuke: removing channel created by {member}")
            deleted += 1
        except Exception as e:
            print(f"[anti-nuke] Failed to delete junk channel '{channel.name}': {e}")
    return deleted

async def punish_nuker(guild, member, reason):
    """Strip every removable role and timeout a member caught performing nuke-like actions."""
    if not member or not guild or member.id == bot.user.id:
        return
    if is_user_whitelisted(guild.id, member.id):
        return

    try:
        removable_roles = [
            r for r in member.roles
            if r != guild.default_role and r < guild.me.top_role
        ]
        if removable_roles:
            await member.remove_roles(*removable_roles, reason=reason)
    except Exception as e:
        print(f"[anti-nuke] Failed to strip roles from {member}: {e}")

    try:
        await member.timeout(timeout_until(NUKE_TIMEOUT_MINUTES), reason=reason)
    except Exception as e:
        print(f"[anti-nuke] Failed to timeout {member}: {e}")

    add_mod_heat_action(guild.id, member.id, "Anti-Nuke", 100, bot.user, reason)

    deleted_junk_channels = 0
    try:
        deleted_junk_channels = await cleanup_nuker_channels(guild, member)
    except Exception as e:
        print(f"[anti-nuke] Failed to clean up channels created by {member}: {e}")

    restore_summary = None
    if guild.id not in guilds_restoring:
        guilds_restoring.add(guild.id)
        try:
            restore_summary = await auto_restore_from_snapshot(guild, reason=f"Auto-restore after: {reason}")
        except Exception as e:
            print(f"[anti-nuke] Auto-restore failed: {e}")
        finally:
            guilds_restoring.discard(guild.id)

    restore_text = " | No prior snapshot to restore from."
    if restore_summary:
        restore_text = (
            f" | Restored {restore_summary['roles']} role(s) and {restore_summary['channels']} "
            f"channel(s) from the last snapshot, and repointed bot config to the new ids."
        )

    junk_text = f" | Deleted {deleted_junk_channels} junk channel(s) created by the nuker." if deleted_junk_channels else ""

    await send_log(
        guild,
        f"🚨 **ANTI-NUKE TRIGGERED** | User: {member} ({member.id}) | Reason: {reason} | "
        f"Action: Roles stripped + timed out.{junk_text}{restore_text}"
    )

async def register_nuke_action(guild, executor, heat_store, label):
    """Record a destructive audit-log action by `executor` and punish on burst detection."""
    if not executor or executor.id == bot.user.id:
        return
    if executor.id == guild.owner_id:
        return
    if is_user_whitelisted(guild.id, executor.id):
        return

    member = guild.get_member(executor.id) or executor
    heat = heat_store[executor.id]
    heat.append(datetime.now(timezone.utc))
    if len(heat) >= NUKE_ACTION_THRESHOLD and (heat[-1] - heat[0]).total_seconds() < NUKE_ACTION_WINDOW_SECONDS:
        heat.clear()
        await punish_nuker(guild, member, f"Anti-Nuke: {label} detected")

async def is_recent_audit_action(guild, action, target_id, max_age_seconds=15):
    """Yield the audit-log entry's executor for a recent action against target_id, else None."""
    try:
        async for entry in guild.audit_logs(limit=5, action=action):
            if target_id is not None and (not entry.target or entry.target.id != target_id):
                continue
            age = (datetime.now(timezone.utc) - entry.created_at).total_seconds()
            if age > max_age_seconds:
                return None
            return entry.user
    except Exception:
        return None
    return None

async def handle_compromised_account(guild, member, matched_entries):
    """A member posted the same message into several channels in quick succession -
    treat this as a hijacked/compromised account: purge the messages and timeout."""
    for _, _, _, msg in matched_entries:
        try:
            await msg.delete()
        except Exception:
            pass

    reason = "Anti-Nuke: Possible compromised account - identical message spammed across channels"
    try:
        await member.timeout(timeout_until(COMPROMISED_ACCOUNT_TIMEOUT_MINUTES), reason=reason)
    except Exception as e:
        print(f"[anti-nuke] Failed to timeout compromised account {member}: {e}")

    add_mod_heat_action(guild.id, member.id, "Anti-Nuke", 80, bot.user, reason)
    distinct_channels = len({e[0] for e in matched_entries})
    await send_log(
        guild,
        f"🚨 **COMPROMISED ACCOUNT DETECTED** | User: {member} ({member.id}) | "
        f"Same message sent across {distinct_channels} channels | "
        f"Action: Messages purged + timed out for 2 hours."
    )

def add_user_to_whitelist(g_data, user_id):
    uid = str(user_id)
    if uid in g_data["whitelist"]:
        return False
    g_data["whitelist"].append(uid)
    g_data["whitelist"].sort(key=lambda x: int(x))
    return True

def remove_user_from_whitelist(g_data, user_id):
    uid = str(user_id)
    if uid not in g_data["whitelist"]:
        return False
    g_data["whitelist"].remove(uid)
    return True

def get_message_count(g_data, user_id):
    uid = str(user_id)
    user_stats = g_data["message_stats"].get(uid, {})
    return int(user_stats.get("messages_sent", 0))

def increment_message_count(g_data, user_id):
    uid = str(user_id)
    if uid not in g_data["message_stats"]:
        g_data["message_stats"][uid] = {"messages_sent": 0}
    g_data["message_stats"][uid]["messages_sent"] = int(g_data["message_stats"][uid].get("messages_sent", 0)) + 1

def touch_user_activity(g_data, user_id, seen=False, messaged=False):
    uid = str(user_id)
    if uid not in g_data["user_activity"]:
        g_data["user_activity"][uid] = {"last_seen_ts": None, "last_message_ts": None}
    now_ts = now_timestamp()
    if seen or messaged:
        g_data["user_activity"][uid]["last_seen_ts"] = now_ts
    if messaged:
        g_data["user_activity"][uid]["last_message_ts"] = now_ts

def cleanup_recent_mention_cache():
    cutoff = now_timestamp() - 120
    stale_ids = [msg_id for msg_id, data in recent_mention_messages.items() if data.get("created_ts", 0) < cutoff]
    for msg_id in stale_ids:
        recent_mention_messages.pop(msg_id, None)

def is_join_to_create_channel(channel):
    if not isinstance(channel, discord.VoiceChannel):
        return False
    normalized_name = channel.name.strip().casefold()
    return normalized_name == "join to create"

def build_temp_voice_name(guild, display_name):
    base_name = f"{display_name}'s VC"
    existing_names = {channel.name for channel in guild.voice_channels}
    if base_name not in existing_names:
        return base_name

    counter = 2
    while True:
        candidate = f"{base_name} {counter}"
        if candidate not in existing_names:
            return candidate
        counter += 1

async def cleanup_temp_voice_channel(guild, channel):
    if not guild or not channel:
        return

    g_data = get_guild_data(guild.id)
    channel_id = str(channel.id)
    if channel_id not in g_data.get("temp_voice_channels", {}):
        return
    if len(channel.members) > 0:
        return

    del g_data["temp_voice_channels"][channel_id]
    save_data(bot_data)
    try:
        await channel.delete(reason="Temporary voice channel is empty")
    except Exception:
        pass

async def restore_temp_voice_channels():
    for guild in bot.guilds:
        g_data = get_guild_data(guild.id)
        tracked_channels = list(g_data.get("temp_voice_channels", {}).keys())
        changed = False

        for channel_id in tracked_channels:
            channel = guild.get_channel(int(channel_id))
            if not channel:
                del g_data["temp_voice_channels"][channel_id]
                changed = True
                continue
            if len(channel.members) == 0:
                del g_data["temp_voice_channels"][channel_id]
                changed = True
                try:
                    await channel.delete(reason="Cleaning up stale temporary voice channel")
                except Exception:
                    pass

        if changed:
            save_data(bot_data)

def serialize_overwrite(overwrite):
    if overwrite is None or overwrite.is_empty():
        return None
    allow, deny = overwrite.pair()
    return {"allow": allow.value, "deny": deny.value}

def deserialize_overwrite(data):
    if not data:
        return None
    allow = discord.Permissions(int(data.get("allow", 0)))
    deny = discord.Permissions(int(data.get("deny", 0)))
    return discord.PermissionOverwrite.from_pair(allow, deny)

def parse_duration_to_seconds(duration):
    if not duration:
        return None
    value = duration.strip().lower()
    match = re.fullmatch(r"(\d+)([smhd])", value)
    if not match:
        return None
    amount = int(match.group(1))
    unit = match.group(2)
    if unit == "s":
        return amount
    if unit == "m":
        return amount * 60
    if unit == "h":
        return amount * 3600
    if unit == "d":
        return amount * 86400
    return None

def format_seconds(seconds):
    if seconds is None:
        return "None"
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    if seconds < 86400:
        return f"{seconds // 3600}h"
    return f"{seconds // 86400}d"

def get_public_lockdown_channels(guild):
    channels = []
    for channel in guild.text_channels:
        perms = channel.permissions_for(guild.default_role)
        if perms.view_channel and perms.send_messages:
            channels.append(channel)
    return channels

async def apply_lockdown_whitelist_override(guild, g_data, member, add_override):
    state = g_data["lockdown_state"]
    if not state.get("active", False):
        return

    for channel_id, channel_state in state.get("channels", {}).items():
        channel = guild.get_channel(int(channel_id))
        if not channel:
            continue
        uid = str(member.id)
        previous_whitelist = channel_state.setdefault("whitelist", {})
        if add_override:
            if uid not in previous_whitelist:
                previous_whitelist[uid] = serialize_overwrite(channel.overwrites_for(member))
            overwrite = channel.overwrites_for(member)
            overwrite.send_messages = True
            try:
                await channel.set_permissions(member, overwrite=overwrite, reason="Lockdown whitelist override")
            except Exception:
                pass
        else:
            if uid not in previous_whitelist:
                continue
            previous = previous_whitelist.pop(uid, None)
            try:
                await channel.set_permissions(member, overwrite=deserialize_overwrite(previous), reason="Lockdown whitelist removal")
            except Exception:
                pass

async def start_lockdown(guild, actor, reason=None, duration_seconds=None):
    g_data = get_guild_data(guild.id)
    state = g_data["lockdown_state"]
    if state.get("active"):
        return False, "A lockdown is already in progress."

    channels = get_public_lockdown_channels(guild)
    if not channels:
        return False, "No public channels could be locked."

    lock_embed = discord.Embed(
        title="Lockdown Active",
        description="🔒 This channel is locked down. Please wait for further instructions.",
        color=discord.Color.red()
    )
    lock_embed.set_footer(text=f"Reason: {reason or 'No reason provided'}")

    state["active"] = True
    state["reason"] = reason or "No reason provided"
    state["started_at"] = now_timestamp()
    state["started_by"] = getattr(actor, "id", None)
    state["ends_at"] = state["started_at"] + duration_seconds if duration_seconds else None
    state["channels"] = {}
    affected_channels = 0

    for channel in channels:
        channel_state = {
            "everyone": serialize_overwrite(channel.overwrites_for(guild.default_role)),
            "whitelist": {}
        }
        state["channels"][str(channel.id)] = channel_state

        everyone_overwrite = channel.overwrites_for(guild.default_role)
        everyone_overwrite.send_messages = False
        try:
            await channel.set_permissions(guild.default_role, overwrite=everyone_overwrite, reason=f"Lockdown by {actor}")
            await channel.send(embed=lock_embed)
            affected_channels += 1
        except Exception:
            state["channels"].pop(str(channel.id), None)
            continue

        for uid in g_data.get("whitelist", []):
            member = guild.get_member(int(uid))
            if not member:
                continue
            channel_state["whitelist"][uid] = serialize_overwrite(channel.overwrites_for(member))
            member_overwrite = channel.overwrites_for(member)
            member_overwrite.send_messages = True
            try:
                await channel.set_permissions(member, overwrite=member_overwrite, reason="Lockdown whitelist override")
            except Exception:
                pass

    if affected_channels == 0:
        state["active"] = False
        state["reason"] = None
        state["started_at"] = None
        state["started_by"] = None
        state["ends_at"] = None
        state["channels"] = {}
        return False, "Failed to lock any channels. Check bot permissions."

    save_data(bot_data)
    end_text = format_ts(state["ends_at"], "f") if state["ends_at"] else "Manual"
    await send_log(guild, f"LOCKDOWN STARTED by {actor} | Reason: {state['reason']} | Ends: {end_text}")
    return True, "Lockdown started."

async def end_lockdown(guild, actor_label="System"):
    g_data = get_guild_data(guild.id)
    state = g_data["lockdown_state"]
    if not state.get("active"):
        return False, "No active lockdown."

    unlock_embed = discord.Embed(
        title="Lockdown Lifted",
        description="🔓 Lockdown lifted. You may now chat normally.",
        color=discord.Color.green()
    )

    for channel_id, channel_state in state.get("channels", {}).items():
        channel = guild.get_channel(int(channel_id))
        if not channel:
            continue
        try:
            await channel.set_permissions(
                guild.default_role,
                overwrite=deserialize_overwrite(channel_state.get("everyone")),
                reason=f"Lockdown ended by {actor_label}"
            )
        except Exception:
            pass

        for uid, previous in channel_state.get("whitelist", {}).items():
            member = guild.get_member(int(uid))
            if not member:
                continue
            try:
                await channel.set_permissions(
                    member,
                    overwrite=deserialize_overwrite(previous),
                    reason=f"Lockdown ended by {actor_label}"
                )
            except Exception:
                pass
        try:
            await channel.send(embed=unlock_embed)
        except Exception:
            pass

    started_at = state.get("started_at")
    reason = state.get("reason") or "No reason provided"
    state["active"] = False
    state["reason"] = None
    state["started_at"] = None
    state["started_by"] = None
    state["ends_at"] = None
    state["channels"] = {}
    save_data(bot_data)

    await send_log(
        guild,
        f"LOCKDOWN ENDED by {actor_label} | Reason: {reason} | Started: {format_ts(started_at, 'f')} | Ended: {discord.utils.format_dt(datetime.now(), 'f')}"
    )
    return True, "Lockdown ended."

def get_mod_heat_bucket(score):
    if score <= 20:
        return "Cool"
    if score <= 50:
        return "Warm"
    if score <= 80:
        return "Hot"
    return "Critical"

def ensure_mod_heat_seed(g_data, user_id):
    uid = str(user_id)
    if uid not in g_data["mod_heat"]:
        g_data["mod_heat"][uid] = {"score": 0, "history": [], "seeded_from_warns": False}
    heat_data = g_data["mod_heat"][uid]
    if "score" not in heat_data:
        heat_data["score"] = 0
    if "history" not in heat_data:
        heat_data["history"] = []
    if "seeded_from_warns" not in heat_data:
        heat_data["seeded_from_warns"] = False

    if heat_data["seeded_from_warns"]:
        return heat_data

    warns = g_data.get("warns", {}).get(uid, [])
    for warn_entry in warns:
        heat_data["score"] += 10
        heat_data["history"].append({
            "time": warn_entry.get("time", str(datetime.now())),
            "action": "Warning",
            "points": 10,
            "moderator": warn_entry.get("author", "Unknown"),
            "reason": warn_entry.get("reason", "No reason provided"),
            "seeded": True
        })
    heat_data["history"] = heat_data["history"][-MAX_MOD_HEAT_HISTORY:]
    heat_data["seeded_from_warns"] = True
    return heat_data

def add_mod_heat_action(guild_id, user_id, action, points, moderator, reason="No reason provided"):
    g_data = get_guild_data(guild_id)
    heat_data = ensure_mod_heat_seed(g_data, user_id)
    heat_data["score"] += points
    heat_data["history"].append({
        "time": str(datetime.now()),
        "action": action,
        "points": points,
        "moderator": str(moderator),
        "reason": reason
    })
    heat_data["history"] = heat_data["history"][-MAX_MOD_HEAT_HISTORY:]
    save_data(bot_data)

application_manager = ApplicationManager(
    bot,
    get_guild_data=get_guild_data,
    save_data=save_data,
    send_log=send_log,
    is_staff=is_staff,
    ensure_mod_heat_seed=ensure_mod_heat_seed,
    add_mod_heat_action=add_mod_heat_action,
    now_timestamp=now_timestamp,
    format_ts=format_ts,
    recent_ban_actions=recent_ban_actions,
    recent_kick_actions=recent_kick_actions,
)

async def fetch_recent_nick_actor(guild, member_id):
    try:
        async for entry in guild.audit_logs(limit=6, action=discord.AuditLogAction.member_update):
            if not entry.target or entry.target.id != member_id:
                continue
            entry_time = entry.created_at.replace(tzinfo=None)
            if (datetime.now() - entry_time).total_seconds() > 20:
                continue
            return entry.user
    except Exception:
        return None
    return None

def get_ghost_activity_flags(guild, g_data):
    flags = []
    now = datetime.now()
    whitelist = set(g_data.get("whitelist", []))
    dismissed = g_data.get("ghost_activity_dismissed", {})

    for member in guild.members:
        if member.bot:
            continue
        uid = str(member.id)
        if uid in whitelist:
            continue
        if uid in dismissed:
            continue
        if not member.joined_at:
            continue
        joined_age_days = (now - member.joined_at.replace(tzinfo=None)).days
        if joined_age_days < GHOST_ACTIVITY_DAYS:
            continue

        activity = g_data.get("user_activity", {}).get(uid, {})
        last_seen_ts = activity.get("last_seen_ts")
        if not last_seen_ts:
            continue
        if now_timestamp() - float(last_seen_ts) > GHOST_ACTIVITY_DAYS * 86400:
            continue

        last_message_ts = activity.get("last_message_ts")
        if last_message_ts:
            days_since_message = int((now_timestamp() - float(last_message_ts)) // 86400)
        else:
            days_since_message = joined_age_days

        if days_since_message < GHOST_ACTIVITY_DAYS:
            continue

        flags.append({
            "member": member,
            "last_seen_ts": float(last_seen_ts),
            "days_since_message": days_since_message
        })
    return flags

async def post_ghost_activity_report(guild, flagged_users, automated=True):
    if not flagged_users:
        return

    title = "Ghost Activity Daily Scan" if automated else "Ghost Activity Report"
    embed = discord.Embed(title=title, color=discord.Color.orange())
    lines = []
    for item in flagged_users[:20]:
        member = item["member"]
        lines.append(
            f"👻 {member.mention} | Last seen: {format_ts(item['last_seen_ts'], 'R')} | "
            f"No messages: {item['days_since_message']}d | Joined: {discord.utils.format_dt(member.joined_at, 'd')} | Whitelisted: No"
        )
    embed.description = "\n".join(lines)
    if len(flagged_users) > 20:
        embed.set_footer(text=f"Showing 20/{len(flagged_users)} flagged users")

    g_data = get_guild_data(guild.id)
    channel_id = g_data["config"].get("log_channel_id")
    if not channel_id:
        return
    channel = guild.get_channel(channel_id)
    if channel:
        await channel.send(embed=embed)

admin_web = AdminWebServer(
    bot,
    enabled=ADMIN_WEB_ENABLED,
    host=ADMIN_WEB_HOST,
    port=ADMIN_WEB_PORT,
    password=ADMIN_WEB_PASSWORD,
    get_guild_data=get_guild_data,
    save_data=save_data,
    send_log=send_log,
    add_user_to_whitelist=add_user_to_whitelist,
    remove_user_from_whitelist=remove_user_from_whitelist,
    apply_lockdown_whitelist_override=apply_lockdown_whitelist_override,
    get_message_count=get_message_count,
    add_mod_heat_action=add_mod_heat_action,
    get_mod_heat_bucket=get_mod_heat_bucket,
    start_lockdown=start_lockdown,
    end_lockdown=end_lockdown,
    parse_duration_to_seconds=parse_duration_to_seconds,
    application_manager=application_manager,
    get_ghost_activity_flags=get_ghost_activity_flags,
    recent_ban_actions=recent_ban_actions,
    recent_kick_actions=recent_kick_actions,
    now_timestamp=now_timestamp,
)

# --- Commands ---

whitelist_group = app_commands.Group(name="whitelist", description="Manage whitelist users")
rank_role_group = app_commands.Group(name="rank-role", description="Manage rank milestone roles")
mod_heat_group = app_commands.Group(name="mod-heat", description="View/reset moderation heat")
lockdown_group = app_commands.Group(name="lockdown", description="Start or end lockdown")
ghost_activity_group = app_commands.Group(name="ghost-activity", description="Ghost activity tools")
antinuke_group = app_commands.Group(name="antinuke", description="Anti-nuke snapshot/restore tools")

@whitelist_group.command(name="add", description="Add a user to whitelist")
async def whitelist_add(interaction: discord.Interaction, member: discord.Member):
    if not is_admin(interaction):
        await safe_interaction_send(interaction, "Only admins can modify the whitelist.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    if not add_user_to_whitelist(g_data, member.id):
        await safe_interaction_send(interaction, f"{member.mention} is already whitelisted.", ephemeral=True)
        return
    await apply_lockdown_whitelist_override(interaction.guild, g_data, member, add_override=True)
    save_data(bot_data)
    await send_log(interaction.guild, f"WHITELIST ADD | User: {member} | By: {interaction.user} | Time: {datetime.now()}")
    await safe_interaction_send(interaction, f"{member.mention} added to whitelist.", ephemeral=True)

@whitelist_group.command(name="remove", description="Remove a user from whitelist")
async def whitelist_remove(interaction: discord.Interaction, member: discord.Member):
    if not is_admin(interaction):
        await safe_interaction_send(interaction, "Only admins can modify the whitelist.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    if not remove_user_from_whitelist(g_data, member.id):
        await safe_interaction_send(interaction, f"{member.mention} is not in whitelist.", ephemeral=True)
        return
    await apply_lockdown_whitelist_override(interaction.guild, g_data, member, add_override=False)
    save_data(bot_data)
    await send_log(interaction.guild, f"WHITELIST REMOVE | User: {member} | By: {interaction.user} | Time: {datetime.now()}")
    await safe_interaction_send(interaction, f"{member.mention} removed from whitelist.", ephemeral=True)

@whitelist_group.command(name="list", description="List whitelisted users")
async def whitelist_list(interaction: discord.Interaction):
    if not is_admin(interaction):
        await safe_interaction_send(interaction, "Only admins can view the whitelist.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    whitelist_ids = g_data.get("whitelist", [])
    if not whitelist_ids:
        await safe_interaction_send(interaction, "Whitelist is empty.", ephemeral=True)
        return
    embed = discord.Embed(title="Whitelisted Users", color=discord.Color.green())
    lines = []
    for uid in whitelist_ids:
        member = interaction.guild.get_member(int(uid))
        lines.append(member.mention if member else f"<@{uid}>")
    embed.description = "\n".join(lines[:50])
    if len(lines) > 50:
        embed.set_footer(text=f"Showing 50/{len(lines)} users")
    await safe_interaction_send(interaction, embed=embed, ephemeral=True)

@rank_role_group.command(name="add", description="Map a level milestone to a role")
async def rank_role_add(interaction: discord.Interaction, level: int, role: discord.Role):
    if not is_admin(interaction):
        await safe_interaction_send(interaction, "Only admins can manage rank roles.", ephemeral=True)
        return
    if level < 1:
        await safe_interaction_send(interaction, "Level must be at least 1.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    g_data["rank_roles"][str(level)] = role.id
    save_data(bot_data)
    await safe_interaction_send(interaction, f"Rank role set: Level {level} -> {role.mention}", ephemeral=True)

@rank_role_group.command(name="remove", description="Remove a milestone level mapping")
async def rank_role_remove(interaction: discord.Interaction, level: int):
    if not is_admin(interaction):
        await safe_interaction_send(interaction, "Only admins can manage rank roles.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    level_key = str(level)
    if level_key not in g_data["rank_roles"]:
        await safe_interaction_send(interaction, "No rank role mapping found for that level.", ephemeral=True)
        return
    del g_data["rank_roles"][level_key]
    save_data(bot_data)
    await safe_interaction_send(interaction, f"Removed rank role mapping for level {level}.", ephemeral=True)

@rank_role_group.command(name="list", description="List rank milestone role mappings")
async def rank_role_list(interaction: discord.Interaction):
    if not is_admin(interaction):
        await safe_interaction_send(interaction, "Only admins can manage rank roles.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    rank_roles = g_data.get("rank_roles", {})
    if not rank_roles:
        await safe_interaction_send(interaction, "No rank role mappings configured.", ephemeral=True)
        return
    embed = discord.Embed(title="Rank Role Mappings", color=discord.Color.blurple())
    rows = []
    for level_key, role_id in sorted(rank_roles.items(), key=lambda x: int(x[0])):
        role = interaction.guild.get_role(int(role_id))
        rows.append(f"Level {level_key}: {role.mention if role else f'Role {role_id}'}")
    embed.description = "\n".join(rows)
    await safe_interaction_send(interaction, embed=embed, ephemeral=True)

@bot.tree.command(name="rank", description="Show rank overview for a user")
async def rank(interaction: discord.Interaction, member: discord.Member = None):
    await safe_interaction_defer(interaction, ephemeral=True)

    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need staff permissions.", ephemeral=True)
        return

    cooldown_key = f"{interaction.guild_id}:{interaction.user.id}"
    last_used = rank_cooldowns.get(cooldown_key)
    now_ts = now_timestamp()
    if last_used and (now_ts - last_used) < RANK_COOLDOWN_SECONDS:
        remaining = int(RANK_COOLDOWN_SECONDS - (now_ts - last_used))
        await safe_interaction_send(interaction, f"Please wait {remaining}s before using /rank again.", ephemeral=True)
        return
    rank_cooldowns[cooldown_key] = now_ts

    g_data = get_guild_data(interaction.guild_id)
    member = member or interaction.user
    user_id = str(member.id)
    if user_id not in g_data["levels"]:
        await safe_interaction_send(interaction, "No rank data found for this user.", ephemeral=True)
        return

    target_data = g_data["levels"][user_id]
    ranked_users = []
    for uid, level_data in g_data["levels"].items():
        guild_member = interaction.guild.get_member(int(uid))
        if guild_member:
            ranked_users.append((uid, int(level_data.get("level", 1)), int(level_data.get("xp", 0))))
    ranked_users.sort(key=lambda x: (x[1], x[2]), reverse=True)
    rank_position = next((index + 1 for index, row in enumerate(ranked_users) if row[0] == user_id), None)

    user_level = int(target_data.get("level", 1))
    user_xp = int(target_data.get("xp", 0))
    messages_sent = get_message_count(g_data, member.id)
    time_in_server = discord.utils.format_dt(member.joined_at, "R") if member.joined_at else "Unknown"

    active_milestones = []
    for level_key, role_id in sorted(g_data.get("rank_roles", {}).items(), key=lambda x: int(x[0])):
        threshold = int(level_key)
        role = interaction.guild.get_role(int(role_id))
        if role and threshold <= user_level and role in member.roles:
            active_milestones.append(f"Level {threshold}: {role.mention}")

    embed = discord.Embed(title=f"Rank Overview: {member}", color=discord.Color.gold())
    embed.add_field(name="Current Level", value=str(user_level), inline=True)
    embed.add_field(name="Current XP", value=str(user_xp), inline=True)
    embed.add_field(name="Server Rank", value=f"#{rank_position or 'N/A'} of {len(interaction.guild.members)}", inline=True)
    embed.add_field(name="Messages Sent", value=str(messages_sent), inline=True)
    embed.add_field(name="Time In Server", value=time_in_server, inline=True)
    embed.add_field(name="Milestone Roles", value="\n".join(active_milestones) if active_milestones else "None", inline=False)
    await safe_interaction_send(interaction, embed=embed, ephemeral=True)

@bot.tree.command(name="sus-check", description="Run a suspicious-account check")
async def sus_check(interaction: discord.Interaction, member: discord.Member):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need staff permissions.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    account_age_days = (datetime.now() - member.created_at.replace(tzinfo=None)).days

    risk_label = "Low"
    risk_emoji = "🟢"
    if account_age_days < 30:
        risk_label = "High"
        risk_emoji = "🔴"
    elif account_age_days <= 90:
        risk_label = "Medium"
        risk_emoji = "🟡"

    whitelisted = is_user_whitelisted(interaction.guild_id, member.id)
    if whitelisted:
        risk_label = "Low"
        risk_emoji = "🟢"

    total_messages = get_message_count(g_data, member.id)
    embed = discord.Embed(title=f"Sus Check: {member}", color=discord.Color.orange())
    embed.add_field(name="Account Created", value=discord.utils.format_dt(member.created_at, "f"), inline=False)
    embed.add_field(name="Account Age", value=f"{account_age_days} days", inline=True)
    embed.add_field(name="Joined Server", value=discord.utils.format_dt(member.joined_at, "f") if member.joined_at else "Unknown", inline=True)
    embed.add_field(name="Total Messages", value=str(total_messages), inline=True)
    embed.add_field(name="Alt Risk Level", value=f"{risk_emoji} {risk_label}", inline=True)
    embed.add_field(name="Whitelist", value="✅ Whitelisted" if whitelisted else "No", inline=True)
    await safe_interaction_send(interaction, embed=embed, ephemeral=True)

@mod_heat_group.command(name="view", description="View moderation heat for a user")
async def mod_heat_view(interaction: discord.Interaction, member: discord.Member):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need staff permissions.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    heat_data = ensure_mod_heat_seed(g_data, member.id)
    save_data(bot_data)

    score = int(heat_data.get("score", 0))
    bucket = get_mod_heat_bucket(score)
    bucket_emoji = {"Cool": "🟢", "Warm": "🟡", "Hot": "🔴", "Critical": "💀"}[bucket]
    whitelisted = is_user_whitelisted(interaction.guild_id, member.id)

    embed = discord.Embed(title=f"Mod Heat: {member}", color=discord.Color.red())
    embed.add_field(name="Heat Score", value=f"{score}/100", inline=True)
    embed.add_field(name="Heat Level", value=f"{bucket_emoji} {bucket}", inline=True)
    embed.add_field(name="Whitelist", value="✅ Whitelisted" if whitelisted else "No", inline=True)

    history = heat_data.get("history", [])
    if history:
        lines = []
        for item in history[-20:][::-1]:
            lines.append(
                f"{item.get('time', 'Unknown')} | {item.get('action', 'Action')} "
                f"(+{item.get('points', 0)}) by {item.get('moderator', 'Unknown')}"
            )
        embed.add_field(name=f"History (Last {min(len(history), 20)} of {len(history)})", value="\n".join(lines), inline=False)
    else:
        embed.add_field(name="History", value="No moderation history found.", inline=False)
    await safe_interaction_send(interaction, embed=embed, ephemeral=True)

@mod_heat_group.command(name="reset", description="Reset moderation heat for a user")
async def mod_heat_reset(interaction: discord.Interaction, member: discord.Member):
    if not is_admin(interaction):
        await safe_interaction_send(interaction, "Only admins can reset mod heat.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    g_data["mod_heat"][str(member.id)] = {"score": 0, "history": [], "seeded_from_warns": True}
    save_data(bot_data)
    await send_log(interaction.guild, f"MOD HEAT RESET | User: {member} | By: {interaction.user} | Time: {datetime.now()}")
    await safe_interaction_send(interaction, f"Reset mod heat for {member.mention}.", ephemeral=True)

@lockdown_group.command(name="start", description="Start server lockdown")
async def lockdown_start(interaction: discord.Interaction, reason: str = None, duration: str = None):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need staff permissions.", ephemeral=True)
        return
    duration_seconds = parse_duration_to_seconds(duration) if duration else None
    if duration and duration_seconds is None:
        await safe_interaction_send(interaction, "Invalid duration format. Use values like 30m, 1h, 2d.", ephemeral=True)
        return
    if duration_seconds and duration_seconds > 3600 and not is_admin(interaction):
        await safe_interaction_send(interaction, "Only admins can set lockdown duration above 1 hour.", ephemeral=True)
        return

    await safe_interaction_defer(interaction, ephemeral=True)
    success, msg = await start_lockdown(interaction.guild, interaction.user, reason=reason, duration_seconds=duration_seconds)
    if success:
        duration_text = format_seconds(duration_seconds) if duration_seconds else "manual"
        await safe_interaction_send(interaction, f"{msg} Duration: {duration_text}.", ephemeral=True)
    else:
        await safe_interaction_send(interaction, msg, ephemeral=True)

@lockdown_group.command(name="end", description="End current lockdown")
async def lockdown_end(interaction: discord.Interaction):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need staff permissions.", ephemeral=True)
        return
    await safe_interaction_defer(interaction, ephemeral=True)
    success, msg = await end_lockdown(interaction.guild, actor_label=str(interaction.user))
    await safe_interaction_send(interaction, msg, ephemeral=True)

@bot.tree.command(name="nickname-history", description="Show tracked nickname history for a user")
async def nickname_history(interaction: discord.Interaction, member: discord.Member):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need staff permissions.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    history = g_data.get("nickname_history", {}).get(str(member.id), [])
    if not history:
        await safe_interaction_send(interaction, "No nickname history found for this user.", ephemeral=True)
        return

    embed = discord.Embed(title=f"Nickname History: {member}", color=discord.Color.blurple())
    embed.add_field(name="Current Nickname", value=member.nick or "None", inline=False)
    lines = []
    for idx, item in enumerate(history[-MAX_NICKNAME_HISTORY:], 1):
        lines.append(
            f"{idx}. {item.get('nickname', 'Unknown')} | Set: {format_ts(item.get('set_at'), 'f')} | "
            f"Ended: {format_ts(item.get('ended_at'), 'f') if item.get('ended_at') else 'Active'} | "
            f"By: {item.get('changed_by', 'Unknown')}"
        )
    embed.add_field(name="History", value="\n".join(lines[-20:]), inline=False)
    if len(lines) > 20:
        embed.set_footer(text=f"Showing 20/{len(lines)} tracked entries")
    await safe_interaction_send(interaction, embed=embed, ephemeral=True)

@ghost_activity_group.command(name="view", description="View current ghost activity flags")
async def ghost_activity_view(interaction: discord.Interaction):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need staff permissions.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    flagged_users = get_ghost_activity_flags(interaction.guild, g_data)
    if not flagged_users:
        await safe_interaction_send(interaction, "No ghost activity flags right now.", ephemeral=True)
        return
    embed = discord.Embed(title="Ghost Activity", color=discord.Color.orange())
    lines = []
    for item in flagged_users[:20]:
        member = item["member"]
        lines.append(
            f"👻 {member.mention} | Last seen: {format_ts(item['last_seen_ts'], 'R')} | "
            f"Days since message: {item['days_since_message']} | Joined: {discord.utils.format_dt(member.joined_at, 'd')} | Whitelisted: No"
        )
    embed.description = "\n".join(lines)
    if len(flagged_users) > 20:
        embed.set_footer(text=f"Showing 20/{len(flagged_users)} flagged users")
    await safe_interaction_send(interaction, embed=embed, ephemeral=True)

@ghost_activity_group.command(name="clear", description="Dismiss ghost activity for a user until next message")
async def ghost_activity_clear(interaction: discord.Interaction, member: discord.Member):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need staff permissions.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    g_data["ghost_activity_dismissed"][str(member.id)] = {"dismissed_at": now_timestamp(), "dismissed_by": str(interaction.user)}
    if len(g_data["ghost_activity_dismissed"]) > 1000:
        sorted_items = sorted(
            g_data["ghost_activity_dismissed"].items(),
            key=lambda item: item[1].get("dismissed_at", 0),
            reverse=True
        )
        g_data["ghost_activity_dismissed"] = dict(sorted_items[:1000])
    save_data(bot_data)
    await send_log(interaction.guild, f"GHOST ACTIVITY CLEAR | User: {member} | By: {interaction.user}")
    await safe_interaction_send(interaction, f"Ghost activity flag dismissed for {member.mention} until they message again.", ephemeral=True)

@antinuke_group.command(name="snapshot", description="Force an immediate anti-nuke snapshot of roles/channels")
async def antinuke_snapshot(interaction: discord.Interaction):
    if not is_admin(interaction):
        await safe_interaction_send(interaction, "Only admins can manage anti-nuke snapshots.", ephemeral=True)
        return
    snapshot_guild_state(interaction.guild)
    await safe_interaction_send(interaction, "Snapshot taken. This is what /antinuke restore will rebuild from if the server gets nuked.", ephemeral=True)

@antinuke_group.command(name="status", description="Show the last anti-nuke snapshot for this server")
async def antinuke_status(interaction: discord.Interaction):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need staff permissions.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    snapshot = g_data.get("nuke_snapshot") or {}
    snapshot_at = snapshot.get("snapshot_at")
    embed = discord.Embed(title="Anti-Nuke Snapshot Status", color=discord.Color.blurple())
    embed.add_field(name="Last Snapshot", value=format_ts(snapshot_at, "f") if snapshot_at else "Never", inline=False)
    embed.add_field(name="Roles Captured", value=str(len(snapshot.get("roles", []))), inline=True)
    embed.add_field(name="Channels Captured", value=str(len(snapshot.get("channels", []))), inline=True)
    embed.add_field(name="Auto-Snapshot Interval", value=f"{SNAPSHOT_INTERVAL_MINUTES}m", inline=True)
    await safe_interaction_send(interaction, embed=embed, ephemeral=True)

@antinuke_group.command(name="restore", description="Manually rebuild missing roles/channels from the last snapshot")
async def antinuke_restore(interaction: discord.Interaction):
    if not is_admin(interaction):
        await safe_interaction_send(interaction, "Only admins can trigger an anti-nuke restore.", ephemeral=True)
        return
    if interaction.guild.id in guilds_restoring:
        await safe_interaction_send(interaction, "A restore is already in progress for this server.", ephemeral=True)
        return

    await safe_interaction_defer(interaction, ephemeral=True)
    guilds_restoring.add(interaction.guild.id)
    try:
        summary = await auto_restore_from_snapshot(interaction.guild, reason=f"Manual restore by {interaction.user}")
    finally:
        guilds_restoring.discard(interaction.guild.id)

    if not summary:
        await safe_interaction_send(interaction, "No snapshot found to restore from. Run `/antinuke snapshot` first.", ephemeral=True)
        return

    await send_log(interaction.guild, f"ANTI-NUKE MANUAL RESTORE | By: {interaction.user} | Recreated {summary['roles']} role(s), {summary['channels']} channel(s)")
    await safe_interaction_send(
        interaction,
        f"Restore complete. Recreated {summary['roles']} role(s) and {summary['channels']} channel(s), and repointed bot config to the new ids.",
        ephemeral=True
    )

bot.tree.add_command(whitelist_group)
bot.tree.add_command(rank_role_group)
bot.tree.add_command(mod_heat_group)
bot.tree.add_command(lockdown_group)
bot.tree.add_command(ghost_activity_group)
bot.tree.add_command(antinuke_group)

@bot.tree.command(name="setup", description="Setup bot channels and roles")
@app_commands.describe(
    logs="Channel for logs", 
    welcome="Channel for welcome messages", 
    goodbye="Channel for goodbye messages",
    verify_role="Role for verification",
    auto_role="Role given automatically on join",
    ticket_category="Category for tickets",
    staff_role="Role for staff/mods",
    application_panel_channel="Channel where the application panel should be posted",
    application_review_channel="Private channel where staff reviews applications",
    application_role="Role granted when an application is approved"
)
async def setup(interaction: discord.Interaction, 
                logs: discord.abc.GuildChannel = None, 
                welcome: discord.abc.GuildChannel = None, 
                goodbye: discord.abc.GuildChannel = None,
                verify_role: discord.Role = None,
                auto_role: discord.Role = None,
                ticket_category: discord.CategoryChannel = None,
                staff_role: discord.Role = None,
                suggestion_channel: discord.abc.GuildChannel = None,
                booster_channel: discord.abc.GuildChannel = None,
                application_panel_channel: discord.abc.GuildChannel = None,
                application_review_channel: discord.abc.GuildChannel = None,
                application_role: discord.Role = None,
                welcome_msg: str = None,
                welcome_dm: str = None,
                welcome_title: str = None,
                welcome_desc: str = None,
                welcome_footer: str = None,
                welcome_image: str = None):
    
    await safe_interaction_defer(interaction, ephemeral=True)
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need 'Manage Server', 'Administrator', or the Staff Role.", ephemeral=True)
        return
    
    await safe_interaction_defer(interaction, ephemeral=True)
    g_data = get_guild_data(interaction.guild_id)
    
    if logs: g_data['config']['log_channel_id'] = logs.id
    if welcome: g_data['config']['welcome_channel_id'] = welcome.id
    if goodbye: g_data['config']['goodbye_channel_id'] = goodbye.id
    if welcome_msg: g_data['config']['welcome_msg'] = welcome_msg
    if welcome_dm: g_data['config']['welcome_dm'] = welcome_dm
    if welcome_title: g_data['config']['welcome_title'] = welcome_title
    if welcome_desc: g_data['config']['welcome_desc'] = welcome_desc
    if welcome_footer: g_data['config']['welcome_footer'] = welcome_footer
    if welcome_image: g_data['config']['welcome_image'] = welcome_image
    if verify_role: g_data['config']['verify_role_id'] = verify_role.id
    if auto_role: g_data['config']['auto_role_id'] = auto_role.id
    if ticket_category: g_data['config']['ticket_category_id'] = ticket_category.id
    if staff_role: g_data['config']['staff_role_id'] = staff_role.id
    if suggestion_channel: g_data['config']['suggestion_channel_id'] = suggestion_channel.id
    if booster_channel: g_data['config']['booster_channel_id'] = booster_channel.id
    if application_panel_channel: g_data['config']['application_panel_channel_id'] = application_panel_channel.id
    if application_review_channel: g_data['config']['application_review_channel_id'] = application_review_channel.id
    if application_role: g_data['config']['application_role_id'] = application_role.id
    
    save_data(bot_data)
    
    await safe_interaction_send(interaction, "Configuration updated!", ephemeral=True)

@bot.tree.command(name="setup_verification", description="Post the verification message")
async def setup_verification(interaction: discord.Interaction):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need 'Manage Server' or Staff Role.", ephemeral=True)
        return
    embed = discord.Embed(title="Verification", description="Click the button below to verify yourself!", color=discord.Color.green())
    await interaction.channel.send(embed=embed, view=VerifyView())
    await safe_interaction_send(interaction, "Verification panel sent!", ephemeral=True)

@bot.tree.command(name="setup_tickets", description="Post the ticket panel")
async def setup_tickets(interaction: discord.Interaction):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need 'Manage Server' or Staff Role.", ephemeral=True)
        return
    embed = discord.Embed(title="Support Tickets", description="Click below to open a ticket.", color=discord.Color.blurple())
    await interaction.channel.send(embed=embed, view=TicketView())
    await safe_interaction_send(interaction, "Ticket panel sent!", ephemeral=True)

@bot.tree.command(name="setup_applications", description="Post the whitelist application panel")
async def setup_applications(interaction: discord.Interaction):
    await application_manager.post_application_panel(interaction)

# Moderation Commands

@bot.tree.command(name="ban", description="Ban a user")
@app_commands.checks.has_permissions(ban_members=True)
async def ban(interaction: discord.Interaction, member: discord.Member, reason: str = "No reason provided"):
    await member.ban(reason=reason)
    recent_ban_actions[f"{interaction.guild_id}:{member.id}"] = now_timestamp()
    add_mod_heat_action(interaction.guild_id, member.id, "Ban", 40, interaction.user, reason)
    await application_manager.mirror_penalty_to_voucher(interaction.guild, member.id, "Ban", 40, interaction.user, reason)
    await safe_interaction_send(interaction, f"{member} has been banned. Reason: {reason}")
    await send_log(interaction.guild, f"{member} banned by {interaction.user}. Reason: {reason}")

@bot.tree.command(name="kick", description="Kick a user")
@app_commands.checks.has_permissions(kick_members=True)
async def kick(interaction: discord.Interaction, member: discord.Member, reason: str = "No reason provided"):
    recent_kick_actions[f"{interaction.guild_id}:{member.id}"] = now_timestamp()
    await member.kick(reason=reason)
    add_mod_heat_action(interaction.guild_id, member.id, "Kick", 30, interaction.user, reason)
    await application_manager.mirror_penalty_to_voucher(interaction.guild, member.id, "Kick", 30, interaction.user, reason)
    await safe_interaction_send(interaction, f"{member} has been kicked. Reason: {reason}")
    await send_log(interaction.guild, f"{member} kicked by {interaction.user}. Reason: {reason}")

@bot.tree.command(name="timeout", description="Timeout a user")
@app_commands.checks.has_permissions(moderate_members=True)
async def timeout(interaction: discord.Interaction, member: discord.Member, minutes: int, reason: str = "No reason provided"):
    await member.timeout(timeout_until(minutes), reason=reason)
    add_mod_heat_action(interaction.guild_id, member.id, "Mute/Timeout", 20, interaction.user, reason)
    await application_manager.mirror_penalty_to_voucher(interaction.guild, member.id, "Mute/Timeout", 20, interaction.user, reason, timeout_minutes=minutes)
    await safe_interaction_send(interaction, f"{member} has been timed out for {minutes} minutes. Reason: {reason}")
    await send_log(interaction.guild, f"{member} timed out by {interaction.user} for {minutes}m. Reason: {reason}")

@bot.tree.command(name="warn", description="Warn a user")
@app_commands.checks.has_permissions(moderate_members=True)
async def warn(interaction: discord.Interaction, member: discord.Member, reason: str):
    g_data = get_guild_data(interaction.guild_id)
    user_id = str(member.id)
    application_manager.append_warning_entry(g_data, member.id, interaction.user.name, reason)
    save_data(bot_data)
    add_mod_heat_action(interaction.guild_id, member.id, "Warning", 10, interaction.user, reason)
    await application_manager.mirror_penalty_to_voucher(interaction.guild, member.id, "Warning", 10, interaction.user, reason)
    
    await safe_interaction_send(interaction, f"{member} has been warned. Reason: {reason}")
    await send_log(interaction.guild, f"{member} warned by {interaction.user}. Reason: {reason}")
    
    # Check for timeout (every 3 warnings)
    if len(g_data['warns'][user_id]) % 3 == 0:
        try:
            await member.timeout(timeout_until(10), reason="Reached 3 warnings threshold")
            add_mod_heat_action(interaction.guild_id, member.id, "Mute/Timeout", 20, "Auto-Mod", "Reached 3 warnings threshold")
            await application_manager.mirror_penalty_to_voucher(
                interaction.guild,
                member.id,
                "Mute/Timeout",
                20,
                "Auto-Mod",
                "Reached 3 warnings threshold",
                timeout_minutes=10
            )
            await safe_interaction_send(interaction, f"{member.mention} has been timed out for 10 minutes (3 warnings reached).")
            await send_log(interaction.guild, f"{member} timed out automatically for 3 warnings.")
        except Exception as e:
            await safe_interaction_send(interaction, f"Failed to timeout {member.mention}: {e}")

@bot.tree.command(name="warnings", description="View user warnings")
async def warnings(interaction: discord.Interaction, member: discord.Member):
    g_data = get_guild_data(interaction.guild_id)
    user_id = str(member.id)
    warns = g_data['warns'].get(user_id, [])
    
    if not warns:
        await safe_interaction_send(interaction, f"{member} has no warnings.")
        return

    embed = discord.Embed(title=f"Warnings for {member}", color=discord.Color.orange())
    for i, w in enumerate(warns, 1):
        embed.add_field(name=f"Warning {i}", value=f"Reason: {w['reason']}\nMod: {w['author']}\nTime: {w['time']}", inline=False)
    
    await safe_interaction_send(interaction, embed=embed)

@bot.tree.command(name="level", description="Check your level or another user's level")
async def level(interaction: discord.Interaction, member: discord.Member = None):
    g_data = get_guild_data(interaction.guild_id)
    member = member or interaction.user
    user_id = str(member.id)
    data = g_data['levels'].get(user_id, {'level': 1, 'xp': 0})
    
    embed = discord.Embed(title=f"{member}'s Level", color=discord.Color.gold())
    embed.add_field(name="Level", value=str(data['level']))
    embed.add_field(name="XP", value=str(data['xp']))
    await safe_interaction_send(interaction, embed=embed)

@bot.tree.command(name="backup", description="Backup roles and channels")
async def backup(interaction: discord.Interaction):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need 'Manage Server' or Staff Role.", ephemeral=True)
        return
    guild = interaction.guild
    backup_data = {
        "roles": [
            {"name": r.name, "permissions": r.permissions.value, "color": r.color.value, "hoist": r.hoist} 
            for r in guild.roles if not r.is_default() and not r.is_bot_managed()
        ],
        "channels": [
            {"name": c.name, "type": str(c.type), "category": c.category.name if c.category else None}
            for c in guild.channels
        ]
    }
    # Store backup by Guild ID
    if 'backups' not in bot_data: bot_data['backups'] = {}
    bot_data['backups'][str(guild.id)] = backup_data
    save_data(bot_data)
    await safe_interaction_send(interaction, f"Backup complete. ID: `{guild.id}`. Use `/restore {guild.id}` to restore.")

@bot.tree.command(name="restore", description="Restore roles and channels from backup ID")
async def restore(interaction: discord.Interaction, backup_id: str):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need 'Manage Server' or Staff Role.", ephemeral=True)
        return
    if 'backups' not in bot_data or backup_id not in bot_data['backups']:
        await safe_interaction_send(interaction, "Backup ID not found.", ephemeral=True)
        return
    
    await safe_interaction_defer(interaction, ephemeral=True)
    
    guild = interaction.guild
    backup = bot_data['backups'][backup_id]
    
    # Restore Roles
    roles_map = {} # Name -> Role Object (for future expansion)
    for r_data in backup['roles']:
        # Check if role exists by name to avoid dupe? Maybe not, user said "add"
        try:
            # Basic recreation
            new_role = await guild.create_role(
                name=r_data['name'], 
                permissions=discord.Permissions(r_data['permissions']), 
                color=discord.Color(r_data['color']), 
                hoist=r_data['hoist']
            )
            roles_map[new_role.name] = new_role
        except Exception as e:
            print(f"Failed to create role {r_data['name']}: {e}")
            
    # Restore Categories/Channels
    categories_map = {} # Name -> Category Object
    
    # First pass: Get/Create Categories
    for c_data in backup['channels']:
        cat_name = c_data['category']
        if cat_name and cat_name not in categories_map:
            # Check if exists in guild
            existing = discord.utils.get(guild.categories, name=cat_name)
            if existing:
                categories_map[cat_name] = existing
            else:
                try:
                    new_cat = await guild.create_category(name=cat_name)
                    categories_map[cat_name] = new_cat
                except:
                    pass

    # Second pass: Create Channels
    for c_data in backup['channels']:
        try:
            cat = categories_map.get(c_data['category'])
            c_type = c_data['type']
            c_name = c_data['name']
            
            # Simple Text/Voice check. 
            # discord.ChannelType.text key is 'text', etc. Use string check
            if 'text' in c_type: 
                await guild.create_text_channel(name=c_name, category=cat)
            elif 'voice' in c_type:
                await guild.create_voice_channel(name=c_name, category=cat)
            # Add stage/forum if needed, sticking to basics
        except Exception as e:
            print(f"Failed to create channel {c_data['name']}: {e}")

    await safe_interaction_send(interaction, "Restore process completed!")

@bot.tree.command(name="suggest", description="Submit a suggestion")
async def suggest(interaction: discord.Interaction, suggestion: str):
    g_data = get_guild_data(interaction.guild_id)
    channel_id = g_data['config']['suggestion_channel_id']
    if not channel_id:
        await safe_interaction_send(interaction, "Suggestion channel not set.", ephemeral=True)
        return
        
    channel = interaction.guild.get_channel(channel_id)
    if channel:
        embed = discord.Embed(title="New Suggestion", description=suggestion, color=discord.Color.yellow())
        embed.set_footer(text=f"Suggested by {interaction.user}", icon_url=interaction.user.avatar.url if interaction.user.avatar else None)
        msg = await channel.send(embed=embed)
        await msg.add_reaction("✅")
        await msg.add_reaction("❌")
        await safe_interaction_send(interaction, "Suggestion submitted!", ephemeral=True)
    else:
        await safe_interaction_send(interaction, "Suggestion channel not found.", ephemeral=True)

@bot.tree.command(name="schedule_announcement", description="Schedule an announcement (HH:MM 24h format)")
async def schedule_announcement(interaction: discord.Interaction, time: str, message: str, channel: discord.abc.GuildChannel = None):
    await safe_interaction_defer(interaction, ephemeral=True)
    try:
        datetime.strptime(time, "%H:%M")
    except ValueError:
        await safe_interaction_send(interaction, "Invalid time format. Use HH:MM (24h).", ephemeral=True)
        return

    channel = channel or interaction.channel
    
    g_data = get_guild_data(interaction.guild_id)
    if 'scheduled_announcements' not in g_data:
         g_data['scheduled_announcements'] = []
         
    g_data['scheduled_announcements'].append({
        "time": time,
        "message": message,
        "channel_id": channel.id,
        "sent": False,
        "created_at": str(datetime.now())
    })
    save_data(bot_data)
    await safe_interaction_send(interaction, f"Announcement scheduled for {time} in {channel.mention}.", ephemeral=True)



# --- Rules System ---
@bot.tree.command(name="rules", description="Display server rules")
async def rules(interaction: discord.Interaction):
    g_data = get_guild_data(interaction.guild_id)
    rules_list = g_data.get('rules', [])
    if not rules_list:
        await safe_interaction_send(interaction, "No rules set up yet.", ephemeral=True)
        return
    
    embed = discord.Embed(title=f"{interaction.guild.name} Rules", color=discord.Color.red())
    description = ""
    for i, rule in enumerate(rules_list, 1):
        description += f"**{i}.** {rule}\n\n"
    embed.description = description
    await safe_interaction_send(interaction, embed=embed)

@bot.tree.command(name="add_rule", description="Add a rule")
async def add_rule(interaction: discord.Interaction, rule: str):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need 'Manage Server' or Staff Role.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    if 'rules' not in g_data: g_data['rules'] = []
    g_data['rules'].append(rule)
    save_data(bot_data)
    await safe_interaction_send(interaction, f"Rule added: {rule}", ephemeral=True)

@bot.tree.command(name="remove_rule", description="Remove a rule by number")
async def remove_rule(interaction: discord.Interaction, number: int):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need 'Manage Server' or Staff Role.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    if 'rules' not in g_data or not g_data['rules']:
        await safe_interaction_send(interaction, "No rules to remove.", ephemeral=True)
        return
    
    if 1 <= number <= len(g_data['rules']):
        removed = g_data['rules'].pop(number - 1)
        save_data(bot_data)
        await safe_interaction_send(interaction, f"Removed rule {number}: {removed}", ephemeral=True)
    else:
        await safe_interaction_send(interaction, "Invalid rule number.", ephemeral=True)

# --- Music Requests Removed ---

# --- Giveaways ---
@bot.tree.command(name="gstart", description="Start a giveaway (minutes)")
async def gstart(interaction: discord.Interaction, minutes: int, prize: str, winners: int = 1):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need Staff permissions.", ephemeral=True)
        return
    end_time = datetime.now() + timedelta(minutes=minutes)
    embed = discord.Embed(title="🎉 GIVEAWAY 🎉", description=f"**Prize**: {prize}\n**Winners**: {winners}\n**Ends**: {discord.utils.format_dt(end_time, 'R')}", color=discord.Color.purple())
    embed.set_footer(text="React with 🎉 to enter!")
    
    await safe_interaction_send(interaction, "Giveaway started!", ephemeral=True)
    msg = await interaction.channel.send(embed=embed)
    await msg.add_reaction("🎉")
    
    g_data = get_guild_data(interaction.guild_id)
    if 'giveaways' not in g_data: g_data['giveaways'] = {}
    g_data['giveaways'][str(msg.id)] = {
        "channel_id": interaction.channel_id,
        "prize": prize,
        "winners": winners,
        "end_time": end_time.timestamp(),
        "ended": False
    }
    save_data(bot_data)

@bot.tree.command(name="gend", description="End a giveaway early")
async def gend(interaction: discord.Interaction, message_id: str):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need Staff permissions.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    if message_id not in g_data.get('giveaways', {}):
        await safe_interaction_send(interaction, "Giveaway not found.", ephemeral=True)
        return
    
    await end_giveaway(interaction.guild, message_id)
    await safe_interaction_send(interaction, "Giveaway ended.", ephemeral=True)

async def end_giveaway(guild, message_id):
    if not guild: return
    g_data = get_guild_data(guild.id)
    g_data = g_data['giveaways'][message_id]
    if g_data['ended']: return
    
    g_data['ended'] = True
    save_data(bot_data)
    
    channel = bot.get_channel(g_data['channel_id'])
    if not channel: return
    
    try:
        msg = await channel.fetch_message(int(message_id))
    except:
        return # Message deleted
        
    users = []
    async for user in msg.reactions[0].users():
        if not user.bot:
            users.append(user)
            
    if len(users) < g_data['winners']:
        await channel.send(f"Not enough entrants for **{g_data['prize']}**.")
        return
        
    import random
    winners = random.sample(users, g_data['winners'])
    winner_mentions = ", ".join([w.mention for w in winners])
    
    await channel.send(f"🎉 Congratulations {winner_mentions}! You won **{g_data['prize']}**!")
    
    embed = msg.embeds[0]
    embed.description = f"**Prize**: {g_data['prize']}\n**Winner(s)**: {winner_mentions}\n**Ended**"
    embed.color = discord.Color.dark_grey()
    await msg.edit(embed=embed)

@bot.tree.command(name="test_boost", description="Simulate a server boost (Admin Only)")
async def test_boost(interaction: discord.Interaction):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need 'Manage Server', 'Administrator', or the Staff Role.", ephemeral=True)
        return
    g_data = get_guild_data(interaction.guild_id)
    channel_id = g_data['config'].get('booster_channel_id') or g_data['config']['welcome_channel_id']
    if channel_id:
        channel = bot.get_channel(channel_id)
        if channel:
            await channel.send(f"Thank you {interaction.user.mention} for boosting the server! 🚀")
            await safe_interaction_send(interaction, f"Simulated boost message sent to {channel.mention}!", ephemeral=True)
            return
    await safe_interaction_send(interaction, "Could not send message. Check if booster/welcome channel is set.", ephemeral=True)

# --- Background Tasks ---
@tasks.loop(minutes=1)
async def check_giveaways():
    for guild_id, g_data in bot_data['guilds'].items():
        if 'giveaways' not in g_data: continue
        
        now = datetime.now().timestamp()
        to_end = []
        
        for msg_id, data in g_data['giveaways'].items():
            if not data['ended'] and data['end_time'] <= now:
                to_end.append(msg_id)
        
        # We need the guild object to call end_giveaway
        guild = bot.get_guild(int(guild_id))
        if guild:
            for msg_id in to_end:
                await end_giveaway(guild, msg_id)

@tasks.loop(minutes=1)
async def auto_announcement():
    current_time = datetime.now().strftime("%H:%M")
    
    for guild_id, g_data in bot_data['guilds'].items():
        if 'scheduled_announcements' not in g_data: continue
        
        to_remove = []
        for i, ann in enumerate(g_data['scheduled_announcements']):
            if ann['time'] == current_time and not ann.get('sent', False):
                channel = bot.get_channel(ann['channel_id'])
                if channel:
                    try:
                        await channel.send(ann['message'])
                    except Exception as e:
                        print(f"Auto-announcement failed: {e}")
                    ann['sent'] = True 
                    to_remove.append(i)
        
        for i in sorted(to_remove, reverse=True):
            del g_data['scheduled_announcements'][i]
            
        if to_remove:
            save_data(bot_data)

@tasks.loop(seconds=10)
async def check_timers():
    now = datetime.now().timestamp()
    for guild_id, g_data in bot_data['guilds'].items():
        if 'timers' not in g_data: continue
        
        to_remove = []
        for i, timer in enumerate(g_data['timers']):
            if timer['end_time'] <= now:
                channel = bot.get_channel(timer['channel_id'])
                if channel:
                    msg = timer['message']
                    if timer['mention']:
                        msg = f"{timer['mention']} {msg}"
                    try:
                        await channel.send(msg)
                    except Exception as e:
                        print(f"Timer message failed: {e}")
                to_remove.append(i)
        
        if to_remove:
            for i in sorted(to_remove, reverse=True):
                del g_data['timers'][i]
            save_data(bot_data)

# --- Voice Commands ---
if MUSIC_ENABLED:
    @bot.tree.command(name="join", description="Join your voice channel")
    async def join(interaction: discord.Interaction):
        await safe_interaction_defer(interaction, ephemeral=True)
        success, message = await music_manager.join(interaction)
        await safe_interaction_send(interaction, message, ephemeral=True)

    @bot.tree.command(name="leave", description="Leave the voice channel")
    async def leave(interaction: discord.Interaction):
        success, message = await music_manager.leave(interaction)
        await safe_interaction_send(interaction, message, ephemeral=True)

# --- Timer Command ---
@bot.tree.command(name="timer", description="Set a timer (e.g., 10m, 1h)")
@app_commands.describe(time="Duration (10s, 5m, 2h)", message="Message to send when time is up", mention="Role or User to mention (optional)")
async def timer(interaction: discord.Interaction, time: str, message: str, mention: str = None):
    # Parse time
    seconds = 0
    try:
        if time.endswith("s"):
            seconds = int(time[:-1])
        elif time.endswith("m"):
            seconds = int(time[:-1]) * 60
        elif time.endswith("h"):
            seconds = int(time[:-1]) * 3600
        else:
            await safe_interaction_send(interaction, "Invalid format. Use 10s, 5m, 2h.", ephemeral=True)
            return
    except ValueError:
        await safe_interaction_send(interaction, "Invalid number format.", ephemeral=True)
        return

    end_time = datetime.now() + timedelta(seconds=seconds)
    
    g_data = get_guild_data(interaction.guild_id)
    if 'timers' not in g_data: g_data['timers'] = []
    
    g_data['timers'].append({
        "end_time": end_time.timestamp(),
        "message": message,
        "channel_id": interaction.channel_id,
        "mention": mention
    })
    save_data(bot_data)
    
    await safe_interaction_send(interaction, f"Timer set for **{time}**.", ephemeral=True)

# --- Sticky Messages ---
@bot.tree.command(name="sticky", description="Set a sticky message for this channel")
async def sticky(interaction: discord.Interaction, message: str):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need Staff permissions.", ephemeral=True)
        return
    
    g_data = get_guild_data(interaction.guild_id)
    if 'sticky_messages' not in g_data: g_data['sticky_messages'] = {}
    
    g_data['sticky_messages'][str(interaction.channel_id)] = {
        "message": message,
        "last_msg_id": None
    }
    save_data(bot_data)
    
    msg = await interaction.channel.send(f"**📌 Sticky Message:**\n{message}")
    g_data['sticky_messages'][str(interaction.channel_id)]['last_msg_id'] = msg.id
    save_data(bot_data)
    
    await safe_interaction_send(interaction, "Sticky message set!", ephemeral=True)

@bot.tree.command(name="unsticky", description="Remove sticky message")
async def unsticky(interaction: discord.Interaction):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need Staff permissions.", ephemeral=True)
        return
        
    g_data = get_guild_data(interaction.guild_id)
    if 'sticky_messages' in g_data and str(interaction.channel_id) in g_data['sticky_messages']:
        # Try to delete last message
        last_id = g_data['sticky_messages'][str(interaction.channel_id)].get('last_msg_id')
        if last_id:
            try:
                msg = await interaction.channel.fetch_message(last_id)
                await msg.delete()
            except: pass
            
        del g_data['sticky_messages'][str(interaction.channel_id)]
        save_data(bot_data)
        await safe_interaction_send(interaction, "Sticky message removed.", ephemeral=True)
    else:
        await safe_interaction_send(interaction, "No sticky message in this channel.", ephemeral=True)

# --- Auto Messages ---
@bot.tree.command(name="automessage", description="Set an auto-recurring message")
async def automessage(interaction: discord.Interaction, interval_minutes: int, message: str):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need Staff permissions.", ephemeral=True)
        return
    
    if interval_minutes < 1:
        await safe_interaction_send(interaction, "Interval must be at least 1 minute.", ephemeral=True)
        return

    g_data = get_guild_data(interaction.guild_id)
    if 'auto_messages' not in g_data: g_data['auto_messages'] = []
    
    g_data['auto_messages'].append({
        "channel_id": interaction.channel_id,
        "interval": interval_minutes,
        "message": message,
        "last_sent": datetime.now().timestamp()
    })
    save_data(bot_data)
    
    await safe_interaction_send(interaction, f"Auto message set every {interval_minutes}m in this channel.", ephemeral=True)

@bot.tree.command(name="stop_automessages", description="Stop all auto messages in this channel")
async def stop_automessages(interaction: discord.Interaction):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need Staff permissions.", ephemeral=True)
        return

    g_data = get_guild_data(interaction.guild_id)
    if 'auto_messages' in g_data:
        # Keep only messages NOT in this channel
        g_data['auto_messages'] = [am for am in g_data['auto_messages'] if am['channel_id'] != interaction.channel_id]
        save_data(bot_data)
        await safe_interaction_send(interaction, "Stopped auto messages in this channel.", ephemeral=True)
    else:
        await safe_interaction_send(interaction, "No auto messages found.", ephemeral=True)

# --- Auto-Reply Commands ---
@bot.tree.command(name="add_reply", description="Add an auto-reply trigger")
async def add_reply(interaction: discord.Interaction, trigger: str, response: str):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need Staff permissions.", ephemeral=True)
        return
        
    g_data = get_guild_data(interaction.guild_id)
    if 'auto_replies' not in g_data: g_data['auto_replies'] = {}
    
    g_data['auto_replies'][trigger] = response
    save_data(bot_data)
    
    await safe_interaction_send(interaction, f"Added reply: **{trigger}** -> {response}", ephemeral=True)

@bot.tree.command(name="remove_reply", description="Remove an auto-reply trigger")
async def remove_reply(interaction: discord.Interaction, trigger: str):
    if not is_staff(interaction):
        await safe_interaction_send(interaction, "You need Staff permissions.", ephemeral=True)
        return
        
    g_data = get_guild_data(interaction.guild_id)
    if 'auto_replies' in g_data and trigger in g_data['auto_replies']:
        del g_data['auto_replies'][trigger]
        save_data(bot_data)
        await safe_interaction_send(interaction, f"Removed reply for: **{trigger}**", ephemeral=True)
    else:
        await safe_interaction_send(interaction, f"Trigger **{trigger}** not found.", ephemeral=True)

@bot.tree.command(name="list_replies", description="List all auto-replies")
async def list_replies(interaction: discord.Interaction):
    g_data = get_guild_data(interaction.guild_id)
    replies = g_data.get('auto_replies', {})
    
    if not replies:
        await safe_interaction_send(interaction, "No auto-replies set.", ephemeral=True)
        return
        
    embed = discord.Embed(title="Auto-Replies", color=discord.Color.teal())
    desc = ""
    for trigger, response in replies.items():
        desc += f"• **{trigger}**: {response}\n"
    
    embed.description = desc
    await safe_interaction_send(interaction, embed=embed)

@tasks.loop(minutes=1)
async def check_auto_messages():
    now = datetime.now().timestamp()
    for guild_id, g_data in bot_data['guilds'].items():
        if 'auto_messages' not in g_data: continue
        
        for am in g_data['auto_messages']:
            # Check interval
            interval_sec = am['interval'] * 60
            if now - am['last_sent'] >= interval_sec:
                channel = bot.get_channel(am['channel_id'])
                if channel:
                    try:
                        await channel.send(am['message'])
                    except Exception as e:
                        print(f"Auto-message failed: {e}")
                    am['last_sent'] = now
        save_data(bot_data)

@tasks.loop(seconds=30)
async def check_lockdowns():
    now_ts = now_timestamp()
    for guild_id, g_data in bot_data['guilds'].items():
        state = g_data.get("lockdown_state", {})
        if not state.get("active"):
            continue
        ends_at = state.get("ends_at")
        if not ends_at:
            continue
        if now_ts < float(ends_at):
            continue
        guild = bot.get_guild(int(guild_id))
        if guild:
            await end_lockdown(guild, actor_label="Auto Unlock")

@tasks.loop(hours=24)
async def daily_ghost_activity_scan():
    for guild in bot.guilds:
        g_data = get_guild_data(guild.id)
        flagged_users = get_ghost_activity_flags(guild, g_data)
        if flagged_users:
            await post_ghost_activity_report(guild, flagged_users, automated=True)

@tasks.loop(minutes=SNAPSHOT_INTERVAL_MINUTES)
async def periodic_nuke_snapshot():
    for guild in bot.guilds:
        try:
            snapshot_guild_state(guild)
        except Exception as e:
            print(f"[anti-nuke] Failed to snapshot guild '{guild.name}': {e}")

# --- Music System ---
if MUSIC_ENABLED:
    @bot.event
    async def on_track_end(event: mafic.TrackEndEvent):
        await music_manager.on_track_end(event)

    @bot.event
    async def on_track_start(event: mafic.TrackStartEvent):
        await music_manager.on_track_start(event)

    @bot.event
    async def on_track_exception(event: mafic.TrackExceptionEvent):
        await music_manager.on_track_exception(event)

    @bot.event
    async def on_track_stuck(event: mafic.TrackStuckEvent):
        await music_manager.on_track_stuck(event)

    @bot.event
    async def on_websocket_closed(event: mafic.WebSocketClosedEvent):
        await music_manager.on_websocket_closed(event)

    @bot.event
    async def on_node_unavailable(node: mafic.Node):
        await music_manager.on_node_unavailable(node)

    @bot.event
    async def on_node_ready(node: mafic.Node):
        await music_manager.on_node_ready(node)

    @bot.tree.command(name="play", description="Play a song from URL or Name")
    async def play(interaction: discord.Interaction, query: str):
        await safe_interaction_defer(interaction)
        success, message = await music_manager.play(interaction, query)
        await safe_interaction_send(
            interaction,
            message,
            ephemeral=not success and interaction.guild is not None,
        )

    @bot.tree.command(name="queue", description="Show the music queue")
    async def show_queue(interaction: discord.Interaction):
        success, message = await music_manager.show_queue(interaction)
        await safe_interaction_send(interaction, message, ephemeral=True)

    @bot.tree.command(name="stop", description="Stop music and clear queue")
    async def stop(interaction: discord.Interaction):
        success, message = await music_manager.stop(interaction)
        await safe_interaction_send(interaction, message, ephemeral=not success)

    @bot.tree.command(name="skip", description="Skip current song")
    async def skip(interaction: discord.Interaction):
        success, message = await music_manager.skip(interaction)
        await safe_interaction_send(interaction, message, ephemeral=not success)

    @bot.tree.command(name="music-backend", description="Show music backend status for this server")
    async def music_backend(interaction: discord.Interaction):
        if not is_staff(interaction):
            await safe_interaction_send(interaction, "You need staff permissions.", ephemeral=True)
            return
        embed = await music_manager.music_backend_summary(interaction.guild_id)
        await safe_interaction_send(interaction, embed=embed, ephemeral=True)

# Run Bot
if __name__ == "__main__":
    token_error = get_token_error(TOKEN)
    if token_error:
        startup_log(f"Error: {token_error}")
        startup_log("Set DISCORD_TOKEN in .env to your bot token from the Discord Developer Portal, then restart the bot")
        sys.exit(1)

    startup_log(
        f"Starting bot with MUSIC_BACKEND={MUSIC_BACKEND}, "
        f"music_enabled={MUSIC_ENABLED}, "
        f"debug_guilds={debug_guilds}, sync_on_startup={SYNC_COMMANDS_ON_STARTUP}, "
        f"admin_web={ADMIN_WEB_ENABLED}@{ADMIN_WEB_HOST}:{ADMIN_WEB_PORT}, "
        f"auto_start_lavalink={AUTO_START_LAVALINK}"
    )
    try:
        bot.run(TOKEN.strip())
    except discord.errors.LoginFailure:
        startup_log("Error: Discord rejected DISCORD_TOKEN")
        startup_log("Regenerate the bot token in the Discord Developer Portal, update DISCORD_TOKEN in .env, then restart the bot")
        sys.exit(1)
