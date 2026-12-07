from __future__ import annotations

import asyncio
import random
import time
from typing import List, Optional

import discord
from discord.ext import commands

from .. import config, embeds, fun_data
from ..games_logic import (HANGMAN_STAGES, RPS_BEATS, Connect4, hangman_mask, math_question, minesweeper,
                           render_minesweeper, rps_result, scramble_word, ttt_winner)

RPS_EMOJI = {"rock": "🪨", "paper": "📄", "scissors": "✂️"}


class GameView(discord.ui.View):
    """Base view: remembers its message and greys everything out on timeout."""

    def __init__(self, timeout: float = 120) -> None:
        super().__init__(timeout=timeout)
        self.message: Optional[discord.Message] = None

    def disable_all(self) -> None:
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]

    async def on_timeout(self) -> None:
        self.disable_all()
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


# ---- rock paper scissors -----------------------------------------------------
class RpsView(GameView):
    def __init__(self, author: discord.abc.User) -> None:
        super().__init__(60)
        self.author = author
        for name, emoji in RPS_EMOJI.items():
            button = discord.ui.Button(label=name.title(), emoji=emoji, style=discord.ButtonStyle.secondary)
            button.callback = self._make(name)
            self.add_item(button)

    def _make(self, choice: str):
        async def callback(interaction: discord.Interaction) -> None:
            result = rps_result(choice, bot_choice := random.choice(list(RPS_BEATS)))
            text = "🎉 You win!" if result == 1 else "💀 I win!" if result == -1 else "🤝 It's a tie."
            self.disable_all()
            self.stop()
            await interaction.response.edit_message(embed=embeds.make("Rock Paper Scissors", f"You: {RPS_EMOJI[choice]} **{choice}**\nMe: {RPS_EMOJI[bot_choice]} **{bot_choice}**\n\n{text}"), view=self)
        return callback

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message(embed=embeds.error("This game belongs to someone else."), ephemeral=True)
            return False
        return True


