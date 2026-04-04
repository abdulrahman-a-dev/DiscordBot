# NamBot Testing Guide

Use this checklist to verify the current NamBot feature set, including the new security and moderation systems.

## 0. Code Layout Smoke Check
- [ ] Confirm the application/vouch system now lives in [nambot/applications.py](./nambot/applications.py).
- [ ] Confirm `main.py` still imports and wires `ApplicationManager` correctly before starting the bot.
- [ ] Run `python -m py_compile main.py nambot\\applications.py nambot\\music.py nambot\\storage.py nambot\\compat.py`.
- [ ] Expected: no syntax errors after refactors or feature moves.
- [ ] Start the bot once after any cleanup/refactor pass.
- [ ] Expected: startup succeeds and slash commands still sync normally.

## 1. Initial Setup
- [ ] Run `pip install -r requirements.txt`.
- [ ] Expected: `py-cord`, `mafic`, and `yt-dlp` install successfully.
- [ ] For faster slash-command updates while testing, set `DEBUG_GUILD_ID=<your server id>` and `SYNC_COMMANDS_ON_STARTUP=true` in `.env`.
- [ ] Expected: startup logs show `Slash command sync queued in background` and then `Synced ... command(s)` for that server after restart.
- [ ] Expected: new slash commands such as `/setup_applications` appear in that server immediately after restart instead of waiting on global propagation.
- [ ] If you want the web dashboard, set `ADMIN_WEB_ENABLED=true`, `ADMIN_WEB_HOST=127.0.0.1`, `ADMIN_WEB_PORT=8080`, and `ADMIN_WEB_PASSWORD=<strong password>` in `.env`.
- [ ] Expected: startup logs include the admin web target and later print `[admin-web] Running at http://127.0.0.1:8080`.
- [ ] Run `/setup`.
- [ ] Set a `logs` channel.
- [ ] Set a `welcome` channel.
- [ ] Set a `goodbye` channel.
- [ ] Set a `suggestion_channel`.
- [ ] Set a `verify_role`.
- [ ] Set a `staff_role`.
- [ ] Set a `ticket_category`.
- [ ] Set an `application_panel_channel`.
- [ ] Set an `application_review_channel`.
- [ ] Set an `application_role`.
- [ ] Set `welcome_msg` and `welcome_dm`.
- [ ] Verify the saved IDs and values in `nambot_data.json`.
- [ ] Restart the bot after changing slash-command code or `.env` command-sync settings.
- [ ] Expected: `/setup_applications` is visible and `/setup` includes `application_panel_channel`, `application_review_channel`, and `application_role` when startup sync is enabled for the restart.

## 2. Verification System
- [ ] Run `/setup_verification` in a verification channel.
- [ ] Click the `Verify` button.
- [ ] Expected: the user receives the configured verify role.
- [ ] Expected: the bot replies with an ephemeral verification success message.
- [ ] Expected: if `auto_role` is configured and different, it is also added.

## 2A. Admin Web Dashboard
- [ ] Enable the admin panel in `.env` and restart the bot.
- [ ] Open `http://127.0.0.1:8080`.
- [ ] Expected: a login page appears.
- [ ] Enter the configured `ADMIN_WEB_PASSWORD`.
- [ ] Expected: the dashboard opens and lists the guilds the bot is in.
- [ ] Select a guild.
- [ ] Expected: stats cards show members, total warnings, whitelist count, pending applications, approved vouches, and lockdown state.
- [ ] Use the member search box.
- [ ] Expected: the member table filters by name, display name, or user ID.
- [ ] Click `View` on a member.
- [ ] Expected: the selected-member panel shows warning history and mod heat history.
- [ ] Click `Add WL` for a non-whitelisted member.
- [ ] Expected: the member becomes whitelisted in the table and a whitelist log entry is posted in the log channel.
- [ ] Click `Remove WL`.
- [ ] Expected: the member is removed from whitelist and the change is logged.
- [ ] Click `Warn` and provide a reason.
- [ ] Expected: warning count increases in the dashboard and in `/warnings`.
- [ ] Click `Timeout` and provide minutes plus reason.
- [ ] Expected: the member is timed out in Discord and mod heat increases.
- [ ] Click `Kick` or `Ban` on a test account.
- [ ] Expected: the action succeeds in Discord and is logged.
- [ ] Use `Lockdown` start with `30m`.
- [ ] Expected: the same lockdown behavior happens as `/lockdown start duration:30m`.
- [ ] Use `Lockdown` end.
- [ ] Expected: the lockdown is lifted and logged.
- [ ] Review the Applications section.
- [ ] Expected: recent whitelist applications appear with applicant, voucher, character, created time, and current status.
- [ ] Click `Approve` on a pending application from the website.
- [ ] Expected: the role is granted, the application status updates to approved, and the website refresh reflects it.
- [ ] Click `Deny` on another pending application from the website.
- [ ] Expected: the application is denied and the website refresh reflects it.
- [ ] Click `Logout`.
- [ ] Expected: the session ends and returning to the page requires the password again.

