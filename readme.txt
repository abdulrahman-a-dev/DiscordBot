Discord Bot Manual
==================

Introduction
------------
This is a feature-rich, multipurpose Discord bot designed to handle moderation, server management, and community engagement. It uses modern Discord Slash Commands (/) for easy interaction.

Prerequisites
-------------
- Python 3.8 or higher installed on your system11. - A Discord Bot Token (from the Discord Developer Portal).
12. - **FFMPEG Installed**:
    - Download FFMPEG from [gyan.dev](https://www.gyan.dev/ffmpeg/builds/ffmpeg-git-essentials.7z).
    - Extract the `.7z` file (you need 7-Zip).
    - Copy `ffmpeg.exe` from the `bin` folder.
    - Paste `ffmpeg.exe` into this bot's folder (where `main.py` is).
    - OR add `ffmpeg/bin` to your System PATH variables.

Installation & Startup
----------------------
1. Unzip the bot files into a folder.
2. Rename the file `.env.example` to `.env`.
3. Open `.env` with a text editor and paste your Bot Token:
   DISCORD_TOKEN=your_token_here
4. Double-click `run_bot.bat` to start the bot.
   (This script will automatically install necessary libraries and launch the bot).

Initial Configuration
---------------------
Once the bot is online and invited to your server, run the setup command to link it to your channels.

Command: /setup
Parameters:
- logs: Channel for moderation logs (bans, kicks, deleted msgs).
- welcome: Channel for welcome messages.
- goodbye: Channel for goodbye messages.
- verify_role: Role given to users after they pass verification.
- auto_role: (Optional) Role given immediately upon joining.
- staff_role: Role that can view support tickets.
- ticket_category: The ID or selection of the category where tickets are created.
- suggestion_channel: Channel where player suggestions are posted.
- welcome_msg: Custom welcome message (e.g., "Welcome {mention} to {server}!"). Or the text outside the embed.
- welcome_dm: Custom welcome DM.
- welcome_title: Title of the welcome embed.
- welcome_desc: Main text of the welcome embed.
- welcome_footer: Footer text of the welcome embed.
- welcome_image: URL of an image to put inside the embed.
- booster_channel: Channel for booster thanks messages.

Features & Commands
-------------------

[Moderation]
/ban <user> [reason]       - Ban a user and log it.
/kick <user> [reason]      - Kick a user and log it.
/timeout <user> <minutes>  - Timeout a user for X minutes.
/warn <user> <reason>      - Warn a user. (3 active warnings = 10 min timeout).
/warnings <user>           - View a user's warning history.

[Server Protection]
- Anti-Spam: Users sending 10+ messages in 10 seconds are automatically timed out for 10 minutes.
- Anti-Nuke: If a moderator bans 5 people in 10 seconds, the bot will ban the moderator to protect the server.
- Invite Tracking: Logs who invited new members.

[Engagement & Fun]
/level [user]               - View Level and XP (Gain XP by chatting).
/suggest <message>         - Submit a suggestion with voting reactions.
/schedule_announcement <time> <message> - Schedule a message for later (HH:MM 24h format).
/join                      - Join your current voice channel.
/leave                     - Leave the current voice channel.
/play <query>              - Play music from URL or search term.
/stop                      - Stop music and clear queue.
/skip                      - Skip current song.
/queue                     - Show music queue.

[Engagement]
/timer <time> <message> [mention] - Set a timer.
/automessage <min> <message>      - Set a recurring message in this channel.
/stop_automessages                - Stop auto messages in this channel.
/sticky <message>                 - Set a sticky message.
/unsticky                         - Remove a sticky message.
/add_reply <trigger> <response>   - Add an auto-reply trigger.
/remove_reply <trigger>           - Remove an auto-reply trigger.
/list_replies                     - List all active auto-replies.

[Rules System]
/rules                     - Display the server rules embed.
/add_rule <text>           - Add a new rule to the list.
/remove_rule <number>      - Delete a rule by its number.

[Utility]
/setup_verification        - Create a "Verify" button panel in the current channel.
/setup_tickets             - Create an "Open Ticket" button panel.
/backup                    - Save a backup of roles and channel hierarchy. Returns an ID.
/restore <id>              - Restore roles and channels from a Backup ID.
/test_boost                - (Admin) Simulate a server boost to test the message.

Customization Variables
-----------------------
For `welcome_msg` and `welcome_dm`, you can use these placeholders:
- {mention} : Mentions the user (@User)
- {user}    : The username text
- {server}  : The server name
- {members} : Current member count

Required Permissions for the Bot
--------------------------------
To ensure all features work correctly, the bot requires the following permissions:

1. General Permissions:
   - View Audit Log (Required for Anti-Nuke)
   - Manage Roles (Required for Auto-Role, Verification, Restore)
   - Manage Channels (Required for Tickets, Restore)
   - Ban Members (Required for Anti-Nuke)
   - Moderate Members (Required for Warnings/Timeouts)

2. Text Permissions:
   - Send Messages
   - Embed Links
   - Attach Files
   - Read Message History (Required for Giveaways/Anti-Spam)
   - Manage Messages (Required to delete spam)
   - Add Reactions (Required for Giveaways/Suggestions)

*Recommendation: Give the bot "Administrator" permission to ensure Backup/Restore and Setup commands work without issues.*

Troubleshooting
---------------
1. "The bot sends every message twice!"
   - This means you have two versions of the bot running.
   - Fix: Open Task Manager, end ALL `python.exe` processes. Then run the bot once.
   
2. "Interaction Failed" or "Already Acknowledged"
   - This usually happens if the bot is slow to respond. The new version fixes this.
   - If it persists, check your internet connection.

3. "Missing Permissions"
   - Make sure the Bot's Role is ABOVE the roles it is trying to manage (verify role, muted users, etc.) in the Server Settings > Roles list.

Support
-------
If commands do not appear immediately, please allow up to an hour for Discord to sync them, or ensure the bot has the "application.commands" scope when invited.
