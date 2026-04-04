# NamBot

NamBot is a multi-purpose Discord bot built with `py-cord`. It includes moderation, whitelist tools, vouch-based applications, leveling, tickets, verification, giveaways, automations, temporary voice channels, and music with native playback plus Lavalink fallback.

## Features

- Slash-command based bot
- Verification panel
- Ticket panel
- Whitelist management
- Vouch-based application system
- Rank overview and rank-role milestones
- Sus-check
- Ghost ping logging
- Mod heat tracking
- Lockdown system
- Nickname history tracking
- Ghost activity scanning
- Welcome/goodbye messages
- Suggestions, rules, timers, sticky messages, auto messages, auto replies
- Giveaways
- Join-to-create temporary voice channels
- Music playback with native mode or Lavalink fallback
- Local admin web dashboard for warnings, whitelist, lockdown, applications, and moderation actions

## Project Files

- [main.py](./main.py): bot startup and command wiring
- [nambot/storage.py](./nambot/storage.py): JSON storage and default schema
- [nambot/music.py](./nambot/music.py): music backends
- [nambot/applications.py](./nambot/applications.py): application/vouch system
- [nambot/admin_web.py](./nambot/admin_web.py): local admin web dashboard
- [run_bot.bat](./run_bot.bat): start the bot
- [run_lavalink.bat](./run_lavalink.bat): start Lavalink
- [TESTING_GUIDE.md](./TESTING_GUIDE.md): full test checklist

## Requirements

- Python 3.10+
- Java 17+ for Lavalink
- `ffmpeg.exe` in the project root or available on PATH

Python dependencies are in [requirements.txt](./requirements.txt).

## Installation

1. Install Python dependencies:
```bash
pip install -r requirements.txt
```
2. Copy `.env.example` to `.env`.
3. Fill in your bot token and settings in `.env`.

Example:
```env
DISCORD_TOKEN=YOUR_BOT_TOKEN
DEBUG_GUILD_ID=YOUR_SERVER_ID
SYNC_COMMANDS_ON_STARTUP=false
ADMIN_WEB_ENABLED=false
ADMIN_WEB_HOST=127.0.0.1
ADMIN_WEB_PORT=8080
ADMIN_WEB_PASSWORD=change-me
MUSIC_ENABLED=true
MUSIC_BACKEND=auto
AUTO_START_LAVALINK=false
LAVALINK_JAR_PATH=lavalink/Lavalink.jar
LAVALINK_LOG_PATH=lavalink/lavalink.out
BOT_LOG_PATH=logs/bot.log
YTDLP_JS_RUNTIMES=node
YTDLP_PROXY=
YTDLP_SOURCE_ADDRESS=0.0.0.0
YTDLP_REMOTE_COMPONENTS=ejs:github
YTDLP_YOUTUBE_PLAYER_CLIENTS=web,mweb,-web_embedded,-tv
LAVALINK_BIND_ADDRESS=0.0.0.0
LAVALINK_HOST=127.0.0.1
LAVALINK_PORT=2333
LAVALINK_PASSWORD=changeme
YOUTUBE_REFRESH_TOKEN=
YOUTUBE_POTOKEN=
YOUTUBE_VISITOR_DATA=
```

## Important Env Variables

- `DISCORD_TOKEN`: required
- `DEBUG_GUILD_ID`: your test server ID for faster guild-level slash command updates
- `SYNC_COMMANDS_ON_STARTUP`: set to `true` when you want the bot to sync commands on startup
- `ADMIN_WEB_ENABLED`: enable the local admin website
- `ADMIN_WEB_HOST`: bind address for the admin website, keep `127.0.0.1` for local-only use
- `ADMIN_WEB_PORT`: port for the admin website
- `ADMIN_WEB_PASSWORD`: required password for the admin website
- `MUSIC_ENABLED`: set to `false` to disable the music system entirely
- `MUSIC_BACKEND`: `auto`, `native`, or `lavalink`
- `AUTO_START_LAVALINK`: automatically launch the local Lavalink jar on bot startup
- `LAVALINK_JAR_PATH`: path to the local Lavalink jar if auto-start is enabled
- `LAVALINK_LOG_PATH`: file path for Lavalink stdout/stderr when auto-start is enabled
- `BOT_LOG_PATH`: file path for the bot startup/runtime log
- `YTDLP_PROXY`: optional proxy URL for native music traffic, useful if you want native playback to route through another machine or network
- `YTDLP_SOURCE_ADDRESS`: optional local source IP/interface binding for native yt-dlp requests
- `YTDLP_JS_RUNTIMES`: usually `node`
- `LAVALINK_BIND_ADDRESS`: bind address used by Lavalink itself
- `LAVALINK_HOST`, `LAVALINK_PORT`, `LAVALINK_PASSWORD`: Lavalink connection
- `YOUTUBE_REFRESH_TOKEN`: optional YouTube OAuth refresh token for Lavalink
- `YOUTUBE_POTOKEN`, `YOUTUBE_VISITOR_DATA`: optional YouTube anti-bot values for Lavalink

## Running the Bot

Normal bot startup:
```bat
.\run_bot.bat
```

Direct startup:
```bash
python main.py
```

Expected startup flow:
- bot connects to Discord
- persistent views are restored
- optional admin web panel starts if enabled
- background tasks start
- slash commands sync on startup only if `SYNC_COMMANDS_ON_STARTUP=true`

## Admin Web Dashboard

The project now includes a local admin page for browser-based control.

Recommended `.env` values:

```env
ADMIN_WEB_ENABLED=true
ADMIN_WEB_HOST=127.0.0.1
ADMIN_WEB_PORT=8080
ADMIN_WEB_PASSWORD=use-a-strong-password
```

