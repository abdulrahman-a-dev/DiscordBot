import discord
from discord.ext import commands
import asyncio


class TreeCompat:
    def __init__(self, bot):
        self.bot = bot

    def command(self, *args, **kwargs):
        return self.bot.slash_command(*args, **kwargs)

    async def sync(self, *args, guild_ids=None, **kwargs):
        sync_kwargs = {"method": "bulk"}
        if guild_ids is not None:
            sync_kwargs["guild_ids"] = guild_ids
        else:
            debug_guilds = getattr(self.bot, "debug_guilds", None) or []
            if debug_guilds:
                sync_kwargs["guild_ids"] = debug_guilds
        
        # Keep compatibility with extra kwargs
        for k, v in kwargs.items():
            sync_kwargs[k] = v

        try:
            await asyncio.wait_for(self.bot.sync_commands(**sync_kwargs), timeout=90)
        except asyncio.TimeoutError as exc:
            raise RuntimeError(f"Slash command sync timed out after 90s ({sync_kwargs})") from exc
        return list(self.bot.walk_application_commands())

    def add_command(self, command):
        self.bot.add_application_command(command)
        return command


class AppCommandsCompat:
    Group = discord.SlashCommandGroup

    class checks:
        has_permissions = staticmethod(commands.has_permissions)

    @staticmethod
    def describe(**kwargs):
        def decorator(func):
            existing = getattr(func, "__nambot_describe__", {})
            existing.update(kwargs)
            func.__nambot_describe__ = existing
            return func

        return decorator


def attach_tree_compat(bot):
    bot.tree = TreeCompat(bot)
    return bot
