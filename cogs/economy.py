from __future__ import annotations

import asyncio
import random
import time
from typing import Optional

import discord
from discord.ext import commands

from ..emoji import e
from .. import config, economy_db as edb, embeds
from ..economy_logic import (COOLDOWNS, ITEMS, LOOT, MAX_BET, WEEKLY_AMOUNT, EconomyError, beg_outcome, crime_outcome,
                             format_money, loot_roll, parse_amount, resolve_item, roulette_payout, roulette_spin,
                             slots_spin, work_payout, DEFAULT_SYMBOL, rob_outcome)
from ..games_logic import blackjack_outcome, dealer_play, hand_value, is_blackjack, new_deck, show_hand
from ..utils import fmt_duration

manage_guild = commands.has_permissions(manage_guild=True)


class BlackjackView(discord.ui.View):
    def __init__(self, cog: "Economy", ctx: commands.Context, bet: int, symbol: str) -> None:
        super().__init__(timeout=90)
        self.cog, self.ctx, self.bet, self.symbol = cog, ctx, bet, symbol
        self.deck = new_deck(random)
        self.player = [self.deck.pop(), self.deck.pop()]
        self.dealer = [self.deck.pop(), self.deck.pop()]
        self.message: Optional[discord.Message] = None
        self.finished = False

    def table(self, reveal: bool, footer: str = "", color: int = config.COLOR_MAIN) -> discord.Embed:
        dealer = show_hand(self.dealer) + f" (**{hand_value(self.dealer)}**)" if reveal else f"`{self.dealer[0][0]}{self.dealer[0][1]}` `??`"
        return embeds.make("Blackjack", f"Bet: **{format_money(self.bet, self.symbol)}**\n\nYour hand: {show_hand(self.player)} (**{hand_value(self.player)}**)\n"
                                        f"Dealer: {dealer}\n\n{footer}", color=color)

    async def finish(self, interaction: Optional[discord.Interaction]) -> None:
        if self.finished:
            return
        self.finished = True
        self.stop()
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        if hand_value(self.player) <= 21 and not is_blackjack(self.player):
            dealer_play(self.deck, self.dealer)
        outcome = blackjack_outcome(self.player, self.dealer)
        payout = {"blackjack": self.bet * 5 // 2, "win": self.bet * 2, "push": self.bet, "lose": 0}[outcome]
        if payout:
            await self.cog.tx(lambda c: edb.add_wallet(c, self.ctx.guild.id, self.ctx.author.id, payout))
        text = {"blackjack": f"🃏 Blackjack! You win **{format_money(payout - self.bet, self.symbol)}**.",
                "win": f"🎉 You win **{format_money(self.bet, self.symbol)}**!",
                "push": "🤝 Push, your bet is returned.",
                "lose": f"💀 You lose **{format_money(self.bet, self.symbol)}**."}[outcome]
        color = config.COLOR_OK if outcome in ("blackjack", "win") else config.COLOR_WARN if outcome == "push" else config.COLOR_ERR
        embed = self.table(True, text, color)
        if interaction is not None:
            await interaction.response.edit_message(embed=embed, view=self)
        elif self.message is not None:
            try:
                await self.message.edit(embed=embed, view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Hit", emoji="🃏", style=discord.ButtonStyle.primary)
    async def hit(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.player.append(self.deck.pop())
        if hand_value(self.player) >= 21:
            await self.finish(interaction)
        else:
            await interaction.response.edit_message(embed=self.table(False, "Hit or stand?"), view=self)

    @discord.ui.button(label="Stand", emoji="✋", style=discord.ButtonStyle.secondary)
    async def stand(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.finish(interaction)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.ctx.author.id:
            await interaction.response.send_message(embed=embeds.error("This is not your table."), ephemeral=True)
            return False
        return True

    async def on_timeout(self) -> None:
        await self.finish(None)


class Economy(commands.Cog):
    category = "economy"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # ---- helpers
    async def tx(self, fn):
        return await self.bot.db.transaction(fn)

    async def symbol(self, guild_id: int) -> str:
        return (await self.bot.db.get_config(guild_id, "economy", {"symbol": DEFAULT_SYMBOL}))["symbol"]

    async def _cooldown(self, ctx: commands.Context, key: str) -> bool:
        """True when free (and now started). Sends the remaining time otherwise."""
        remaining = await self.tx(lambda c: edb.claim_cooldown(c, ctx.guild.id, ctx.author.id, key, COOLDOWNS[key], time.time()))
        if remaining:
            await ctx.send(embed=embeds.error(f"You can use `{key}` again in **{fmt_duration(remaining)}**."))
            return False
        return True

    async def _bet(self, ctx: commands.Context, amount: str) -> Optional[int]:
        wallet = (await self.tx(lambda c: edb.balances(c, ctx.guild.id, ctx.author.id)))[0]
        bet = parse_amount(amount, wallet)
        if bet > MAX_BET:
            raise EconomyError(f"The maximum bet is {MAX_BET:,}.")
        if bet > wallet:
            raise EconomyError(f"You only have {wallet:,} in your wallet.")
        return bet

    # ---- basics
    @commands.command(aliases=["bal", "money", "wallet"])
    @commands.guild_only()
    async def balance(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show your wallet and bank (or another member's)."""
        member = member or ctx.author
        wallet, bank = await self.tx(lambda c: edb.balances(c, ctx.guild.id, member.id))
        sym = await self.symbol(ctx.guild.id)
        await ctx.send(embed=embeds.make(f"{member.display_name}'s balance", thumbnail=member.display_avatar.url, fields=[
            ("Wallet", format_money(wallet, sym), True), ("Bank", format_money(bank, sym), True), ("Total", format_money(wallet + bank, sym), True)]))

    @commands.command()
    @commands.guild_only()
    async def daily(self, ctx: commands.Context) -> None:
        """Claim your daily reward. Claim every day to build a streak bonus."""
        remaining, reward, streak = await self.tx(lambda c: edb.claim_daily(c, ctx.guild.id, ctx.author.id, time.time()))
        if remaining:
            await ctx.send(embed=embeds.error(f"Your daily reward is ready in **{fmt_duration(remaining)}**. Current streak: {streak}."))
            return
        sym = await self.symbol(ctx.guild.id)
        await ctx.send(embed=embeds.success(f"You claimed **{format_money(reward, sym)}**!\n🔥 Streak: **{streak}** day(s). Come back tomorrow to keep it going.", "Daily reward"))

    @commands.command()
    @commands.guild_only()
    async def weekly(self, ctx: commands.Context) -> None:
        """Claim your weekly reward."""
        if not await self._cooldown(ctx, "weekly"):
            return
        await self.tx(lambda c: edb.add_wallet(c, ctx.guild.id, ctx.author.id, WEEKLY_AMOUNT))
        await ctx.send(embed=embeds.success(f"You claimed **{format_money(WEEKLY_AMOUNT, await self.symbol(ctx.guild.id))}**!", "Weekly reward"))

    @commands.command()
    @commands.guild_only()
    async def work(self, ctx: commands.Context) -> None:
        """Work a shift to earn coins (once per hour)."""
        if not await self._cooldown(ctx, "work"):
            return
        laptop = await self.tx(lambda c: edb.inv_get(c, ctx.guild.id, ctx.author.id, "laptop")) > 0
        pay, job = work_payout(random, laptop)
        await self.tx(lambda c: edb.add_wallet(c, ctx.guild.id, ctx.author.id, pay))
        await ctx.send(embed=embeds.success(f"You {job} and earned **{format_money(pay, await self.symbol(ctx.guild.id))}**." + (" 💻 (+25% laptop bonus)" if laptop else ""), "Work"))

    async def _lucky(self, ctx: commands.Context) -> bool:
        return await self.tx(lambda c: edb.inv_get(c, ctx.guild.id, ctx.author.id, "lucky_charm")) > 0

    async def _maybe_break_charm(self, ctx: commands.Context, lucky: bool) -> str:
        if lucky and random.random() < 0.25:
            try:
                await self.tx(lambda c: edb.inv_remove(c, ctx.guild.id, ctx.author.id, "lucky_charm", 1))
                return "\n🍀 Your lucky charm broke."
            except EconomyError:
                return ""
        return ""

    @commands.command()
    @commands.guild_only()
    async def beg(self, ctx: commands.Context) -> None:
        """Beg for a few coins."""
        if not await self._cooldown(ctx, "beg"):
            return
        lucky = await self._lucky(ctx)
        amount, who = beg_outcome(random, lucky)
        sym = await self.symbol(ctx.guild.id)
        if amount:
            await self.tx(lambda c: edb.add_wallet(c, ctx.guild.id, ctx.author.id, amount))
            await ctx.send(embed=embeds.success(f"{who.capitalize()} gave you **{format_money(amount, sym)}**." + await self._maybe_break_charm(ctx, lucky), "Begging"))
        else:
            await ctx.send(embed=embeds.make("Begging", f"{who.capitalize()} ignored you. Better luck next time."))

    @commands.command()
    @commands.guild_only()
    async def crime(self, ctx: commands.Context) -> None:
        """Risk it all for a big payout (or a fine)."""
        if not await self._cooldown(ctx, "crime"):
            return
        lucky = await self._lucky(ctx)
        ok, amount, what = crime_outcome(random, lucky)
        sym = await self.symbol(ctx.guild.id)
        note = await self._maybe_break_charm(ctx, lucky)
        if ok:
            await self.tx(lambda c: edb.add_wallet(c, ctx.guild.id, ctx.author.id, amount))
            await ctx.send(embed=embeds.success(f"You {what} and got away with **{format_money(amount, sym)}**!{note}", "Crime"))
            return
        wallet = (await self.tx(lambda c: edb.balances(c, ctx.guild.id, ctx.author.id)))[0]
        fine = min(amount, wallet)
        if fine:
            await self.tx(lambda c: edb.add_wallet(c, ctx.guild.id, ctx.author.id, -fine))
        await ctx.send(embed=embeds.error(f"You {what} but got caught and paid a fine of **{format_money(fine, sym)}**.{note}", "Crime"))

    @commands.command()
    @commands.guild_only()
    async def rob(self, ctx: commands.Context, victim: discord.Member) -> None:
        """Try to rob another member's wallet. Risky! A padlock protects against it."""
        if victim.bot or victim.id == ctx.author.id:
            await ctx.send(embed=embeds.error("Pick another human to rob."))
            return
        mine, theirs = (await self.tx(lambda c: edb.balances(c, ctx.guild.id, ctx.author.id)))[0], (await self.tx(lambda c: edb.balances(c, ctx.guild.id, victim.id)))[0]
        if mine < 100:
            await ctx.send(embed=embeds.error("You need at least 100 coins in your wallet to risk a robbery."))
            return
        if theirs < 100:
            await ctx.send(embed=embeds.error(f"{victim.display_name} doesn't have enough in their wallet to be worth it."))
            return
        if not await self._cooldown(ctx, "rob"):
            return
        sym = await self.symbol(ctx.guild.id)

        def run(c):
            padlock = edb.inv_get(c, ctx.guild.id, victim.id, "padlock") > 0
            result, amount = rob_outcome(random, mine, theirs, padlock)
            if result == "blocked":
                edb.inv_remove(c, ctx.guild.id, victim.id, "padlock", 1)
            elif result == "success":
                edb.transfer(c, ctx.guild.id, victim.id, ctx.author.id, amount)
            else:
                edb.transfer(c, ctx.guild.id, ctx.author.id, victim.id, amount)
            return result, amount

        result, amount = await self.tx(run)
        if result == "blocked":
            await ctx.send(embed=embeds.error(f"🔒 {victim.display_name} had a padlock! It broke, and you got nothing."))
        elif result == "success":
            await ctx.send(embed=embeds.success(f"You robbed **{format_money(amount, sym)}** from {victim.mention}!", "Robbery"))
        else:
            await ctx.send(embed=embeds.error(f"You got caught and paid {victim.mention} **{format_money(amount, sym)}** as a fine.", "Robbery"))

    @commands.command(aliases=["dep"])
    @commands.guild_only()
    async def deposit(self, ctx: commands.Context, amount: str) -> None:
        """Move coins from your wallet to your bank (safe from robbers)."""
        wallet = (await self.tx(lambda c: edb.balances(c, ctx.guild.id, ctx.author.id)))[0]
        value = parse_amount(amount, wallet)
        await self.tx(lambda c: edb.deposit(c, ctx.guild.id, ctx.author.id, value))
        await ctx.send(embed=embeds.success(f"Deposited **{format_money(value, await self.symbol(ctx.guild.id))}** into your bank."))

    @commands.command(aliases=["with"])
    @commands.guild_only()
    async def withdraw(self, ctx: commands.Context, amount: str) -> None:
        """Move coins from your bank to your wallet."""
        bank = (await self.tx(lambda c: edb.balances(c, ctx.guild.id, ctx.author.id)))[1]
        value = parse_amount(amount, bank)
        await self.tx(lambda c: edb.withdraw(c, ctx.guild.id, ctx.author.id, value))
        await ctx.send(embed=embeds.success(f"Withdrew **{format_money(value, await self.symbol(ctx.guild.id))}** to your wallet."))

    @commands.command(aliases=["give", "send"])
    @commands.guild_only()
    async def pay(self, ctx: commands.Context, member: discord.Member, amount: str) -> None:
        """Send coins from your wallet to another member."""
        if member.bot:
            await ctx.send(embed=embeds.error("Bots can't hold coins."))
            return
        wallet = (await self.tx(lambda c: edb.balances(c, ctx.guild.id, ctx.author.id)))[0]
        value = parse_amount(amount, wallet)
        await self.tx(lambda c: edb.transfer(c, ctx.guild.id, ctx.author.id, member.id, value))
        await ctx.send(embed=embeds.success(f"Sent **{format_money(value, await self.symbol(ctx.guild.id))}** to {member.mention}."))

    @commands.command(aliases=["rich", "baltop"])
    @commands.guild_only()
    async def richest(self, ctx: commands.Context) -> None:
        """Show the richest members of this server."""
        rows = await self.bot.db.fetchall("SELECT user_id, wallet + bank AS total FROM economy WHERE guild_id=? ORDER BY total DESC LIMIT 10", (ctx.guild.id,))
        sym = await self.symbol(ctx.guild.id)
        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        text = "\n".join(f"{medals.get(i, f'**{i}.**')} <@{r['user_id']}> • {format_money(r['total'], sym)}" for i, r in enumerate(rows, 1))
        await ctx.send(embed=embeds.make(f"{e('crown')} Richest members", text or "Nobody has any coins yet. Try `daily`!"))

    @commands.command()
    @commands.guild_only()
    async def networth(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show your total wealth including the sell value of your items."""
        member = member or ctx.author
        wallet, bank = await self.tx(lambda c: edb.balances(c, ctx.guild.id, member.id))
        inv = await self.tx(lambda c: edb.inv_all(c, ctx.guild.id, member.id))
        items = sum(ITEMS[k].sell * q for k, q in inv.items() if k in ITEMS)
        sym = await self.symbol(ctx.guild.id)
        await ctx.send(embed=embeds.make(f"{member.display_name}'s net worth", fields=[
            ("Wallet + bank", format_money(wallet + bank, sym), True), ("Items", format_money(items, sym), True), ("Total", format_money(wallet + bank + items, sym), True)]))

    @commands.command(aliases=["cds"])
    @commands.guild_only()
    async def cooldowns(self, ctx: commands.Context) -> None:
        """See which economy commands are on cooldown for you."""
        rows = await self.bot.db.fetchall("SELECT key, until FROM cooldowns WHERE guild_id=? AND user_id=? AND until>?", (ctx.guild.id, ctx.author.id, time.time()))
        lines = [f"`{r['key']}`: {fmt_duration(int(r['until'] - time.time()) + 1)}" for r in rows]
        await ctx.send(embed=embeds.make("Cooldowns", "\n".join(lines) or "Nothing on cooldown. You're free to go!"))

    # ---- shop and items
    @commands.command(aliases=["store"])
    @commands.guild_only()
    async def shop(self, ctx: commands.Context) -> None:
        """Browse items you can buy."""
        sym = await self.symbol(ctx.guild.id)
        lines = [f"{i.emoji} **{i.name}**: {format_money(i.price, sym)}\n{i.description}" for i in ITEMS.values() if i.price]
        await ctx.send(embed=embeds.make("🛒 Shop", "\n\n".join(lines) + f"\n\nBuy with `{ctx.clean_prefix}buy <item> [amount]`."))

    @commands.command()
    @commands.guild_only()
    async def buy(self, ctx: commands.Context, item: str, quantity: int = 1) -> None:
        """Buy an item from the shop: buy <item> [amount]"""
        found = resolve_item(item)
        if found is None or not found.price:
            await ctx.send(embed=embeds.error(f"There's no shop item called `{item[:30]}`. See `{ctx.clean_prefix}shop`."))
            return
        if not 1 <= quantity <= 100:
            await ctx.send(embed=embeds.error("You can buy 1 to 100 at a time."))
            return
        await self.tx(lambda c: edb.buy(c, ctx.guild.id, ctx.author.id, found.key, found.price, quantity))
        await ctx.send(embed=embeds.success(f"Bought {quantity}× {found.emoji} **{found.name}** for **{format_money(found.price * quantity, await self.symbol(ctx.guild.id))}**."))

    @commands.command()
    @commands.guild_only()
    async def sell(self, ctx: commands.Context, item: str, quantity: str = "1") -> None:
        """Sell an item for coins: sell <item> [amount|all]"""
        found = resolve_item(item)
        if found is None:
            await ctx.send(embed=embeds.error(f"I don't know an item called `{item[:30]}`."))
            return
        have = await self.tx(lambda c: edb.inv_get(c, ctx.guild.id, ctx.author.id, found.key))
        qty = have if quantity.lower() == "all" else parse_amount(quantity, have)
        if qty > have or qty < 1:
            await ctx.send(embed=embeds.error(f"You only have {have}× {found.name}."))
            return
        gained = await self.tx(lambda c: edb.sell(c, ctx.guild.id, ctx.author.id, found.key, found.sell, qty))
        await ctx.send(embed=embeds.success(f"Sold {qty}× {found.emoji} **{found.name}** for **{format_money(gained, await self.symbol(ctx.guild.id))}**."))

    @commands.command(name="sellall")
    @commands.guild_only()
    async def sellall(self, ctx: commands.Context) -> None:
        """Sell all loot (fish, game and ore) but keep your tools."""
        def run(c):
            total, count = 0, 0
            for key, qty in edb.inv_all(c, ctx.guild.id, ctx.author.id).items():
                item = ITEMS.get(key)
                if item and item.price is None:
                    total += edb.sell(c, ctx.guild.id, ctx.author.id, key, item.sell, qty)
                    count += qty
            return total, count
        total, count = await self.tx(run)
        if not count:
            await ctx.send(embed=embeds.error("You have no loot to sell. Try `fish`, `hunt` or `mine`."))
            return
        await ctx.send(embed=embeds.success(f"Sold {count} item(s) for **{format_money(total, await self.symbol(ctx.guild.id))}**."))

    @commands.command(aliases=["inv", "bag"])
    @commands.guild_only()
    async def inventory(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show your inventory (or another member's)."""
        member = member or ctx.author
        inv = await self.tx(lambda c: edb.inv_all(c, ctx.guild.id, member.id))
        lines = [f"{ITEMS[k].emoji} **{ITEMS[k].name}** × {q}" for k, q in inv.items() if k in ITEMS]
        await ctx.send(embed=embeds.make(f"{member.display_name}'s inventory", "\n".join(lines) or "Empty. Visit the `shop`!", thumbnail=member.display_avatar.url))

    @commands.command(aliases=["item"])
    @commands.guild_only()
    async def iteminfo(self, ctx: commands.Context, *, item: str) -> None:
        """Show details about an item."""
        found = resolve_item(item)
        if found is None:
            await ctx.send(embed=embeds.error(f"I don't know an item called `{item[:30]}`."))
            return
        sym = await self.symbol(ctx.guild.id)
        await ctx.send(embed=embeds.make(f"{found.emoji} {found.name}", found.description, fields=[
            ("Buy price", format_money(found.price, sym) if found.price else "Not for sale", True), ("Sell price", format_money(found.sell, sym), True)]))

    async def _gather(self, ctx: commands.Context, activity: str, verb: str) -> None:
        tool = ITEMS[LOOT[activity][0]]
        if await self.tx(lambda c: edb.inv_get(c, ctx.guild.id, ctx.author.id, tool.key)) < 1:
            await ctx.send(embed=embeds.error(f"You need a {tool.emoji} **{tool.name}** to {activity}. Buy one with `{ctx.clean_prefix}buy {tool.key}`."))
            return
        if not await self._cooldown(ctx, activity):
            return
        item = loot_roll(random, activity)
        await self.tx(lambda c: edb.inv_add(c, ctx.guild.id, ctx.author.id, item.key, 1))
        await ctx.send(embed=embeds.success(f"You {verb} {item.emoji} **{item.name}** (worth {format_money(item.sell, await self.symbol(ctx.guild.id))})."))

    @commands.command()
    @commands.guild_only()
    async def fish(self, ctx: commands.Context) -> None:
        """Go fishing (needs a fishing rod)."""
        await self._gather(ctx, "fish", "caught")

    @commands.command()
    @commands.guild_only()
    async def hunt(self, ctx: commands.Context) -> None:
        """Go hunting (needs a hunting bow)."""
        await self._gather(ctx, "hunt", "hunted")

    @commands.command()
    @commands.guild_only()
    async def mine(self, ctx: commands.Context) -> None:
        """Go mining (needs a pickaxe)."""
        await self._gather(ctx, "mine", "mined")

    # ---- gambling
    @commands.command()
    @commands.guild_only()
    async def slots(self, ctx: commands.Context, bet: str) -> None:
        """Spin the slot machine: slots <amount|all|half|25%>"""
        value = await self._bet(ctx, bet)
        if not await self._cooldown(ctx, "slots"):
            return
        reels, mult = slots_spin(random)
        net = value * mult - value
        await self.tx(lambda c: edb.add_wallet(c, ctx.guild.id, ctx.author.id, net))
        sym = await self.symbol(ctx.guild.id)
        message = await ctx.send(embed=embeds.make("🎰 Slots", f"| 🎰 | 🎰 | 🎰 |\n\n{e('loading_spin')} Spinning..."))
        await asyncio.sleep(1.2)
        result = (f"🎉 **JACKPOT x{mult}!** You won **{format_money(net, sym)}**." if mult >= 5 else f"You won **{format_money(net, sym)}**!" if mult > 1
                  else "🤝 Two of a kind, you get your bet back." if mult == 1 else f"💀 You lost **{format_money(value, sym)}**.")
        await message.edit(embed=embeds.make("🎰 Slots", f"| {' | '.join(reels)} |\n\n{result}", color=config.COLOR_OK if mult > 1 else config.COLOR_WARN if mult == 1 else config.COLOR_ERR))

    @commands.command()
    @commands.guild_only()
    async def gamble(self, ctx: commands.Context, bet: str) -> None:
        """Roll the dice: 45% chance to double your bet."""
        value = await self._bet(ctx, bet)
        if not await self._cooldown(ctx, "gamble"):
            return
        won = random.random() < 0.45
        await self.tx(lambda c: edb.add_wallet(c, ctx.guild.id, ctx.author.id, value if won else -value))
        sym = await self.symbol(ctx.guild.id)
        await ctx.send(embed=embeds.make("🎲 Gamble", f"{'🎉 You won' if won else '💀 You lost'} **{format_money(value, sym)}**.", color=config.COLOR_OK if won else config.COLOR_ERR))

    @commands.command(name="coinbet", aliases=["cbet"])
    @commands.guild_only()
    async def coinbet(self, ctx: commands.Context, bet: str, side: str) -> None:
        """Bet on a coin flip: coinbet <amount> <heads|tails>"""
        side = side.lower()
        if side not in ("heads", "tails"):
            await ctx.send(embed=embeds.error("Pick `heads` or `tails`."))
            return
        value = await self._bet(ctx, bet)
        if not await self._cooldown(ctx, "coinflip"):
            return
        landed = random.choice(["heads", "tails"])
        won = landed == side
        await self.tx(lambda c: edb.add_wallet(c, ctx.guild.id, ctx.author.id, value if won else -value))
        sym = await self.symbol(ctx.guild.id)
        await ctx.send(embed=embeds.make("🪙 Coin flip", f"It landed on **{landed}**.\n{'🎉 You won' if won else '💀 You lost'} **{format_money(value, sym)}**.", color=config.COLOR_OK if won else config.COLOR_ERR))

    @commands.command()
    @commands.guild_only()
    async def roulette(self, ctx: commands.Context, bet: str, choice: str) -> None:
        """European roulette: roulette <amount> <red|black|green|0-36>"""
        roulette_payout(choice, 0, "green")  # validates the choice (raises EconomyError)
        value = await self._bet(ctx, bet)
        if not await self._cooldown(ctx, "roulette"):
            return
        number, color = roulette_spin(random)
        mult = roulette_payout(choice, number, color)
        net = value * mult - value
        await self.tx(lambda c: edb.add_wallet(c, ctx.guild.id, ctx.author.id, net))
        sym = await self.symbol(ctx.guild.id)
        dot = {"red": "🔴", "black": "⚫", "green": "🟢"}[color]
        await ctx.send(embed=embeds.make("🎡 Roulette", f"The ball landed on {dot} **{number}**.\n" + (f"🎉 You won **{format_money(net, sym)}**!" if mult else f"💀 You lost **{format_money(value, sym)}**."),
                                         color=config.COLOR_OK if mult else config.COLOR_ERR))

    @commands.command(aliases=["bj"])
    @commands.guild_only()
    @commands.max_concurrency(1, commands.BucketType.user)
    async def blackjack(self, ctx: commands.Context, bet: str) -> None:
        """Play blackjack against the dealer: blackjack <amount|all|half>"""
        value = await self._bet(ctx, bet)
        await self.tx(lambda c: edb.add_wallet(c, ctx.guild.id, ctx.author.id, -value))
        view = BlackjackView(self, ctx, value, await self.symbol(ctx.guild.id))
        if is_blackjack(view.player):
            view.message = await ctx.send(embed=view.table(False, "Natural blackjack!"), view=view)
            await view.finish(None)
            return
        view.message = await ctx.send(embed=view.table(False, "Hit or stand?"), view=view)

    # ---- admin
    async def _admin_change(self, ctx: commands.Context, member: discord.Member, amount: str, mode: str) -> None:
        value = parse_amount(amount, 0) if amount.lower() not in ("all", "half") else 0
        if mode == "add":
            await self.tx(lambda c: edb.add_wallet(c, ctx.guild.id, member.id, value))
        elif mode == "remove":
            await self.tx(lambda c: edb.add_wallet(c, ctx.guild.id, member.id, -value))
        else:
            def run(c):
                edb.ensure(c, ctx.guild.id, member.id)
                c.execute("UPDATE economy SET wallet=? WHERE guild_id=? AND user_id=?", (value, ctx.guild.id, member.id))
            await self.tx(run)
        await ctx.send(embed=embeds.success(f"{mode.title()}: **{format_money(value, await self.symbol(ctx.guild.id))}** for {member.mention}."))

    @commands.command()
    @commands.guild_only()
    @manage_guild
    async def addmoney(self, ctx: commands.Context, member: discord.Member, amount: str) -> None:
        """Give a member coins out of thin air (admin)."""
        await self._admin_change(ctx, member, amount, "add")

    @commands.command()
    @commands.guild_only()
    @manage_guild
    async def removemoney(self, ctx: commands.Context, member: discord.Member, amount: str) -> None:
        """Take coins from a member's wallet (admin)."""
        await self._admin_change(ctx, member, amount, "remove")

    @commands.command()
    @commands.guild_only()
    @manage_guild
    async def setmoney(self, ctx: commands.Context, member: discord.Member, amount: str) -> None:
        """Set a member's wallet to an exact amount (admin)."""
        await self._admin_change(ctx, member, amount, "set")

    @commands.command()
    @commands.guild_only()
    @manage_guild
    async def resetmoney(self, ctx: commands.Context, member: discord.Member) -> None:
        """Wipe a member's coins, items and cooldowns (admin)."""
        def run(c):
            for table in ("economy", "inventory", "cooldowns"):
                c.execute(f"DELETE FROM {table} WHERE guild_id=? AND user_id=?", (ctx.guild.id, member.id))
        await self.tx(run)
        await ctx.send(embed=embeds.success(f"Reset the economy data of {member.mention}."))

    @commands.command()
    @commands.guild_only()
    @manage_guild
    async def currency(self, ctx: commands.Context, symbol: str) -> None:
        """Change the currency symbol shown for coins (admin)."""
        if len(symbol) > 8:
            await ctx.send(embed=embeds.error("The symbol can be at most 8 characters."))
            return
        await self.bot.db.update_config(ctx.guild.id, "economy", {"symbol": DEFAULT_SYMBOL}, symbol=symbol)
        await ctx.send(embed=embeds.success(f"Currency symbol set to {symbol}"))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Economy(bot))
