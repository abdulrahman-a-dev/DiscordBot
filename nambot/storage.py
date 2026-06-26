import json
import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = BASE_DIR / "nambot_data.json"

DEFAULT_BOT_DATA = {
    "guilds": {},
    "backups": {},
}


def get_default_guild_data():
    return {
        "config": {
            "log_channel_id": None,
            "welcome_channel_id": None,
            "goodbye_channel_id": None,
            "welcome_msg": None,
            "welcome_dm": None,
            "welcome_title": None,
            "welcome_desc": None,
            "welcome_footer": None,
            "welcome_image": None,
            "verify_role_id": None,
            "auto_role_id": None,
            "announcement_channel_id": None,
            "ticket_category_id": None,
            "staff_role_id": None,
            "suggestion_channel_id": None,
            "booster_channel_id": None,
            "application_panel_channel_id": None,
            "application_review_channel_id": None,
            "application_role_id": None,
        },
        "levels": {},
        "warns": {},
        "scheduled_announcements": [],
        "rules": [],
        "giveaways": {},
        "timers": [],
        "sticky_messages": {},
        "auto_messages": [],
        "auto_replies": {},
        "whitelist": [],
        "rank_roles": {},
        "message_stats": {},
        "user_activity": {},
        "ghost_ping_logs": [],
        "mod_heat": {},
        "nickname_history": {},
        "ghost_activity_dismissed": {},
        "temp_voice_channels": {},
        "whitelist_applications": {},
        "vouch_links": {},
        "lockdown_state": {
            "active": False,
            "reason": None,
            "started_at": None,
            "started_by": None,
            "ends_at": None,
            "channels": {},
        },
        "nuke_snapshot": {
            "roles": [],
            "channels": [],
            "snapshot_at": None,
        },
    }


def clone_default(value):
    if isinstance(value, dict):
        return {k: clone_default(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clone_default(v) for v in value]
    return value


def merge_defaults(target, defaults):
    changed = False
    for key, default_value in defaults.items():
        if key not in target:
            target[key] = clone_default(default_value)
            changed = True
            continue
        if isinstance(default_value, dict) and isinstance(target.get(key), dict):
            if merge_defaults(target[key], default_value):
                changed = True
    return changed


class BotStorage:
    def __init__(self, path=DATA_FILE):
        self.path = Path(path)
        self.data = self.load_data()
        if merge_defaults(self.data, DEFAULT_BOT_DATA):
            self.save()

    def load_data(self):
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("w", encoding="utf-8") as file:
                json.dump(DEFAULT_BOT_DATA, file, indent=4)
            return clone_default(DEFAULT_BOT_DATA)
        with self.path.open("r", encoding="utf-8") as file:
            return json.load(file)

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w", encoding="utf-8") as file:
            json.dump(self.data, file, indent=4)

    def get_guild_data(self, guild_id):
        guild_key = str(guild_id)
        if guild_key not in self.data["guilds"]:
            self.data["guilds"][guild_key] = get_default_guild_data()
            self.save()
        guild_data = self.data["guilds"][guild_key]
        if merge_defaults(guild_data, get_default_guild_data()):
            self.save()
        return guild_data
