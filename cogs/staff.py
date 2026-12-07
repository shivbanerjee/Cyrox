from __future__ import annotations

import json
import time
from typing import List, Optional

import discord
from discord.ext import commands

from ..emoji import e
from .. import embeds, config
from ..utils import truncate

DEFAULTS = {
    "questions": ["Why do you want to join the staff team?", "How old are you?", "How many hours a week can you be active?"],
    "review_channel": None,
    "open": True,
}
MAX_QUESTIONS = 5  # Discord modals hold at most 5 inputs
manage_guild = commands.has_permissions(manage_guild=True)


def application_embed(user_id: int, answers: List[List[str]], status: str, reviewer: Optional[discord.abc.User] = None, app_id: Optional[int] = None) -> discord.Embed:
    color = {"pending": config.COLOR_WARN, "accepted": config.COLOR_OK, "declined": config.COLOR_ERR}[status]
    fields = [(truncate(q, 250), truncate(a or "-", 1000), False) for q, a in answers[:MAX_QUESTIONS]]
    fields.append(("Status", status.title() + (f" by {reviewer.mention}" if reviewer else ""), False))
    title = "Staff application" + (f" #{app_id}" if app_id else "")
    return embeds.make(title, f"Applicant: <@{user_id}> (`{user_id}`)", color=color, fields=fields, timestamp=True)


class ApplicationModal(discord.ui.Modal):
    def __init__(self, questions: List[str], review_channel_id: int) -> None:
        super().__init__(title="Staff application", timeout=900)
        self.questions = questions
        self.review_channel_id = review_channel_id
        self.inputs: List[discord.ui.TextInput] = []
        for q in questions[:MAX_QUESTIONS]:
            ti = discord.ui.TextInput(label=truncate(q, 45), placeholder=truncate(q, 100) if len(q) > 45 else None,
                                      style=discord.TextStyle.paragraph, max_length=1000, required=True)
            self.inputs.append(ti)
            self.add_item(ti)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        bot, guild, user = interaction.client, interaction.guild, interaction.user
        channel = guild.get_channel(self.review_channel_id) if guild else None
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(embed=embeds.error("The review channel no longer exists. Tell the staff."), ephemeral=True)
            return
        answers = [[q, ti.value] for q, ti in zip(self.questions, self.inputs)]
        app_id = await bot.db.insert(
            "INSERT INTO applications (guild_id, user_id, answers, created_at) VALUES (?, ?, ?, ?)",
            (guild.id, user.id, json.dumps(answers), time.time()))
        try:
            msg = await channel.send(embed=application_embed(user.id, answers, "pending", app_id=app_id), view=ReviewView())
        except discord.HTTPException:
            await bot.db.execute("DELETE FROM applications WHERE id=?", (app_id,))
            await interaction.response.send_message(embed=embeds.error("I couldn't post your application. Tell the staff."), ephemeral=True)
            return
        await bot.db.execute("UPDATE applications SET message_id=? WHERE id=?", (msg.id, app_id))
        await interaction.response.send_message(embed=embeds.success("Your application was submitted. You'll get a DM with the result."), ephemeral=True)