Then start the bot and open:

```text
http://127.0.0.1:8080
```

Current dashboard features:
- guild selector
- member table with warnings, heat, messages, whitelist status, and joined date
- selected-member panel with warning history and heat history
- whitelist add/remove
- warn, timeout, kick, ban
- lockdown start/end
- application overview

This panel is meant for local/private use. Keep it bound to `127.0.0.1` unless you deliberately put it behind your own reverse proxy and authentication layer.

## Slash Command Sync

Slash command sync is handled by the bot on startup when you enable it in `.env`.

Use this setup:
```env
DEBUG_GUILD_ID=YOUR_SERVER_ID
SYNC_COMMANDS_ON_STARTUP=true
```

Then restart the bot:
```bash
python main.py
```

Use this when:
- you add new slash commands
- you change slash command parameters
- commands are missing in Discord

Recommended:
- keep `DEBUG_GUILD_ID` set to your test server
- restart the bot after command changes when `SYNC_COMMANDS_ON_STARTUP=true`
- if you only want a one-time refresh, set `SYNC_COMMANDS_ON_STARTUP=true`, restart once, then switch it back to `false`

## Lavalink and Music

Music works in:
- `native` mode: Python voice/FFmpeg path
- `lavalink` mode: Mafic + Lavalink
- `auto` mode: native first, then fallback to Lavalink

### Start Lavalink

Download a compatible Lavalink jar first and place it at `lavalink/Lavalink.jar`.
Recommended release:

```text
https://github.com/lavalink-devs/Lavalink/releases/download/4.2.2/Lavalink.jar
```

```bat
.\run_lavalink.bat
```

### Music Notes

- `ffmpeg.exe` should exist in the project root or be on PATH
- `YTDLP_JS_RUNTIMES=node` is recommended for native YouTube extraction
- Lavalink is still recommended for the most reliable music path

## First-Time Setup in Discord

Run `/setup` and configure the main channels and roles:

- `logs`
- `welcome`
- `goodbye`
- `verify_role`
- `auto_role`
- `ticket_category`
- `staff_role`
- `suggestion_channel`
- `booster_channel`
- `application_panel_channel`
- `application_review_channel`
- `application_role`
- `welcome_msg`
- `welcome_dm`
- `welcome_title`
- `welcome_desc`
- `welcome_footer`
- `welcome_image`

Then post the interactive panels:

- `/setup_verification`
- `/setup_tickets`
- `/setup_applications`

## Main Command Groups

### Setup

- `/setup`
- `/setup_verification`
- `/setup_tickets`
- `/setup_applications`

### Moderation

- `/ban`
- `/kick`
- `/timeout`
- `/warn`
- `/warnings`
- `/mod-heat view`
- `/mod-heat reset`
- `/lockdown start`
- `/lockdown end`

### Whitelist and Applications

- `/whitelist add`
- `/whitelist remove`
- `/whitelist list`
- `/sus-check`

Application flow:
1. user clicks `Apply`
2. user submits character, code, and voucher
3. staff reviews in the review channel or admin website
4. staff uses `Approve` or `Deny`
5. approved applicant gets the configured role
6. future moderation penalties can be mirrored to the voucher

### Levels and Activity

- `/level`
- `/rank`
- `/rank-role add`
- `/rank-role remove`
- `/rank-role list`
- `/nickname-history`
- `/ghost-activity view`
- `/ghost-activity clear`

### Community and Utility

- `/suggest`
- `/schedule_announcement`
- `/rules`
- `/add_rule`
- `/remove_rule`
- `/backup`
- `/restore`
- `/timer`
- `/sticky`
- `/unsticky`
- `/automessage`
- `/stop_automessages`
- `/add_reply`
- `/remove_reply`
- `/list_replies`
- `/gstart`
- `/gend`
- `/test_boost`

### Voice and Music

- `/join`
- `/leave`
- `/play`
- `/queue`
- `/skip`
- `/stop`
- `/music-backend`

Temporary voice channels:
- create a voice channel named `Join to Create`
- when a user joins it, the bot creates a temporary voice channel and moves them into it

## Permissions

Recommended: give the bot `Administrator` while testing.

If you use granular permissions, the bot may need:

- View Audit Log
- Manage Roles
- Manage Channels
- Ban Members
- Kick Members
- Moderate Members
- Send Messages
- Embed Links
- Read Message History
- Manage Messages
- Add Reactions
- Move Members
- Connect
- Speak

Also make sure the bot role is above roles it needs to assign or moderate.

## Data Storage

NamBot stores bot data in `nambot_data.json`, which is created automatically on first run.

That includes:
- per-guild config
- levels
- warnings
- whitelist
- rank roles
- message stats
- user activity
- mod heat
- nickname history
- ghost activity dismissals
- temporary voice channels
- lockdown state
- whitelist applications
- voucher links

## Troubleshooting

### Commands Are Missing

1. Confirm `DEBUG_GUILD_ID` is set in `.env`
2. Set `SYNC_COMMANDS_ON_STARTUP=true`
3. Restart the bot
4. Watch for `Slash command sync queued in background` and `Synced ... command(s)` in startup logs

### Bot Starts but Sync Hangs

Keep:
```env
SYNC_COMMANDS_ON_STARTUP=false
```

Then restart the bot normally until you are ready to try another sync pass.

### Music Problems

- verify Lavalink is running
- verify Java is 17+
- verify `ffmpeg.exe` is available
- verify `.env` Lavalink settings match the Lavalink config

For deeper checks, use [TESTING_GUIDE.md](./TESTING_GUIDE.md).
