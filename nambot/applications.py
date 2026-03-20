from datetime import datetime, timedelta, timezone
import re

import discord


def timeout_until(minutes):
    return datetime.now(timezone.utc) + timedelta(minutes=minutes)


class ApplicationPanelButton(discord.ui.Button):
    def __init__(self, manager):
        super().__init__(
            label="Apply",
            style=discord.ButtonStyle.green,
            custom_id="whitelist_application_open",
        )
        self.manager = manager

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(ApplicationModal(self.manager))


class ApplicationPanelView(discord.ui.View):
    def __init__(self, manager):
        super().__init__(timeout=None)
        self.add_item(ApplicationPanelButton(manager))


class ApplicationReviewButton(discord.ui.Button):
    def __init__(self, manager, application_id, action, disabled=False):
        labels = {
            "approve": "Approve",
            "deny": "Deny",
        }
        styles = {
            "approve": discord.ButtonStyle.green,
            "deny": discord.ButtonStyle.danger,
        }
        super().__init__(
            label=labels[action],
            style=styles[action],
            custom_id=f"application:{action}:{application_id}",
            disabled=disabled,
        )
        self.manager = manager
        self.application_id = application_id
        self.action_name = action

    async def callback(self, interaction: discord.Interaction):
        await self.manager.handle_review_action(interaction, self.application_id, self.action_name)


class ApplicationReviewView(discord.ui.View):
    def __init__(self, manager, application_id, disabled=False):
        super().__init__(timeout=None)
        for action in ("approve", "deny"):
            self.add_item(ApplicationReviewButton(manager, application_id, action, disabled=disabled))


class ApplicationModal(discord.ui.Modal):
    def __init__(self, manager):
        super().__init__(
            discord.ui.InputText(
                label="Character Name",
                placeholder="Enter the character name for this application",
                max_length=100,
            ),
            discord.ui.InputText(
                label="Code",
                placeholder="Invite code / referral code / n/a",
                required=False,
                max_length=100,
            ),
            discord.ui.InputText(
                label="Voucher",
                placeholder="Mention or paste the user ID of the person vouching for you",
                max_length=100,
            ),
            title="Whitelist Application",
            custom_id="whitelist_application_modal",
        )
        self.manager = manager

    async def callback(self, interaction: discord.Interaction):
        await self.manager.handle_submission(interaction, self.children)