class ApplyView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(label="Apply", emoji="📝", style=discord.ButtonStyle.primary, custom_id="cyrox:staff:apply")
    async def apply(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        bot, guild, user = interaction.client, interaction.guild, interaction.user
        if guild is None:
            return
        cfg = await bot.db.get_config(guild.id, "staff", DEFAULTS)
        if not cfg["open"] or not cfg["review_channel"]:
            await interaction.response.send_message(embed=embeds.error("Applications are closed right now."), ephemeral=True)
            return
        pending = await bot.db.fetchone("SELECT 1 FROM applications WHERE guild_id=? AND user_id=? AND status='pending'", (guild.id, user.id))
        if pending:
            await interaction.response.send_message(embed=embeds.error("You already have a pending application."), ephemeral=True)
            return
        await interaction.response.send_modal(ApplicationModal(cfg["questions"], cfg["review_channel"]))


class ReviewView(discord.ui.View):
    def __init__(self, disabled: bool = False) -> None:
        super().__init__(timeout=None)
        self.accept.disabled = disabled
        self.decline.disabled = disabled

    async def _decide(self, interaction: discord.Interaction, status: str) -> None:
        bot = interaction.client
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(embed=embeds.error("You need Manage Server to review applications."), ephemeral=True)
            return
        row = await bot.db.fetchone("SELECT * FROM applications WHERE message_id=?", (interaction.message.id,))
        if row is None or row["status"] != "pending":
            await interaction.response.send_message(embed=embeds.error("This application was already handled."), ephemeral=True)
            return
        claimed = await bot.db.execute("UPDATE applications SET status=? WHERE id=? AND status='pending'", (status, row["id"]))
        if not claimed:
            await interaction.response.send_message(embed=embeds.error("This application was already handled."), ephemeral=True)
            return
        answers = json.loads(row["answers"])
        await interaction.response.edit_message(embed=application_embed(row["user_id"], answers, status, interaction.user, row["id"]),
                                                view=ReviewView(disabled=True))
        member = interaction.guild.get_member(row["user_id"])
        if member is not None:
            try:
                color = config.COLOR_OK if status == "accepted" else config.COLOR_ERR
                await member.send(embed=embeds.make(f"Your staff application was {status}", f"Server: **{interaction.guild.name}**", color=color))
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Accept", emoji="✅", style=discord.ButtonStyle.success, custom_id="cyrox:staff:accept")
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._decide(interaction, "accepted")

    @discord.ui.button(label="Decline", emoji="❌", style=discord.ButtonStyle.danger, custom_id="cyrox:staff:decline")
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._decide(interaction, "declined")


class Staff(commands.Cog):
    category = "staff"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        self.bot.add_view(ApplyView())
        self.bot.add_view(ReviewView())

    @commands.group(name="staff", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def staff(self, ctx: commands.Context) -> None:
        """Show the staff application settings."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "staff", DEFAULTS)
        qs = "\n".join(f"{i}. {q}" for i, q in enumerate(cfg["questions"], 1))
        await ctx.send(embed=embeds.make(f"{e('gear_spin')} Staff applications", fields=[
            ("Status", "🟢 Open" if cfg["open"] else "🔴 Closed", True),
            ("Review channel", f"<#{cfg['review_channel']}>" if cfg["review_channel"] else "not set", True),
            ("Questions", qs or "none", False)]))

    @staff.command(name="channel")
    @commands.guild_only()
    @manage_guild
    async def staff_channel(self, ctx: commands.Context, channel: discord.TextChannel) -> None:
        """Set the channel where applications are reviewed (keep it staff-only)."""
        await self.bot.db.update_config(ctx.guild.id, "staff", DEFAULTS, review_channel=channel.id)
        await ctx.send(embed=embeds.success(f"Applications will be posted in {channel.mention}. Make sure only staff can see it."))

    @staff.command(name="panel")
    @commands.guild_only()
    @manage_guild
    async def staff_panel(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
        """Post the Apply button panel."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "staff", DEFAULTS)
        if not cfg["review_channel"]:
            await ctx.send(embed=embeds.error(f"Set the review channel first: `{ctx.clean_prefix}staff channel #channel`"))
            return
        target = channel or ctx.channel
        await target.send(embed=embeds.make("Staff applications", "Press the button to apply. You'll answer a few questions in a form."), view=ApplyView())
        if target.id != ctx.channel.id:
            await ctx.send(embed=embeds.success(f"Panel posted in {target.mention}."))

    @staff.command(name="questions")
    @commands.guild_only()
    @manage_guild
    async def staff_questions(self, ctx: commands.Context) -> None:
        """List the application questions."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "staff", DEFAULTS)
        await ctx.send(embed=embeds.make("Questions", "\n".join(f"{i}. {q}" for i, q in enumerate(cfg["questions"], 1)) or "none"))

    @staff.command(name="addquestion")
    @commands.guild_only()
    @manage_guild
    async def staff_addquestion(self, ctx: commands.Context, *, question: str) -> None:
        """Add a question (max 5 in total)."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "staff", DEFAULTS)
        if len(cfg["questions"]) >= MAX_QUESTIONS:
            await ctx.send(embed=embeds.error(f"At most {MAX_QUESTIONS} questions fit in a form."))
            return
        cfg["questions"].append(question.strip()[:200])
        await self.bot.db.update_config(ctx.guild.id, "staff", DEFAULTS, questions=cfg["questions"])
        await ctx.send(embed=embeds.success("Question added."))

    @staff.command(name="removequestion")
    @commands.guild_only()
    @manage_guild
    async def staff_removequestion(self, ctx: commands.Context, number: int) -> None:
        """Remove a question by its number (at least one must stay)."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "staff", DEFAULTS)
        if not 1 <= number <= len(cfg["questions"]) or len(cfg["questions"]) <= 1:
            await ctx.send(embed=embeds.error("No such question, or it is the last one."))
            return
        cfg["questions"].pop(number - 1)
        await self.bot.db.update_config(ctx.guild.id, "staff", DEFAULTS, questions=cfg["questions"])
        await ctx.send(embed=embeds.success("Question removed."))

    @staff.command(name="open")
    @commands.guild_only()
    @manage_guild
    async def staff_open(self, ctx: commands.Context) -> None:
        """Open applications."""
        await self.bot.db.update_config(ctx.guild.id, "staff", DEFAULTS, open=True)
        await ctx.send(embed=embeds.success("Applications are open."))

    @staff.command(name="close")
    @commands.guild_only()
    @manage_guild
    async def staff_close(self, ctx: commands.Context) -> None:
        """Close applications."""
        await self.bot.db.update_config(ctx.guild.id, "staff", DEFAULTS, open=False)
        await ctx.send(embed=embeds.success("Applications are closed."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Staff(bot))
