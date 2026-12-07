from __future__ import annotations

import logging

import discord
from discord.ext import commands

from .. import embeds
from ..birthdays import BirthdayError
from ..checks import CyroxCheckFailure, SilentCheckFailure
from ..economy_logic import EconomyError
from ..imaging import ImageError
from ..lastfm_parse import LastFmError
from ..mathx import MathError
from ..units import UnitError

USER_ERRORS = (EconomyError, MathError, UnitError, BirthdayError, ImageError, LastFmError)

log = logging.getLogger("cyrox.errors")


class Errors(commands.Cog):
    """Turns command errors into branded embeds. Not listed in help (no category)."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_command_error(self, ctx: commands.Context, error: Exception) -> None:
        if isinstance(error, (commands.CommandNotFound, SilentCheckFailure)):
            return
        error = getattr(error, "original", error) if isinstance(error, commands.CommandInvokeError) else error
        if isinstance(error, SilentCheckFailure):
            return
        usage = f"{ctx.clean_prefix}{ctx.command.qualified_name} {ctx.command.signature}".strip() if ctx.command else ""

        if isinstance(error, commands.MissingRequiredArgument):
            msg = f"Missing argument: `{error.param.name}`.\nUsage: `{usage}`"
        elif isinstance(error, (commands.BadArgument, commands.BadUnionArgument, commands.ConversionError)):
            msg = f"{error}\nUsage: `{usage}`"
        elif isinstance(error, commands.TooManyArguments):
            msg = f"Too many arguments.\nUsage: `{usage}`"
        elif isinstance(error, commands.MissingPermissions):
            msg = "You need: " + ", ".join(f"`{p.replace('_', ' ')}`" for p in error.missing_permissions)
        elif isinstance(error, commands.BotMissingPermissions):
            msg = "I need: " + ", ".join(f"`{p.replace('_', ' ')}`" for p in error.missing_permissions)
        elif isinstance(error, commands.CommandOnCooldown):
            msg = f"Slow down. Try again in {error.retry_after:.1f}s."
        elif isinstance(error, commands.NoPrivateMessage):
            msg = "This command only works in a server."
        elif isinstance(error, CyroxCheckFailure):
            msg = str(error)
        elif isinstance(error, commands.CheckFailure):
            msg = "You can't use this command here."
        elif isinstance(error, USER_ERRORS):
            msg = str(error)
        elif isinstance(error, discord.Forbidden):
            msg = "Discord refused: I'm missing permissions or my role is too low for that."
        else:
            log.error("Unhandled error in %s", ctx.command, exc_info=(type(error), error, error.__traceback__))
            msg = "Something went wrong. It was logged."
        try:
            await ctx.send(embed=embeds.error(msg))
        except discord.HTTPException:
            pass


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Errors(bot))