# ---- tic-tac-toe -------------------------------------------------------------
class TicTacToeView(GameView):
    def __init__(self, x: discord.Member, o: discord.Member) -> None:
        super().__init__(180)
        self.players = {"X": x, "O": o}
        self.turn = "X"
        self.board = [""] * 9
        for i in range(9):
            button = discord.ui.Button(label="\u200b", style=discord.ButtonStyle.secondary, row=i // 3)
            button.callback = self._make(i)
            self.add_item(button)

    def header(self) -> str:
        return f"❌ {self.players['X'].mention} vs ⭕ {self.players['O'].mention}"

    def _make(self, index: int):
        async def callback(interaction: discord.Interaction) -> None:
            if interaction.user.id != self.players[self.turn].id:
                await interaction.response.send_message(embed=embeds.error("It's not your turn."), ephemeral=True)
                return
            self.board[index] = self.turn
            button = self.children[index]
            button.label, button.disabled = ("X" if self.turn == "X" else "O"), True  # type: ignore[attr-defined]
            button.style = discord.ButtonStyle.danger if self.turn == "X" else discord.ButtonStyle.primary  # type: ignore[attr-defined]
            result = ttt_winner(self.board)
            if result is None:
                self.turn = "O" if self.turn == "X" else "X"
                await interaction.response.edit_message(embed=embeds.make("Tic-Tac-Toe", f"{self.header()}\n\nTurn: {self.players[self.turn].mention}"), view=self)
                return
            self.disable_all()
            self.stop()
            text = "It's a draw! 🤝" if result == "draw" else f"🏆 {self.players[result].mention} wins!"
            await interaction.response.edit_message(embed=embeds.make("Tic-Tac-Toe", f"{self.header()}\n\n{text}"), view=self)
        return callback

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id not in (p.id for p in self.players.values()):
            await interaction.response.send_message(embed=embeds.error("You're not playing this game."), ephemeral=True)
            return False
        return True


# ---- connect four ------------------------------------------------------------
class Connect4View(GameView):
    def __init__(self, red: discord.Member, yellow: discord.Member) -> None:
        super().__init__(300)
        self.players = {1: red, 2: yellow}
        self.turn = 1
        self.game = Connect4()
        for col in range(7):
            button = discord.ui.Button(label=str(col + 1), style=discord.ButtonStyle.secondary, row=col // 5)
            button.callback = self._make(col)
            self.add_item(button)

    def description(self, footer: str) -> str:
        return f"🔴 {self.players[1].mention} vs 🟡 {self.players[2].mention}\n\n{self.game.render()}\n\n{footer}"

    def _make(self, col: int):
        async def callback(interaction: discord.Interaction) -> None:
            if interaction.user.id != self.players[self.turn].id:
                await interaction.response.send_message(embed=embeds.error("It's not your turn."), ephemeral=True)
                return
            row = self.game.drop(col, self.turn)
            if row is None:
                await interaction.response.send_message(embed=embeds.error("That column is full."), ephemeral=True)
                return
            if self.game.grid[0][col] != 0:
                self.children[col].disabled = True  # type: ignore[attr-defined]
            winner = self.game.winner()
            if winner or self.game.full():
                self.disable_all()
                self.stop()
                footer = f"🏆 {self.players[winner].mention} wins!" if winner else "It's a draw! 🤝"
            else:
                self.turn = 2 if self.turn == 1 else 1
                footer = f"Turn: {'🔴' if self.turn == 1 else '🟡'} {self.players[self.turn].mention}"
            await interaction.response.edit_message(embed=embeds.make("Connect Four", self.description(footer)), view=self)
        return callback

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id not in (p.id for p in self.players.values()):
            await interaction.response.send_message(embed=embeds.error("You're not playing this game."), ephemeral=True)
            return False
        return True


# ---- trivia ------------------------------------------------------------------
class TriviaView(GameView):
    def __init__(self, question: str, options: List[str], answer: int) -> None:
        super().__init__(25)
        self.question, self.options, self.answer = question, options, answer
        self.wrong: set = set()
        self.winner: Optional[discord.abc.User] = None
        for i, text in enumerate(options):
            button = discord.ui.Button(label=f"{'ABCD'[i]}. {text}"[:80], style=discord.ButtonStyle.secondary, row=i // 2)
            button.callback = self._make(i)
            self.add_item(button)

    def _make(self, index: int):
        async def callback(interaction: discord.Interaction) -> None:
            if interaction.user.id in self.wrong:
                await interaction.response.send_message(embed=embeds.error("You already answered wrong. Wait for the next question!"), ephemeral=True)
                return
            if index != self.answer:
                self.wrong.add(interaction.user.id)
                await interaction.response.send_message(embed=embeds.error("Wrong answer, you're out of this round."), ephemeral=True)
                return
            self.winner = interaction.user
            self.disable_all()
            self.children[self.answer].style = discord.ButtonStyle.success  # type: ignore[attr-defined]
            self.stop()
            await interaction.response.edit_message(embed=embeds.make("Trivia", f"{self.question}\n\n🏆 {interaction.user.mention} got it: **{self.options[self.answer]}**", color=config.COLOR_OK), view=self)
        return callback

    async def on_timeout(self) -> None:
        self.disable_all()
        self.children[self.answer].style = discord.ButtonStyle.success  # type: ignore[attr-defined]
        if self.message is not None and self.winner is None:
            try:
                await self.message.edit(embed=embeds.make("Trivia", f"{self.question}\n\n⏰ Time's up! The answer was **{self.options[self.answer]}**.", color=config.COLOR_WARN), view=self)
            except discord.HTTPException:
                pass


# ---- high / low --------------------------------------------------------------
class HighLowView(GameView):
    def __init__(self, author: discord.abc.User) -> None:
        super().__init__(90)
        self.author, self.number, self.streak = author, random.randint(1, 100), 0

    def embed(self, note: str = "") -> discord.Embed:
        return embeds.make("Higher or Lower", f"The number is **{self.number}**. Will the next one (1-100) be higher or lower?\nStreak: **{self.streak}**\n{note}")

    async def _guess(self, interaction: discord.Interaction, higher: bool) -> None:
        nxt = random.randint(1, 100)
        if nxt == self.number:
            await interaction.response.edit_message(embed=self.embed(f"It was **{nxt}** again, same number! Pick again."), view=self)
            return
        if (nxt > self.number) == higher:
            self.streak, self.number = self.streak + 1, nxt
            await interaction.response.edit_message(embed=self.embed(f"✅ Correct, it was **{nxt}**."), view=self)
            return
        self.disable_all()
        self.stop()
        await interaction.response.edit_message(embed=embeds.make("Higher or Lower", f"💀 It was **{nxt}**. Game over!\nFinal streak: **{self.streak}**", color=config.COLOR_ERR), view=self)

    @discord.ui.button(label="Higher", emoji="⬆️", style=discord.ButtonStyle.success)
    async def higher(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._guess(interaction, True)

    @discord.ui.button(label="Lower", emoji="⬇️", style=discord.ButtonStyle.danger)
    async def lower(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._guess(interaction, False)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message(embed=embeds.error("This game belongs to someone else."), ephemeral=True)
            return False
        return True


# ---- reaction time -----------------------------------------------------------
class ReactionView(GameView):
    def __init__(self) -> None:
        super().__init__(15)
        self.started: Optional[float] = None
        self.done = False
        button = discord.ui.Button(label="Wait...", style=discord.ButtonStyle.secondary, disabled=True)
        button.callback = self._click
        self.button = button
        self.add_item(button)

    async def _click(self, interaction: discord.Interaction) -> None:
        if self.done or self.started is None:
            return
        self.done = True
        ms = int((time.monotonic() - self.started) * 1000)
        self.disable_all()
        self.stop()
        await interaction.response.edit_message(embed=embeds.make("Reaction time", f"⚡ {interaction.user.mention} clicked first in **{ms} ms**!", color=config.COLOR_OK), view=self)


class Games(commands.Cog):
    category = "games"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.command()
    async def rps(self, ctx: commands.Context, choice: Optional[str] = None) -> None:
        """Play rock paper scissors against me: rps [rock|paper|scissors]"""
        if choice is None:
            view = RpsView(ctx.author)
            view.message = await ctx.send(embed=embeds.make("Rock Paper Scissors", "Pick your move!"), view=view)
            return
        choice = choice.lower()
        if choice not in RPS_BEATS:
            await ctx.send(embed=embeds.error("Choose `rock`, `paper` or `scissors`."))
            return
        mine = random.choice(list(RPS_BEATS))
        result = rps_result(choice, mine)
        text = "🎉 You win!" if result == 1 else "💀 I win!" if result == -1 else "🤝 It's a tie."
        await ctx.send(embed=embeds.make("Rock Paper Scissors", f"You: {RPS_EMOJI[choice]} **{choice}**\nMe: {RPS_EMOJI[mine]} **{mine}**\n\n{text}"))

    @commands.command(aliases=["ttt"])
    @commands.guild_only()
    async def tictactoe(self, ctx: commands.Context, opponent: discord.Member) -> None:
        """Challenge a member to tic-tac-toe."""
        if opponent.bot or opponent.id == ctx.author.id:
            await ctx.send(embed=embeds.error("Pick another human to play against."))
            return
        view = TicTacToeView(ctx.author, opponent)
        view.message = await ctx.send(embed=embeds.make("Tic-Tac-Toe", f"{view.header()}\n\nTurn: {ctx.author.mention}"), view=view)

    @commands.command(aliases=["c4"])
    @commands.guild_only()
    async def connect4(self, ctx: commands.Context, opponent: discord.Member) -> None:
        """Challenge a member to Connect Four."""
        if opponent.bot or opponent.id == ctx.author.id:
            await ctx.send(embed=embeds.error("Pick another human to play against."))
            return
        view = Connect4View(ctx.author, opponent)
        view.message = await ctx.send(embed=embeds.make("Connect Four", view.description(f"Turn: 🔴 {ctx.author.mention}")), view=view)

    @commands.command()
    @commands.guild_only()
    @commands.max_concurrency(1, commands.BucketType.channel)
    async def hangman(self, ctx: commands.Context) -> None:
        """Play hangman. Type single letters (or the whole word) in the channel."""
        word = random.choice(fun_data.WORDS)
        guessed: set = set()
        wrong = 0

        def board(note: str = "") -> discord.Embed:
            return embeds.make("Hangman", f"{HANGMAN_STAGES[wrong]}\n`{hangman_mask(word, guessed)}`\n\nWrong letters: {' '.join(sorted(g for g in guessed if g not in word)) or 'none'}\n{note}\n"
                                          f"*{ctx.author.display_name}: type a letter or the whole word. 60 seconds per guess.*")

        message = await ctx.send(embed=board())
        while wrong < 6:
            try:
                reply = await self.bot.wait_for("message", timeout=60, check=lambda m: m.author.id == ctx.author.id and m.channel.id == ctx.channel.id and m.content.isalpha())
            except asyncio.TimeoutError:
                await message.edit(embed=embeds.make("Hangman", f"⏰ Time's up! The word was **{word}**.", color=config.COLOR_WARN))
                return
            guess = reply.content.lower()
            try:
                await reply.delete()
            except discord.HTTPException:
                pass
            if len(guess) > 1:
                if guess == word:
                    await message.edit(embed=embeds.make("Hangman", f"🎉 You solved it: **{word}**!", color=config.COLOR_OK))
                    return
                wrong += 1
            elif guess in guessed:
                await message.edit(embed=board(f"You already tried `{guess}`."))
                continue
            else:
                guessed.add(guess)
                if guess not in word:
                    wrong += 1
            if all(c in guessed for c in word):
                await message.edit(embed=embeds.make("Hangman", f"🎉 You solved it: **{word}**!", color=config.COLOR_OK))
                return
            await message.edit(embed=board())
        await message.edit(embed=embeds.make("Hangman", f"{HANGMAN_STAGES[6]}\n💀 You lost! The word was **{word}**.", color=config.COLOR_ERR))

    @commands.command()
    async def trivia(self, ctx: commands.Context) -> None:
        """Answer a trivia question. The first correct answer wins."""
        question, options, answer = random.choice(fun_data.TRIVIA)
        shuffled = list(enumerate(options))
        random.shuffle(shuffled)
        new_options = [text for _, text in shuffled]
        new_answer = next(i for i, (orig, _) in enumerate(shuffled) if orig == answer)
        view = TriviaView(question, new_options, new_answer)
        view.message = await ctx.send(embed=embeds.make("Trivia", f"{question}\n\nYou have 25 seconds."), view=view)

    @commands.command()
    @commands.max_concurrency(1, commands.BucketType.channel)
    async def mathquiz(self, ctx: commands.Context) -> None:
        """Solve a quick maths question. The first correct number wins."""
        question, answer = math_question(random)
        await ctx.send(embed=embeds.make("Math quiz", f"What is **{question}**?\nFirst correct answer in 15 seconds wins."))

        def check(m: discord.Message) -> bool:
            return m.channel.id == ctx.channel.id and not m.author.bot and m.content.strip().lstrip("-").isdigit() and int(m.content) == answer

        try:
            winner = await self.bot.wait_for("message", timeout=15, check=check)
        except asyncio.TimeoutError:
            await ctx.send(embed=embeds.make("Math quiz", f"⏰ Time's up! The answer was **{answer}**.", color=config.COLOR_WARN))
            return
        await ctx.send(embed=embeds.make("Math quiz", f"🏆 {winner.author.mention} got it: **{answer}**!", color=config.COLOR_OK))

    @commands.command()
    @commands.max_concurrency(1, commands.BucketType.channel)
    async def scramble(self, ctx: commands.Context) -> None:
        """Unscramble the word. The first correct answer wins."""
        word = random.choice(fun_data.WORDS)
        await ctx.send(embed=embeds.make("Word scramble", f"Unscramble this word: **`{scramble_word(word, random)}`**\nFirst correct answer in 25 seconds wins."))
        try:
            winner = await self.bot.wait_for("message", timeout=25, check=lambda m: m.channel.id == ctx.channel.id and not m.author.bot and m.content.strip().lower() == word)
        except asyncio.TimeoutError:
            await ctx.send(embed=embeds.make("Word scramble", f"⏰ Time's up! The word was **{word}**.", color=config.COLOR_WARN))
            return
        await ctx.send(embed=embeds.make("Word scramble", f"🏆 {winner.author.mention} got it: **{word}**!", color=config.COLOR_OK))

    @commands.command(aliases=["mines"])
    async def minesweeper(self, ctx: commands.Context, size: int = 8, mines: int = 10) -> None:
        """Play minesweeper with spoiler tiles: minesweeper [size 2-10] [mines]"""
        try:
            grid = minesweeper(size, size, mines, random)
        except ValueError as exc:
            await ctx.send(embed=embeds.error(str(exc)))
            return
        await ctx.send(embed=embeds.make("Minesweeper", f"Click the tiles to reveal them. {mines} mines hidden.\n\n{render_minesweeper(grid)}"))

    @commands.command(aliases=["hl"])
    async def highlow(self, ctx: commands.Context) -> None:
        """Guess whether the next number is higher or lower."""
        view = HighLowView(ctx.author)
        view.message = await ctx.send(embed=view.embed(), view=view)

    @commands.command()
    @commands.max_concurrency(1, commands.BucketType.user)
    async def guess(self, ctx: commands.Context, maximum: int = 100) -> None:
        """Guess my number in 7 tries: guess [maximum 10-1000]"""
        if not 10 <= maximum <= 1000:
            await ctx.send(embed=embeds.error("The maximum must be between 10 and 1000."))
            return
        number = random.randint(1, maximum)
        await ctx.send(embed=embeds.make("Guess the number", f"I'm thinking of a number from 1 to **{maximum}**. You have **7** tries. Type your guesses in the chat."))
        for tries_left in range(7, 0, -1):
            try:
                reply = await self.bot.wait_for("message", timeout=45, check=lambda m: m.author.id == ctx.author.id and m.channel.id == ctx.channel.id and m.content.strip().isdigit())
            except asyncio.TimeoutError:
                await ctx.send(embed=embeds.make("Guess the number", f"⏰ Too slow! It was **{number}**.", color=config.COLOR_WARN))
                return
            value = int(reply.content)
            if value == number:
                await ctx.send(embed=embeds.make("Guess the number", f"🎉 Correct, it was **{number}**! Solved with {tries_left - 1} tries to spare.", color=config.COLOR_OK))
                return
            hint = "higher ⬆️" if value < number else "lower ⬇️"
            await ctx.send(embed=embeds.make("Guess the number", f"Go {hint}. {tries_left - 1} tries left."))
        await ctx.send(embed=embeds.make("Guess the number", f"💀 Out of tries! It was **{number}**.", color=config.COLOR_ERR))

    @commands.command()
    @commands.max_concurrency(1, commands.BucketType.channel)
    async def reaction(self, ctx: commands.Context) -> None:
        """Reaction test: the first person to click the button when it turns green wins."""
        view = ReactionView()
        view.message = await ctx.send(embed=embeds.make("Reaction time", "Get ready... click the button as soon as it turns green!"), view=view)
        await asyncio.sleep(random.uniform(2, 6))
        view.button.label, view.button.style, view.button.disabled = "CLICK!", discord.ButtonStyle.success, False
        view.started = time.monotonic()
        try:
            await view.message.edit(view=view)
        except discord.HTTPException:
            view.stop()

    @commands.command()
    @commands.guild_only()
    async def duel(self, ctx: commands.Context, opponent: discord.Member) -> None:
        """Roll a d100 duel against another member."""
        if opponent.bot or opponent.id == ctx.author.id:
            await ctx.send(embed=embeds.error("Pick another human to duel."))
            return
        a, b = random.randint(1, 100), random.randint(1, 100)
        while a == b:
            b = random.randint(1, 100)
        winner = ctx.author if a > b else opponent
        await ctx.send(embed=embeds.make("⚔️ Duel", f"{ctx.author.mention} rolled **{a}**\n{opponent.mention} rolled **{b}**\n\n🏆 {winner.mention} wins!"))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Games(bot))