## 3. Ticket System
- [ ] Run `/setup_tickets` in a support channel.
- [ ] Click `Open Ticket`.
- [ ] Expected: a `ticket-username` text channel is created in the configured ticket category.
- [ ] Expected: only the ticket opener, the bot, and configured staff can view it.
- [ ] Click `Close Ticket`.
- [ ] Expected: the bot announces deletion and removes the ticket after 5 seconds.

## 4. Core Moderation
- [ ] Test `/kick @user reason`.
- [ ] Expected: user is kicked and a log is posted in the log channel.
- [ ] Test `/ban @user reason`.
- [ ] Expected: user is banned and a log is posted.
- [ ] Test `/timeout @user 5 reason`.
- [ ] Expected: user is timed out for 5 minutes and a log is posted.
- [ ] Test `/warn @user reason`.
- [ ] Expected: warning is stored and a log is posted.
- [ ] Test `/warnings @user`.
- [ ] Expected: warning history embed is shown.
- [ ] Warn the same user 3 times.
- [ ] Expected: the user is auto-timed-out for 10 minutes on the third warning.
- [ ] Manually unban a user from Discord server settings.
- [ ] Expected: `Member Unbanned` appears in the log channel.

## 5. Whitelist Applications and Vouches
- [ ] Run `/setup_applications`.
- [ ] Expected: the application panel is posted in the configured panel channel or current channel.
- [ ] Run `/setup_applications` before setting `application_review_channel` or `application_role`.
- [ ] Expected: the bot refuses and tells staff to finish `/setup` first.
- [ ] Click `Apply`.
- [ ] Submit a character name, optional code, and a voucher mention or user ID.
- [ ] Expected: the applicant receives an ephemeral success message.
- [ ] Expected: the configured review channel receives a `Whitelist Application` embed with `Approve` and `Deny` buttons.
- [ ] Expected: the review embed shows applicant, character, code, Discord age, created date, total applies, vouch, status, and progress.
- [ ] Check the log channel after submission.
- [ ] Expected: an `APPLICATION SUBMITTED` log entry is posted.
- [ ] Submit an application with an invalid voucher name or bad user ID.
- [ ] Expected: the bot rejects it and does not create a review message.
- [ ] Submit an application where the applicant tries to vouch for themselves.
- [ ] Expected: the bot rejects self-vouching.
- [ ] Submit an application using a bot account as the voucher.
- [ ] Expected: the bot rejects bot vouchers.
- [ ] Submit an application, then try to submit another one from the same applicant before staff finishes the first.
- [ ] Expected: the bot blocks duplicate active applications.
- [ ] Click `Approve`.
- [ ] Expected: the applicant receives the configured application role.
- [ ] Expected: the approved applicant is linked to the voucher for future mirrored penalties.
- [ ] Expected: the review embed updates to `Approved` and the action buttons are effectively finished/disabled.
- [ ] Check the log channel.
- [ ] Expected: an `APPLICATION APPROVED` log entry is posted.
- [ ] Submit another application and click `Deny`.
- [ ] Expected: the application is denied without granting the role.
- [ ] Check the log channel.
- [ ] Expected: an `APPLICATION DENIED` entry is posted.
- [ ] Restart the bot while there is still a pending application in the review channel.
- [ ] Expected: the review buttons still work after restart.
- [ ] Restart the bot after an application is approved or denied.
- [ ] Expected: the old finished review message does not become active again.
- [ ] Warn an approved applicant with `/warn @user reason`.
- [ ] Expected: the voucher gets the same warning and heat increase.
- [ ] Timeout an approved applicant with `/timeout @user 5 reason`.
- [ ] Expected: the voucher gets the same timeout.
- [ ] Kick or ban an approved applicant.
- [ ] Expected: the voucher gets the same kick or ban if the bot has permission to apply it.
- [ ] Check the log channel after mirrored punishments.
- [ ] Expected: a `VOUCH PENALTY APPLIED` log entry is posted.
- [ ] Force a mirrored punishment to fail by removing the bot permission or by making the voucher unavailable.
- [ ] Expected: the original moderation action still completes and the log channel records `VOUCH PENALTY FAILED`.

