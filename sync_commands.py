import asyncio

import main

main.SYNC_COMMANDS_ON_STARTUP = False
main.command_sync_task = None

sync_finished = asyncio.Event()
sync_started = False


async def attempt_sync(label, timeout_seconds, **sync_kwargs):
    print(f"[sync] Attempting {label} sync with {sync_kwargs} (timeout={timeout_seconds}s)", flush=True)
    try:
        await asyncio.wait_for(main.bot.sync_commands(**sync_kwargs), timeout=timeout_seconds)
        print(f"[sync] {label} sync completed successfully.", flush=True)
        return True
    except asyncio.TimeoutError:
        print(f"[sync] {label} sync timed out after {timeout_seconds}s.", flush=True)
        return False
    except Exception as exc:
        print(f"[sync] {label} sync failed: {exc}", flush=True)
        return False

async def attempt_per_command_sync(guild_id, timeout_seconds=25):
    print(f"[sync] Starting per-command diagnostic sync for guild {guild_id}", flush=True)
    for command in main.bot.pending_application_commands:
        print(f"[sync] Testing command: {command.name}", flush=True)
        try:
            await asyncio.wait_for(
                main.bot.register_commands(
                    commands=[command],
                    guild_id=guild_id,
                    method="individual",
                    force=True,
                    delete_existing=False,
                ),
                timeout=timeout_seconds,
            )
            print(f"[sync] Command synced: {command.name}", flush=True)
        except asyncio.TimeoutError:
            print(f"[sync] Command timed out: {command.name}", flush=True)
            return False
        except Exception as exc:
            print(f"[sync] Command failed: {command.name} -> {exc}", flush=True)
            return False
    print("[sync] Per-command diagnostic sync finished.", flush=True)
    return True


@main.bot.listen("on_ready")
async def sync_once():
    global sync_started
    if sync_started:
        return
    sync_started = True

    if not main.debug_guilds:
        print("[sync] DEBUG_GUILD_ID is not set. Put your server ID in .env first.", flush=True)
        sync_finished.set()
        return

    print(f"[sync] Connected as {main.bot.user} | guild sync target={main.debug_guilds}", flush=True)

    success = await attempt_sync(
        "guild bulk",
        60,
        guild_ids=main.debug_guilds,
        method="bulk",
        force=True,
        delete_existing=False,
    )

    if not success:
        success = await attempt_sync(
            "guild individual",
            30,
            guild_ids=main.debug_guilds,
            method="individual",
            force=True,
            delete_existing=False,
        )

    if not success:
        success = await attempt_per_command_sync(main.debug_guilds[0])

    if success:
        names = [cmd.name for cmd in main.bot.pending_application_commands]
        print(f"[sync] Sync complete. Pending command names: {names}", flush=True)
    else:
        print("[sync] All sync strategies failed.", flush=True)

    sync_finished.set()


async def run_sync():
    if not main.TOKEN:
        print("[sync] DISCORD_TOKEN not found in .env", flush=True)
        return

    print(
        f"[sync] Launching one-shot command sync with debug_guilds={main.debug_guilds}",
        flush=True,
    )

    bot_task = asyncio.create_task(main.bot.start(main.TOKEN, reconnect=False))
    try:
        await asyncio.wait_for(sync_finished.wait(), timeout=300)
    except asyncio.TimeoutError:
        print("[sync] Sync runner timed out waiting for completion.", flush=True)
    finally:
        await main.bot.close()
        try:
            await bot_task
        except Exception as exc:
            # Closing the bot intentionally can surface transport/session noise.
            if "Session is closed" not in str(exc):
                raise


if __name__ == "__main__":
    asyncio.run(run_sync())