class ApplicationManager:
    ACTIVE_STATUSES = {"pending_review", "pending_vouch", "vouch_accepted"}
    FINAL_STATUSES = {"approved", "denied", "vouch_denied"}

    def __init__(
        self,
        bot,
        *,
        get_guild_data,
        save_data,
        send_log,
        is_staff,
        ensure_mod_heat_seed,
        add_mod_heat_action,
        now_timestamp,
        format_ts,
        recent_ban_actions,
        recent_kick_actions,
    ):
        self.bot = bot
        self.get_guild_data = get_guild_data
        self.save_data = save_data
        self.send_log = send_log
        self.is_staff = is_staff
        self.ensure_mod_heat_seed = ensure_mod_heat_seed
        self.add_mod_heat_action = add_mod_heat_action
        self.now_timestamp = now_timestamp
        self.format_ts = format_ts
        self.recent_ban_actions = recent_ban_actions
        self.recent_kick_actions = recent_kick_actions

    async def safe_interaction_defer(self, interaction, *, ephemeral=False):
        if interaction.response.is_done():
            return True
        try:
            await interaction.response.defer(ephemeral=ephemeral)
            return True
        except (discord.NotFound, discord.HTTPException):
            return interaction.response.is_done()

    async def safe_interaction_send(self, interaction, content=None, *, embed=None, ephemeral=False):
        try:
            if interaction.response.is_done():
                await interaction.followup.send(content, embed=embed, ephemeral=ephemeral)
            else:
                await interaction.response.send_message(content, embed=embed, ephemeral=ephemeral)
            return True
        except (discord.NotFound, discord.HTTPException):
            return False

    def register_persistent_views(self):
        self.bot.add_view(ApplicationPanelView(self))

    async def restore_review_views(self):
        for guild in self.bot.guilds:
            g_data = self.get_guild_data(guild.id)
            for app_id, application in g_data.get("whitelist_applications", {}).items():
                if application.get("status") in self.ACTIVE_STATUSES:
                    self.bot.add_view(ApplicationReviewView(self, app_id))
                    await self.update_review_message(guild, application)

    def make_panel_view(self):
        return ApplicationPanelView(self)

    def generate_application_id(self, user_id):
        return f"{user_id}-{int(self.now_timestamp() * 1000)}"

    def resolve_member_reference(self, guild, raw_value):
        if not raw_value:
            return None
        raw_value = raw_value.strip()
        mention_match = re.fullmatch(r"<@!?(\d+)>", raw_value)
        if mention_match:
            return guild.get_member(int(mention_match.group(1)))
        if raw_value.isdigit():
            return guild.get_member(int(raw_value))

        lowered = raw_value.casefold()
        for member in guild.members:
            if member.name.casefold() == lowered or member.display_name.casefold() == lowered:
                return member
        return None

    def count_user_applications(self, g_data, applicant_id):
        applicant_id = str(applicant_id)
        return sum(
            1
            for application in g_data.get("whitelist_applications", {}).values()
            if str(application.get("applicant_id")) == applicant_id
        )

    def find_active_application_id(self, g_data, applicant_id):
        applicant_id = str(applicant_id)
        for app_id, application in g_data.get("whitelist_applications", {}).items():
            if str(application.get("applicant_id")) != applicant_id:
                continue
            if application.get("status") in self.ACTIVE_STATUSES:
                return app_id
        return None

    def get_status_label(self, application):
        status = application.get("status", "pending_review")
        labels = {
            "pending_review": "Pending Review",
            "pending_vouch": "Pending Review",
            "vouch_accepted": "Pending Review",
            "vouch_denied": "Denied",
            "approved": "Approved",
            "denied": "Denied",
        }
        return labels.get(status, status.replace("_", " ").title())

    def get_progress_value(self, application):
        status = application.get("status", "pending_review")
        if status in {"pending_review", "pending_vouch", "vouch_accepted"}:
            return 1
        return 2

    def build_progress_bar(self, step_value):
        filled = max(0, min(2, int(step_value)))
        return f"[{'#' * filled}{'-' * (2 - filled)}] {filled}/2"

    def build_application_embed(self, guild, application):
        applicant = guild.get_member(int(application["applicant_id"])) if guild else None
        voucher = guild.get_member(int(application["voucher_id"])) if guild else None
        applicant_tag = applicant.mention if applicant else f"<@{application['applicant_id']}>"
        voucher_tag = voucher.mention if voucher else f"<@{application['voucher_id']}>"
        account_created = applicant.created_at if applicant else None
        account_age_days = (datetime.now() - account_created.replace(tzinfo=None)).days if account_created else None
        created_value = discord.utils.format_dt(account_created, "D") if account_created else "Unknown"
        age_value = f"{account_age_days} days" if account_age_days is not None else "Unknown"
        total_applies = self.count_user_applications(self.get_guild_data(guild.id), application["applicant_id"]) if guild else 1

        embed = discord.Embed(title="Whitelist Application", color=discord.Color.orange())
        embed.add_field(name="Applicant", value=applicant_tag, inline=True)
        embed.add_field(name="Character", value=application.get("character_name", "n/a"), inline=True)
        embed.add_field(name="Code", value=application.get("code") or "n/a", inline=True)
        embed.add_field(name="Discord Age", value=age_value, inline=True)
        embed.add_field(name="Created", value=created_value, inline=True)
        embed.add_field(name="Total Applies", value=str(total_applies), inline=True)
        embed.add_field(name="Vouch", value=voucher_tag, inline=False)
        embed.add_field(name="Status", value=self.get_status_label(application), inline=False)
        embed.add_field(name="Progress", value=self.build_progress_bar(self.get_progress_value(application)), inline=False)
        embed.set_footer(text=f"Application ID: {application['id']}")
        embed.timestamp = datetime.fromtimestamp(application.get("created_at", self.now_timestamp()))

        if application.get("last_updated_by"):
            embed.add_field(
                name="Last Updated",
                value=f"{application['last_updated_by']} at {self.format_ts(application.get('updated_at'), 'f')}",
                inline=False,
            )
        return embed

    async def notify_user(self, guild, user_id, message):
        member = guild.get_member(int(user_id))
        if not member:
            return
        try:
            await member.send(message)
        except Exception:
            pass

    async def update_review_message(self, guild, application):
        if not guild:
            return
        channel_id = application.get("review_channel_id")
        message_id = application.get("review_message_id")
        if not channel_id or not message_id:
            return

        channel = guild.get_channel(int(channel_id))
        if not channel:
            return

        try:
            message = await channel.fetch_message(int(message_id))
        except Exception:
            return

        view = ApplicationReviewView(
            self,
            application["id"],
            disabled=application.get("status") in self.FINAL_STATUSES,
        )
        await message.edit(embed=self.build_application_embed(guild, application), view=view)

    async def handle_submission(self, interaction, modal_children):
        if not interaction.guild:
            await self.safe_interaction_send(interaction, "Applications can only be submitted inside a server.", ephemeral=True)
            return

        g_data = self.get_guild_data(interaction.guild_id)
        config = g_data.get("config", {})
        review_channel_id = config.get("application_review_channel_id")
        application_role_id = config.get("application_role_id")
        if not review_channel_id or not application_role_id:
            await self.safe_interaction_send(
                interaction,
                "Applications are not configured yet. Ask staff to set the review channel and application role in /setup.",
                ephemeral=True,
            )
            return

        existing_app_id = self.find_active_application_id(g_data, interaction.user.id)
        if existing_app_id:
            await self.safe_interaction_send(interaction, "You already have an active application waiting for review.", ephemeral=True)
            return

        character_name = modal_children[0].value.strip()
        code_value = modal_children[1].value.strip() if modal_children[1].value else ""
        voucher_raw = modal_children[2].value.strip()
        voucher_member = self.resolve_member_reference(interaction.guild, voucher_raw)
        if not voucher_member:
            await self.safe_interaction_send(interaction, "I could not find that voucher. Use a mention or exact user ID.", ephemeral=True)
            return
        if voucher_member.bot:
            await self.safe_interaction_send(interaction, "Bots cannot vouch for applications.", ephemeral=True)
            return
        if voucher_member.id == interaction.user.id:
            await self.safe_interaction_send(interaction, "You cannot vouch for yourself.", ephemeral=True)
            return

        review_channel = interaction.guild.get_channel(int(review_channel_id))
        if not review_channel:
            await self.safe_interaction_send(interaction, "The configured application review channel was not found.", ephemeral=True)
            return

        application_id = self.generate_application_id(interaction.user.id)
        application = {
            "id": application_id,
            "applicant_id": interaction.user.id,
            "voucher_id": voucher_member.id,
            "character_name": character_name,
            "code": code_value or "n/a",
            "status": "pending_review",
            "created_at": self.now_timestamp(),
            "updated_at": self.now_timestamp(),
            "review_channel_id": review_channel.id,
            "review_message_id": None,
            "last_updated_by": str(interaction.user),
        }
        g_data["whitelist_applications"][application_id] = application
        self.save_data()

        view = ApplicationReviewView(self, application_id)
        try:
            review_message = await review_channel.send(
                embed=self.build_application_embed(interaction.guild, application),
                view=view,
            )
        except Exception as exc:
            g_data["whitelist_applications"].pop(application_id, None)
            self.save_data()
            await self.safe_interaction_send(interaction, f"Failed to send the application to staff review: {exc}", ephemeral=True)
            return

        application["review_message_id"] = review_message.id
        application["last_updated_by"] = f"Submitted by {interaction.user}"
        self.save_data()
        self.bot.add_view(ApplicationReviewView(self, application_id))

        await self.send_log(
            interaction.guild,
            f"APPLICATION SUBMITTED | Applicant: {interaction.user} | Voucher: {voucher_member} | Application ID: {application_id}",
        )
        await self.safe_interaction_send(interaction, "Your application has been submitted for staff review.", ephemeral=True)

    async def process_review_action(self, guild, application_id, action, actor_label):
        g_data = self.get_guild_data(guild.id)
        application = g_data.get("whitelist_applications", {}).get(application_id)
        if not application:
            return False, "That application no longer exists."

        if application.get("status") in self.FINAL_STATUSES:
            return False, "That application is already finished."

        if action == "accept_vouch":
            action = "approve"
        elif action == "deny_vouch":
            action = "deny"

        applicant = guild.get_member(int(application["applicant_id"]))
        if action == "approve":
            role_id = g_data.get("config", {}).get("application_role_id")
            role = guild.get_role(int(role_id)) if role_id else None
            if not applicant:
                return False, "The applicant is no longer in the server."
            if not role:
                return False, "The configured application role was not found."
            try:
                await applicant.add_roles(role, reason=f"Whitelist application approved by {actor_label}")
            except Exception as exc:
                return False, f"Failed to grant the role: {exc}"

            application["status"] = "approved"
            application["updated_at"] = self.now_timestamp()
            application["last_updated_by"] = f"Approved by {actor_label}"
            g_data["vouch_links"][str(application["applicant_id"])] = {
                "voucher_id": application["voucher_id"],
                "application_id": application["id"],
                "approved_at": self.now_timestamp(),
                "approved_by": str(actor_label),
            }
            self.save_data()
            await self.update_review_message(guild, application)
            await self.notify_user(
                guild,
                application["applicant_id"],
                f"Your whitelist application was approved. You received the {role.name} role.",
            )
            await self.send_log(
                guild,
                f"APPLICATION APPROVED | Applicant: <@{application['applicant_id']}> | Voucher: <@{application['voucher_id']}> | Role: {role.name} | By: {actor_label}",
            )
            return True, "Application approved and role granted."

        if action == "deny":
            application["status"] = "denied"
            application["updated_at"] = self.now_timestamp()
            application["last_updated_by"] = f"Denied by {actor_label}"
            self.save_data()
            await self.update_review_message(guild, application)
            await self.notify_user(guild, application["applicant_id"], "Your whitelist application was denied.")
            await self.send_log(
                guild,
                f"APPLICATION DENIED | Applicant: <@{application['applicant_id']}> | Voucher: <@{application['voucher_id']}> | By: {actor_label}",
            )
            return True, "Application denied."

        return False, "Unknown application action."

    async def handle_review_action(self, interaction, application_id, action):
        if not self.is_staff(interaction):
            await self.safe_interaction_send(interaction, "You need staff permissions.", ephemeral=True)
            return

        await self.safe_interaction_defer(interaction, ephemeral=True)
        success, message = await self.process_review_action(interaction.guild, application_id, action, str(interaction.user))
        await self.safe_interaction_send(interaction, message, ephemeral=True)

    async def handle_review_action_from_web(self, guild, application_id, action, actor_label):
        return await self.process_review_action(guild, application_id, action, actor_label)

    async def post_application_panel(self, interaction):
        if not self.is_staff(interaction):
            await self.safe_interaction_send(interaction, "You need 'Manage Server' or Staff Role.", ephemeral=True)
            return

        g_data = self.get_guild_data(interaction.guild_id)
        target_channel_id = g_data["config"].get("application_panel_channel_id")
        review_channel_id = g_data["config"].get("application_review_channel_id")
        application_role_id = g_data["config"].get("application_role_id")

        if not review_channel_id or not application_role_id:
            await self.safe_interaction_send(
                interaction,
                "Configure the application review channel and application role first with /setup.",
                ephemeral=True,
            )
            return

        target_channel = interaction.guild.get_channel(int(target_channel_id)) if target_channel_id else interaction.channel
        if not target_channel:
            await self.safe_interaction_send(interaction, "The configured application panel channel was not found.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Whitelist Applications",
            description="Click Apply to submit your whitelist application. A valid voucher is required.",
            color=discord.Color.orange(),
        )
        embed.add_field(
            name="How it works",
            value="1. Submit the form\n2. Staff reviews the application and voucher\n3. Staff approves or denies the application",
            inline=False,
        )
        await target_channel.send(embed=embed, view=self.make_panel_view())
        await self.safe_interaction_send(interaction, f"Application panel sent to {target_channel.mention}.", ephemeral=True)

    def append_warning_entry(self, g_data, user_id, moderator_name, reason):
        user_id = str(user_id)
        self.ensure_mod_heat_seed(g_data, user_id)
        if user_id not in g_data["warns"]:
            g_data["warns"][user_id] = []
        g_data["warns"][user_id].append(
            {"reason": reason, "author": str(moderator_name), "time": str(datetime.now())}
        )

    async def mirror_penalty_to_voucher(
        self,
        guild,
        applicant_id,
        action,
        points,
        moderator,
        reason="No reason provided",
        timeout_minutes=None,
    ):
        if not guild:
            return False

        g_data = self.get_guild_data(guild.id)
        vouch_link = g_data.get("vouch_links", {}).get(str(applicant_id))
        if not vouch_link:
            return False

        voucher_id = int(vouch_link.get("voucher_id"))
        if voucher_id == int(applicant_id):
            return False

        voucher_member = guild.get_member(voucher_id)
        mirror_reason = f"Mirrored {action} because of vouched member {applicant_id}. Original reason: {reason}"

        try:
            if action == "Warning":
                self.append_warning_entry(g_data, voucher_id, moderator, mirror_reason)
                self.save_data()
                self.add_mod_heat_action(guild.id, voucher_id, "Warning", points, moderator, mirror_reason)
            elif action == "Mute/Timeout":
                if not voucher_member:
                    raise RuntimeError("Voucher is not in the server.")
                minutes = timeout_minutes if timeout_minutes is not None else 10
                await voucher_member.timeout(timeout_until(minutes), reason=mirror_reason)
                self.add_mod_heat_action(guild.id, voucher_id, "Mute/Timeout", points, moderator, mirror_reason)
            elif action == "Kick":
                if not voucher_member:
                    raise RuntimeError("Voucher is not in the server.")
                self.recent_kick_actions[f"{guild.id}:{voucher_id}"] = self.now_timestamp()
                await voucher_member.kick(reason=mirror_reason)
                self.add_mod_heat_action(guild.id, voucher_id, "Kick", points, moderator, mirror_reason)
            elif action == "Ban":
                if not voucher_member:
                    raise RuntimeError("Voucher is not in the server.")
                self.recent_ban_actions[f"{guild.id}:{voucher_id}"] = self.now_timestamp()
                await voucher_member.ban(reason=mirror_reason)
                self.add_mod_heat_action(guild.id, voucher_id, "Ban", points, moderator, mirror_reason)
            else:
                return False
        except Exception as exc:
            await self.send_log(
                guild,
                f"VOUCH PENALTY FAILED | Applicant: <@{applicant_id}> | Voucher: <@{voucher_id}> | Action: {action} | Error: {exc}",
            )
            return False

        await self.send_log(
            guild,
            f"VOUCH PENALTY APPLIED | Applicant: <@{applicant_id}> | Voucher: <@{voucher_id}> | Action: {action} | By: {moderator}",
        )
        return True