## 6. Automation and Existing Protection
- [ ] Send messages rapidly to trigger anti-spam.
- [ ] Expected: the user is timed out and spam messages are purged.
- [ ] Delete a normal message.
- [ ] Expected: message deletion is logged with channel and content.
- [ ] Create an invite.
- [ ] Expected: `Invite Created` is logged.
- [ ] Delete an invite.
- [ ] Expected: `Invite Deleted` is logged.
- [ ] Simulate a server boost with `/test_boost`.
- [ ] Expected: boost thank-you message appears in the booster or welcome channel.

## 7. Community Features
- [ ] Join with an alt account.
- [ ] Expected: welcome channel message is sent.
- [ ] Expected: welcome DM is sent.
- [ ] Expected: join event and invite tracker details are logged.
- [ ] Leave with the alt account.
- [ ] Expected: goodbye message is sent and the leave event is logged.
- [ ] Send enough messages to gain XP.
- [ ] Expected: level-up message appears when threshold is reached.
- [ ] Run `/level`.
- [ ] Expected: the current level and XP are shown.
- [ ] Run `/suggest some idea`.
- [ ] Expected: suggestion embed is posted with yes/no reactions.
- [ ] Run `/schedule_announcement HH:MM message`.
- [ ] Expected: the message is posted at the scheduled time.
- [ ] Run `/add_rule test`.
- [ ] Run `/rules`.
- [ ] Expected: the new rule appears.
- [ ] Run `/gstart 1 prize 1`.
- [ ] React to the giveaway and wait for the end.
- [ ] Expected: a winner is chosen and the giveaway message is updated.
- [ ] Create a voice channel named `Join to Create`.
- [ ] Join that voice channel with a test account.
- [ ] Expected: the bot creates a new temporary voice channel using the user's display name.
- [ ] Expected: the bot automatically moves the user into the new temporary channel.
- [ ] Leave the temporary voice channel so it becomes empty.
- [ ] Expected: the empty temporary voice channel is deleted automatically.

## 8. Whitelist
- [ ] As an admin, run `/whitelist add @user`.
- [ ] Expected: the user is added to the whitelist and the change is logged.
- [ ] Run `/whitelist list`.
- [ ] Expected: the user appears in the whitelist embed.
- [ ] Run `/whitelist remove @user`.
- [ ] Expected: the user is removed and the change is logged.
- [ ] Try the add/remove commands with a non-admin account.
- [ ] Expected: access is denied.

## 9. Rank Overview and Rank Roles
- [ ] As staff, run `/rank @user`.
- [ ] Expected: the embed shows level, XP, server rank, total tracked messages, time in server, and milestone roles.
- [ ] Run `/rank` twice quickly with the same staff account.
- [ ] Expected: the second command hits the 10-second cooldown.
- [ ] Run `/rank @user` for a member with no XP record.
- [ ] Expected: `No rank data found for this user.`
- [ ] As admin, run `/rank-role add 5 @Role`.
- [ ] Run `/rank-role list`.
- [ ] Expected: the level-to-role mapping is shown.
- [ ] Run `/rank-role remove 5`.
- [ ] Expected: the mapping is removed.

## 10. Sus Check
- [ ] As staff, run `/sus-check @user` on an account younger than 30 days.
- [ ] Expected: risk level is `High`.
- [ ] Run `/sus-check @user` on an account between 30 and 90 days old.
- [ ] Expected: risk level is `Medium`.
- [ ] Run `/sus-check @user` on an account older than 90 days.
- [ ] Expected: risk level is `Low`.
- [ ] Add a user to the whitelist and run `/sus-check @user` again.
- [ ] Expected: the output shows `Whitelisted` and forces risk to `Low`.
- [ ] Expected: the response is ephemeral.

## 11. Ghost Ping Detection
- [ ] Send a message that mentions another member, then delete it within 10 seconds.
- [ ] Expected: a ghost ping entry is logged in the log channel with sender, pinged user, channel, and content.
- [ ] Mention yourself and delete the message.
- [ ] Expected: no ghost ping entry is created.
- [ ] Send a mention message, wait more than 10 seconds, then delete it.
- [ ] Expected: it is treated as a normal deleted message only.
- [ ] Add a user to the whitelist and repeat the quick-delete mention test.
- [ ] Expected: no ghost ping entry is created for the whitelisted user.

## 12. Mod Heat
- [ ] As staff, warn a user once.
- [ ] Run `/mod-heat view @user`.
- [ ] Expected: score increases by 10 and warning history is visible.
- [ ] Timeout a user and re-run `/mod-heat view @user`.
- [ ] Expected: score increases by 20.
- [ ] Kick a user and re-run `/mod-heat view @user`.
- [ ] Expected: score increases by 30.
- [ ] Ban a user and re-run `/mod-heat view @user`.
- [ ] Expected: score increases by 40.
- [ ] Expected: heat label changes according to score band.
- [ ] Add the user to the whitelist and run `/mod-heat view @user`.
- [ ] Expected: the output still works and shows that the user is whitelisted.
- [ ] As admin, run `/mod-heat reset @user`.
- [ ] Expected: score resets to 0 and the reset is logged.

## 13. Lockdown
- [ ] As staff, run `/lockdown start`.
- [ ] Expected: public text channels lose `Send Messages` for `@everyone`.
- [ ] Expected: each affected channel receives a lockdown embed.
- [ ] Run `/lockdown start` again while lockdown is active.
- [ ] Expected: the bot replies that a lockdown is already in progress.
- [ ] Run `/lockdown end`.
- [ ] Expected: original permissions are restored and unlock embeds are posted.
- [ ] Run `/lockdown start reason:test duration:30m`.
- [ ] Expected: lockdown starts and auto-unlocks after 30 minutes.
- [ ] As a non-admin staff member, run `/lockdown start reason:test duration:2h`.
- [ ] Expected: access is denied because duration is above 1 hour.
- [ ] Add a user to the whitelist during an active lockdown.
- [ ] Expected: that user keeps or gains the ability to send messages in locked public channels.
- [ ] Remove that user from the whitelist during the same lockdown.
- [ ] Expected: the extra send permission is removed again.
- [ ] Restart the bot during a timed lockdown.
- [ ] Expected: lockdown state persists and auto-unlock still happens at the expected time.

## 14. Nickname History
- [ ] Change a member nickname manually in Discord.
- [ ] Run `/nickname-history @user`.
- [ ] Expected: the new nickname appears with set time and best-effort actor attribution.
- [ ] Change the nickname again.
- [ ] Expected: the previous nickname gets an end time and the new nickname becomes active.
- [ ] Remove the nickname and run `/nickname-history @user`.
- [ ] Expected: current nickname shows as `None`.
- [ ] Run `/nickname-history @user` for someone with no tracked nickname changes.
- [ ] Expected: `No nickname history found for this user.`

## 15. Ghost Activity
- [ ] Use a member who joined more than 7 days ago.
- [ ] Ensure the member has no messages for 7+ days but has recent tracked activity or presence.
- [ ] As staff, run `/ghost-activity view`.
- [ ] Expected: the member appears in the ghost activity embed with last seen, days since message, join date, and whitelist status.
- [ ] Open the admin website and view the `Ghost Activity` section.
- [ ] Expected: the same flagged member appears in the website ghost list with last seen, days since message, and join date.
- [ ] Add the member to the whitelist and run `/ghost-activity view` again.
- [ ] Expected: the member is excluded.
- [ ] Run `/ghost-activity clear @user`.
- [ ] Expected: the dismissal is stored and logged.
- [ ] Run `/ghost-activity view` again.
- [ ] Expected: the cleared user no longer appears.
- [ ] Have the cleared user send a message.
- [ ] Run `/ghost-activity view` again.
- [ ] Expected: the dismissal is removed and normal tracking resumes.
- [ ] Leave the bot running for 24 hours.
- [ ] Expected: the daily ghost-activity scan posts flagged users to the log channel automatically.

## 16. Backup and Restore
- [ ] Run `/backup`.
- [ ] Expected: the bot returns a backup ID.
- [ ] Run `/restore <ID>`.
- [ ] Expected: roles and channels are recreated from the saved backup.

## 17. Music and Voice Playback
- [ ] Verify `.env` contains `MUSIC_BACKEND=auto` unless you are intentionally forcing `native` or `lavalink`.
- [ ] Verify `.env` contains `YTDLP_JS_RUNTIMES=node` for native YouTube extraction.
- [ ] Install Java 17+ (`java -version` should show 17 or newer).
- [ ] Install a DAVE/E2EE-capable Lavalink jar (`v4.2.2` recommended).
- [ ] Download `https://github.com/lavalink-devs/Lavalink/releases/download/4.2.2/Lavalink.jar` and place it at `lavalink\Lavalink.jar`.
- [ ] Confirm `lavalink\Lavalink.jar` exists.
- [ ] Confirm `lavalink\application.yml` exists and uses `LAVALINK_PASSWORD` (env placeholder is recommended).
- [ ] Start Lavalink with `run_lavalink.bat` (recommended) or run `java -jar .\lavalink\Lavalink.jar` from project root.
- [ ] Keep the Lavalink terminal window open while the bot is running.
- [ ] Verify `.env` contains `LAVALINK_HOST`, `LAVALINK_PORT`, and `LAVALINK_PASSWORD`.
- [ ] Start the bot and confirm startup logs show Lavalink node connection success.
- [ ] Run `/music-backend`.
- [ ] Expected: embed shows configured mode, active backend, Lavalink readiness, and last fallback reason.
- [ ] Join a voice channel as a user.
- [ ] Run `/join`.
- [ ] Expected: the bot joins your current voice channel using native voice or Lavalink fallback.
- [ ] Run `/play Never Gonna Give You Up`.
- [ ] Expected: the bot starts playback from the first search result, or falls back to Lavalink automatically if native playback fails.
- [ ] Run `/play <youtube_url>` while music is already playing.
- [ ] Expected: the new track is added to queue.
- [ ] Run `/queue`.
- [ ] Expected: queued songs are listed in order.
- [ ] Run `/skip`.
- [ ] Expected: current track stops and next queued track starts.
- [ ] Run `/stop`.
- [ ] Expected: playback stops and the queue is cleared.
- [ ] Run `/leave`.
- [ ] Expected: the bot disconnects from voice.
- [ ] Run `/play <spotify_track_url>`.
- [ ] Expected: bot resolves track title and plays via YouTube search fallback.
- [ ] Run `/play something` while not connected to voice and not in a voice channel.
- [ ] Expected: bot replies that you are not in a voice channel.

### Music Troubleshooting
- [ ] If native playback shows `No supported JavaScript runtime could be found`, confirm `node` is installed and set `YTDLP_JS_RUNTIMES=node` in `.env`.
- [ ] Expected on this machine: `where node` resolves to `C:\Program Files\nodejs\node.exe`.
- [ ] If `MUSIC_BACKEND=native`, test `/join` and `/play` with Lavalink stopped.
- [ ] Expected: native join/play either works or fails clearly without corrupting the guild session.
- [ ] If `MUSIC_BACKEND=lavalink`, test `/join` and `/play` with Lavalink running.
- [ ] Expected: music uses Lavalink directly with no native attempt.
- [ ] If `MUSIC_BACKEND=auto`, intentionally stop Lavalink and test native behavior, then start Lavalink and retry to confirm fallback is automatic.
- [ ] If you see `Unable to access jarfile Lavalink.jar`, run from the correct path: `java -jar .\lavalink\Lavalink.jar` or use `run_lavalink.bat`.
- [ ] If you see `UnsupportedClassVersionError` (class file version 61.0), upgrade Java to 17+ and retry.
- [ ] If you see `Voice websocket closed: code=4017 reason=E2EE/DAVE protocol required`, replace `lavalink\Lavalink.jar` with Lavalink `v4.2.2`.
- [ ] If you see `UnsupportedVersionWarning` from Mafic, continue if playback works; this bot applies a runtime `channelId` voice-update patch for Lavalink `4.2.x`.
- [ ] If Lavalink logs `Invalid status code for player api response: 400`, use youtube-plugin `1.18.0` and remove old plugin jars from `lavalink\plugins` before restarting.
- [ ] Confirm Lavalink startup logs show `Found plugin 'youtube-plugin' version 1.18.0`.
- [ ] If track exception says `All clients failed to load the item` or `Must find sig function from script`, add YouTube `poToken` + `visitorData` to `.env`:
- [ ] Set `YOUTUBE_POTOKEN=...` and `YOUTUBE_VISITOR_DATA=...`, then restart Lavalink.
- [ ] Keep `ANDROID_VR` / `ANDROID_MUSIC` clients enabled in `lavalink\application.yml`.
- [ ] If script path shows locale-specific variants (example `.../ar_EG/base.js`), run Lavalink with `run_lavalink.bat` so Java locale is forced to `en-US`.
- [ ] If the bot says Lavalink is not connected, verify `LAVALINK_HOST`, `LAVALINK_PORT`, and `LAVALINK_PASSWORD` match `lavalink\application.yml`.
- [ ] If `/play` finds no tracks for YouTube queries, confirm Lavalink started cleanly and loaded the YouTube plugin from `application.yml`.
