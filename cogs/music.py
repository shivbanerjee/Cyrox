from __future__ import annotations

import asyncio
import logging
import shutil
import time
from dataclasses import dataclass, field
from typing import Dict, Optional

import discord
from discord.ext import commands, tasks

from .. import embeds
from ..music_queue import LOOP_MODES, MusicQueue, Track, fmt_length
from ..utils import clamp

try:
    import yt_dlp
except ImportError:  # reported to the user when they try to play
    yt_dlp = None

log = logging.getLogger("cyrox.music")
MAX_DURATION = 3 * 3600
IDLE_SECONDS = 300
ALONE_SECONDS = 120
YDL_OPTS = {
    "format": "bestaudio/best", "noplaylist": True, "quiet": True, "no_warnings": True,
    "default_search": "ytsearch", "skip_download": True, "socket_timeout": 15,
}
FFMPEG_BEFORE = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
FILTERS = {
    "bassboost": "bass=g=10",
    "treble": "treble=g=8",
    "nightcore": "aresample=48000,asetrate=48000*1.25,aresample=48000",
    "slowed": "aresample=48000,asetrate=48000*0.85,aresample=48000",
    "eightd": "apulsator=hz=0.08",
}
MAX_PLAYLISTS, MAX_PLAYLIST_TRACKS = 10, 100


def ffmpeg_options(audio_filter: str) -> dict:
    options = "-vn" + (f' -af "{audio_filter}"' if audio_filter else "")
    return {"before_options": FFMPEG_BEFORE, "options": options}


def extract(query: str) -> Optional[dict]:
    """Blocking yt-dlp lookup; run it in a thread."""
    with yt_dlp.YoutubeDL(YDL_OPTS) as ydl:
        info = ydl.extract_info(query, download=False)
    if info and info.get("entries"):
        entries = [e for e in info["entries"] if e]
        info = entries[0] if entries else None
    return info


def clean_query(raw: str) -> Optional[str]:
    """Allow search text and http(s) links only (yt-dlp can also read other schemes such as file://)."""
    raw = raw.strip().strip("<>")
    if not raw or len(raw) > 300:
        return None
    if "://" in raw and not raw.lower().startswith(("http://", "https://")):
        return None
    return raw


@dataclass
class GuildPlayer:
    queue: MusicQueue = field(default_factory=MusicQueue)
    text_channel_id: Optional[int] = None
    volume: float = 0.5
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    skip_requested: bool = False
    idle_since: Optional[float] = None
    alone_since: Optional[float] = None
    audio_filter: str = ""


class Music(commands.Cog):
    """Needs ffmpeg on the host and the packages in requirements.txt (discord.py[voice], yt-dlp)."""

    category = "music"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.players: Dict[int, GuildPlayer] = {}

    async def cog_load(self) -> None:
        self.janitor.start()

    async def cog_unload(self) -> None:
        self.janitor.cancel()

    # ---- housekeeping
    @tasks.loop(seconds=30)
    async def janitor(self) -> None:
        now = time.monotonic()
        for vc in list(self.bot.voice_clients):
            player = self.players.get(vc.guild.id)
            if player is None or not isinstance(vc, discord.VoiceClient):
                continue
            busy = vc.is_playing() or vc.is_paused()
            alone = all(m.bot for m in vc.channel.members)
            player.alone_since = (player.alone_since or now) if alone else None
            if player.idle_since is None and not busy:
                player.idle_since = now
            if busy:
                player.idle_since = None
            if (player.idle_since and now - player.idle_since > IDLE_SECONDS) or (player.alone_since and now - player.alone_since > ALONE_SECONDS):
                await self._disconnect(vc.guild)

    @janitor.before_loop
    async def _wait(self) -> None:
        await self.bot.wait_until_ready()

    async def _disconnect(self, guild: discord.Guild) -> None:
        player = self.players.pop(guild.id, None)
        if player is not None:
            player.queue.stop()
        vc = guild.voice_client
        if vc is not None:
            try:
                await vc.disconnect(force=True)
            except discord.HTTPException:
                pass

    # ---- playback engine
    async def _say(self, guild: discord.Guild, player: GuildPlayer, embed: discord.Embed) -> None:
        channel = guild.get_channel(player.text_channel_id or 0)
        if isinstance(channel, discord.abc.Messageable) and channel.permissions_for(guild.me).send_messages:
            try:
                await channel.send(embed=embed)
            except discord.HTTPException:
                pass

    async def _start_next(self, guild: discord.Guild, force: bool = False) -> None:
        player, vc = self.players.get(guild.id), guild.voice_client
        if player is None or vc is None:
            return
        async with player.lock:
            while True:
                track = player.queue.advance(force=force)
                force = False
                if track is None:
                    player.idle_since = time.monotonic()
                    return
                try:
                    info = await asyncio.to_thread(extract, track.url)
                    stream = info["url"]
                    source = discord.PCMVolumeTransformer(discord.FFmpegPCMAudio(stream, **ffmpeg_options(player.audio_filter)), volume=player.volume)
                except Exception:
                    log.warning("Could not load %s", track.url, exc_info=True)
                    await self._say(guild, player, embeds.error(f"Skipping **{track.title}**: I couldn't load it."))
                    continue
                vc.play(source, after=lambda err, gid=guild.id: asyncio.run_coroutine_threadsafe(self._after(gid, err), self.bot.loop))
                player.idle_since = None
                await self._say(guild, player, embeds.make("Now playing", f"[{track.title}]({track.url})", fields=[
                    ("Length", fmt_length(track.duration), True), ("Requested by", f"<@{track.requester_id}>", True)]))
                return

    async def _after(self, guild_id: int, error: Optional[Exception]) -> None:
        if error:
            log.warning("Playback error: %s", error)
        guild = self.bot.get_guild(guild_id)
        player = self.players.get(guild_id)
        if guild is None or player is None or guild.voice_client is None:
            return
        force, player.skip_requested = player.skip_requested, False
        await self._start_next(guild, force=force)

    # ---- checks
    async def _voice_for_play(self, ctx: commands.Context) -> Optional[discord.VoiceClient]:
        if yt_dlp is None:
            await ctx.send(embed=embeds.error("The `yt-dlp` package is not installed on the host."))
            return None
        if shutil.which("ffmpeg") is None:
            await ctx.send(embed=embeds.error("`ffmpeg` is not installed on the host, so I can't play audio."))
            return None
        voice = ctx.author.voice
        if voice is None or voice.channel is None:
            await ctx.send(embed=embeds.error("Join a voice channel first."))
            return None
        channel = voice.channel
        perms = channel.permissions_for(ctx.guild.me)
        if not (perms.connect and perms.speak):
            await ctx.send(embed=embeds.error("I need Connect and Speak in that voice channel."))
            return None
        vc = ctx.guild.voice_client
        if vc is None:
            try:
                vc = await channel.connect(self_deaf=True)
            except Exception:
                log.exception("Voice connect failed")
                await ctx.send(embed=embeds.error("I couldn't join the voice channel. Make sure `discord.py[voice]` (2.7.1 or newer) is installed."))
                return None
        elif vc.channel.id != channel.id:
            if vc.is_playing() or vc.is_paused():
                await ctx.send(embed=embeds.error(f"I'm already playing in {vc.channel.mention}."))
                return None
            await vc.move_to(channel)
        return vc

    async def _control(self, ctx: commands.Context) -> Optional[GuildPlayer]:
        vc = ctx.guild.voice_client
        player = self.players.get(ctx.guild.id)
        if vc is None or player is None:
            await ctx.send(embed=embeds.error("I'm not playing anything."))
            return None
        if ctx.author.voice is None or ctx.author.voice.channel != vc.channel:
            await ctx.send(embed=embeds.error(f"Join {vc.channel.mention} to control the music."))
            return None
        return player

    # ---- commands
    async def _resolve(self, ctx: commands.Context, query: str) -> Optional[Track]:
        """Look a song up with yt-dlp and return a Track (or tell the user why not)."""
        cleaned = clean_query(query)
        if cleaned is None:
            await ctx.send(embed=embeds.error("Give search words or an `https://` link."))
            return None
        async with ctx.typing():
            try:
                info = await asyncio.to_thread(extract, cleaned)
            except Exception:
                log.warning("yt-dlp failed for %r", cleaned, exc_info=True)
                info = None
        if not info or not info.get("url"):
            await ctx.send(embed=embeds.error("I couldn't find or load that. If this keeps happening, update yt-dlp (`pip install -U yt-dlp`)."))
            return None
        if info.get("is_live"):
            await ctx.send(embed=embeds.error("Live streams aren't supported."))
            return None
        duration = info.get("duration")
        if duration and duration > MAX_DURATION:
            await ctx.send(embed=embeds.error("That track is longer than 3 hours."))
            return None
        return Track(title=str(info.get("title") or "Unknown title")[:200], url=info.get("webpage_url") or cleaned,
                     duration=int(duration) if duration else None, requester_id=ctx.author.id)

    async def _enqueue(self, ctx: commands.Context, query: str, front: bool) -> None:
        vc = await self._voice_for_play(ctx)
        if vc is None:
            return
        player = self.players.setdefault(ctx.guild.id, GuildPlayer())
        player.text_channel_id = ctx.channel.id
        track = await self._resolve(ctx, query)
        if track is None:
            return
        try:
            if front:
                player.queue.add_front(track)
                position = 1
            else:
                position = player.queue.add(track)
        except ValueError as exc:
            await ctx.send(embed=embeds.error(str(exc)))
            return
        if player.queue.current is None and not (vc.is_playing() or vc.is_paused()):
            await self._start_next(ctx.guild)
        else:
            await ctx.send(embed=embeds.notice(f"Queued **{track.title}** ({'plays next' if front else f'#{position}'}).", "queue"))

    @commands.command(aliases=["p"])
    @commands.guild_only()
    @commands.cooldown(1, 3, commands.BucketType.user)
    async def play(self, ctx: commands.Context, *, query: str) -> None:
        """Play a song: play <search text or http(s) link>."""
        await self._enqueue(ctx, query, False)

    @commands.command(aliases=["pn"])
    @commands.guild_only()
    @commands.cooldown(1, 3, commands.BucketType.user)
    async def playnext(self, ctx: commands.Context, *, query: str) -> None:
        """Queue a song to play right after the current one."""
        await self._enqueue(ctx, query, True)

    @commands.command()
    @commands.guild_only()
    async def join(self, ctx: commands.Context) -> None:
        """Make me join your voice channel."""
        vc = await self._voice_for_play(ctx)
        if vc is not None:
            self.players.setdefault(ctx.guild.id, GuildPlayer()).text_channel_id = ctx.channel.id
            await ctx.send(embed=embeds.success(f"Joined {vc.channel.mention}. Use `{ctx.clean_prefix}play <song>`."))

    @commands.command()
    @commands.guild_only()
    async def pause(self, ctx: commands.Context) -> None:
        """Pause playback."""
        if await self._control(ctx) and ctx.guild.voice_client.is_playing():
            ctx.guild.voice_client.pause()
            await ctx.send(embed=embeds.notice("Paused.", "pause"))

    @commands.command()
    @commands.guild_only()
    async def resume(self, ctx: commands.Context) -> None:
        """Resume playback."""
        if await self._control(ctx) and ctx.guild.voice_client.is_paused():
            ctx.guild.voice_client.resume()
            await ctx.send(embed=embeds.notice("Resumed.", "play"))

    @commands.command(aliases=["next"])
    @commands.guild_only()
    async def skip(self, ctx: commands.Context) -> None:
        """Skip the current track."""
        player = await self._control(ctx)
        if player and (ctx.guild.voice_client.is_playing() or ctx.guild.voice_client.is_paused()):
            player.skip_requested = True
            ctx.guild.voice_client.stop()
            await ctx.send(embed=embeds.notice("Skipped.", "skip"))

    @commands.command()
    @commands.guild_only()
    async def stop(self, ctx: commands.Context) -> None:
        """Stop playback and clear the queue (I stay in the channel)."""
        player = await self._control(ctx)
        if player:
            player.queue.stop()
            ctx.guild.voice_client.stop()
            await ctx.send(embed=embeds.notice("Stopped and cleared the queue.", "stop"))

    @commands.command(aliases=["dc", "disconnect"])
    @commands.guild_only()
    async def leave(self, ctx: commands.Context) -> None:
        """Leave the voice channel."""
        if await self._control(ctx):
            await self._disconnect(ctx.guild)
            await ctx.send(embed=embeds.notice("Left the voice channel.", "offline"))

    @commands.command(aliases=["q"])
    @commands.guild_only()
    async def queue(self, ctx: commands.Context) -> None:
        """Show the queue."""
        player = self.players.get(ctx.guild.id)
        if player is None or (player.queue.current is None and not player.queue):
            await ctx.send(embed=embeds.make("Queue", "Nothing is playing."))
            return
        lines = []
        if player.queue.current:
            lines.append(f"▶️ **{player.queue.current.title}** [{fmt_length(player.queue.current.duration)}]")
        for i, t in enumerate(list(player.queue.items)[:10], 1):
            lines.append(f"`{i}.` {t.title} [{fmt_length(t.duration)}]")
        extra = len(player.queue) - 10
        await ctx.send(embed=embeds.make("Queue", "\n".join(lines) + (f"\n… and {extra} more" if extra > 0 else ""),
                                         fields=[("Loop", player.queue.loop, True), ("Volume", f"{int(player.volume * 100)}%", True)]))

    @commands.command(name="nowplaying", aliases=["current", "playing"])
    @commands.guild_only()
    async def np_track(self, ctx: commands.Context) -> None:
        """Show the track that is playing."""
        player = self.players.get(ctx.guild.id)
        t = player.queue.current if player else None
        if t is None:
            await ctx.send(embed=embeds.make("Now playing", "Nothing is playing."))
            return
        await ctx.send(embed=embeds.make("Now playing", f"[{t.title}]({t.url})", fields=[
            ("Length", fmt_length(t.duration), True), ("Requested by", f"<@{t.requester_id}>", True)]))

    @commands.command(aliases=["vol"])
    @commands.guild_only()
    async def volume(self, ctx: commands.Context, percent: int) -> None:
        """Set the volume (1-100)."""
        player = await self._control(ctx)
        if player:
            percent = clamp(percent, 1, 100)
            player.volume = percent / 100
            source = ctx.guild.voice_client.source
            if isinstance(source, discord.PCMVolumeTransformer):
                source.volume = player.volume
            await ctx.send(embed=embeds.notice(f"Volume set to {percent}%.", "volume"))

    @commands.command()
    @commands.guild_only()
    async def loop(self, ctx: commands.Context, mode: str = "off") -> None:
        """Loop mode: off, track or queue."""
        player = await self._control(ctx)
        if player:
            mode = mode.lower()
            if mode not in LOOP_MODES:
                await ctx.send(embed=embeds.error("Use `off`, `track` or `queue`."))
                return
            player.queue.loop = mode
            await ctx.send(embed=embeds.notice(f"Loop: `{mode}`.", "loop"))

    @commands.command()
    @commands.guild_only()
    async def shuffle(self, ctx: commands.Context) -> None:
        """Shuffle the queue."""
        player = await self._control(ctx)
        if player:
            player.queue.shuffle()
            await ctx.send(embed=embeds.notice("Queue shuffled.", "shuffle"))

    @commands.command(name="remove")
    @commands.guild_only()
    async def remove_track(self, ctx: commands.Context, position: int) -> None:
        """Remove a queued track by its number (see the queue command)."""
        player = await self._control(ctx)
        if player:
            try:
                track = player.queue.remove(position)
            except IndexError as exc:
                await ctx.send(embed=embeds.error(str(exc)))
                return
            await ctx.send(embed=embeds.notice(f"Removed **{track.title}**.", "minus"))

    @commands.command(name="clearqueue", aliases=["cq"])
    @commands.guild_only()
    async def clear_queue(self, ctx: commands.Context) -> None:
        """Clear the queue but keep the current track."""
        player = await self._control(ctx)
        if player:
            player.queue.clear()
            await ctx.send(embed=embeds.notice("Queue cleared.", "trash"))

    # ------------------------------------------------------------------ queue control
    @commands.command()
    @commands.guild_only()
    async def skipto(self, ctx: commands.Context, position: int) -> None:
        """Skip ahead to a queued track by its number."""
        player = await self._control(ctx)
        if player:
            try:
                track = player.queue.skip_to(position)
            except IndexError as exc:
                await ctx.send(embed=embeds.error(str(exc)))
                return
            player.skip_requested = True
            ctx.guild.voice_client.stop()
            await ctx.send(embed=embeds.notice(f"Skipping to **{track.title}**.", "skip"))

    @commands.command(name="move")
    @commands.guild_only()
    async def move_track(self, ctx: commands.Context, source: int, target: int) -> None:
        """Move a queued track: move <from> <to>"""
        player = await self._control(ctx)
        if player:
            try:
                track = player.queue.move(source, target)
            except IndexError as exc:
                await ctx.send(embed=embeds.error(str(exc)))
                return
            await ctx.send(embed=embeds.notice(f"Moved **{track.title}** to #{target}.", "queue"))

    @commands.command(aliases=["prev", "back"])
    @commands.guild_only()
    async def previous(self, ctx: commands.Context) -> None:
        """Go back to the previous track."""
        player = await self._control(ctx)
        if player:
            track = player.queue.previous()
            if track is None:
                await ctx.send(embed=embeds.error("There's no previous track."))
                return
            ctx.guild.voice_client.stop()
            await ctx.send(embed=embeds.notice(f"Going back to **{track.title}**.", "arrow_left"))

    @commands.command(aliases=["restart"])
    @commands.guild_only()
    async def replay(self, ctx: commands.Context) -> None:
        """Restart the current track (also applies a new audio filter right away)."""
        player = await self._control(ctx)
        if player and player.queue.restart_current():
            ctx.guild.voice_client.stop()
            await ctx.send(embed=embeds.notice("Restarting the track.", "loop"))
        elif player:
            await ctx.send(embed=embeds.error("Nothing is playing."))

    @commands.command(aliases=["fskip"])
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def forceskip(self, ctx: commands.Context) -> None:
        """Skip the current track without needing to be in the voice channel (needs Manage Server)."""
        vc, player = ctx.guild.voice_client, self.players.get(ctx.guild.id)
        if vc is None or player is None or not (vc.is_playing() or vc.is_paused()):
            await ctx.send(embed=embeds.error("I'm not playing anything."))
            return
        player.skip_requested = True
        vc.stop()
        await ctx.send(embed=embeds.success("Force-skipped."))

    @commands.command(aliases=["trackinfo"])
    @commands.guild_only()
    async def songinfo(self, ctx: commands.Context) -> None:
        """Show details about the current track and the player settings."""
        player = self.players.get(ctx.guild.id)
        t = player.queue.current if player else None
        if t is None:
            await ctx.send(embed=embeds.error("Nothing is playing."))
            return
        await ctx.send(embed=embeds.make(t.title, f"[Open source page]({t.url})", fields=[
            ("Length", fmt_length(t.duration), True), ("Requested by", f"<@{t.requester_id}>", True), ("Up next", str(len(player.queue)), True),
            ("Loop", player.queue.loop, True), ("Volume", f"{int(player.volume * 100)}%", True), ("Filter", player.audio_filter and next((k for k, v in FILTERS.items() if v == player.audio_filter), "custom") or "none", True)]))

    # ------------------------------------------------------------------ audio filters (apply from the next track; use `replay` to apply now)
    async def _set_filter(self, ctx: commands.Context, name: str, value: str) -> None:
        player = await self._control(ctx)
        if player:
            player.audio_filter = value
            await ctx.send(embed=embeds.success(f"Filter **{name}** is on for the next track. Use `{ctx.clean_prefix}replay` to hear it now."))

    @commands.command()
    @commands.guild_only()
    async def bassboost(self, ctx: commands.Context) -> None:
        """Boost the bass."""
        await self._set_filter(ctx, "bassboost", FILTERS["bassboost"])

    @commands.command()
    @commands.guild_only()
    async def treble(self, ctx: commands.Context) -> None:
        """Boost the treble."""
        await self._set_filter(ctx, "treble", FILTERS["treble"])

    @commands.command()
    @commands.guild_only()
    async def nightcore(self, ctx: commands.Context) -> None:
        """Faster and higher-pitched."""
        await self._set_filter(ctx, "nightcore", FILTERS["nightcore"])

    @commands.command()
    @commands.guild_only()
    async def slowed(self, ctx: commands.Context) -> None:
        """Slower and lower-pitched."""
        await self._set_filter(ctx, "slowed", FILTERS["slowed"])

    @commands.command(name="eightd", aliases=["8d"])
    @commands.guild_only()
    async def eightd(self, ctx: commands.Context) -> None:
        """Sound that moves around your head (use headphones)."""
        await self._set_filter(ctx, "8D", FILTERS["eightd"])

    @commands.command()
    @commands.guild_only()
    async def speed(self, ctx: commands.Context, factor: float) -> None:
        """Change the playback speed without changing pitch (0.5 to 2.0)."""
        if not 0.5 <= factor <= 2.0:
            await ctx.send(embed=embeds.error("Use a speed between 0.5 and 2.0."))
            return
        await self._set_filter(ctx, f"speed x{factor:g}", f"atempo={factor:g}")

    @commands.command(aliases=["resetfilters", "nofilter"])
    @commands.guild_only()
    async def clearfilters(self, ctx: commands.Context) -> None:
        """Remove all audio filters."""
        await self._set_filter(ctx, "none", "")

    # ------------------------------------------------------------------ playlists
    async def _playlist(self, ctx: commands.Context, name: str):
        row = await self.bot.db.fetchone("SELECT id, name FROM playlists WHERE user_id=? AND name=?", (ctx.author.id, name.lower()))
        if row is None:
            await ctx.send(embed=embeds.error(f"You have no playlist called `{name[:30]}`. See `{ctx.clean_prefix}playlist`."))
        return row

    @commands.group(name="playlist", aliases=["pl"], invoke_without_command=True)
    async def playlist(self, ctx: commands.Context) -> None:
        """Your saved playlists. Subcommands: create, delete, add, remove, show, play."""
        rows = await self.bot.db.fetchall("SELECT p.name, (SELECT COUNT(*) FROM playlist_tracks t WHERE t.playlist_id=p.id) AS n FROM playlists p WHERE p.user_id=? ORDER BY p.name", (ctx.author.id,))
        await ctx.send(embed=embeds.make("🎶 Your playlists", "\n".join(f"**{r['name']}** • {r['n']} track(s)" for r in rows) or f"None yet. Create one with `{ctx.clean_prefix}playlist create <name>`."))

    @playlist.command(name="create")
    async def playlist_create(self, ctx: commands.Context, name: str) -> None:
        """Create an empty playlist."""
        name = name.lower()[:30]
        count = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM playlists WHERE user_id=?", (ctx.author.id,))
        if count["n"] >= MAX_PLAYLISTS:
            await ctx.send(embed=embeds.error(f"You can keep {MAX_PLAYLISTS} playlists."))
            return
        try:
            await self.bot.db.insert("INSERT INTO playlists (user_id, name) VALUES (?, ?)", (ctx.author.id, name))
        except Exception:
            await ctx.send(embed=embeds.error("You already have a playlist with that name."))
            return
        await ctx.send(embed=embeds.success(f"Created the playlist **{name}**."))

    @playlist.command(name="delete")
    async def playlist_delete(self, ctx: commands.Context, name: str) -> None:
        """Delete a playlist."""
        row = await self._playlist(ctx, name)
        if row:
            await self.bot.db.execute("DELETE FROM playlist_tracks WHERE playlist_id=?", (row["id"],))
            await self.bot.db.execute("DELETE FROM playlists WHERE id=?", (row["id"],))
            await ctx.send(embed=embeds.success(f"Deleted **{row['name']}**."))

    @playlist.command(name="add")
    async def playlist_add(self, ctx: commands.Context, name: str, *, query: Optional[str] = None) -> None:
        """Add a song (or the current track when no song is given): playlist add chill <song>"""
        row = await self._playlist(ctx, name)
        if row is None:
            return
        n = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM playlist_tracks WHERE playlist_id=?", (row["id"],))
        if n["n"] >= MAX_PLAYLIST_TRACKS:
            await ctx.send(embed=embeds.error(f"A playlist holds at most {MAX_PLAYLIST_TRACKS} tracks."))
            return
        if query:
            track = await self._resolve(ctx, query)
        else:
            player = self.players.get(ctx.guild.id) if ctx.guild else None
            track = player.queue.current if player else None
            if track is None:
                await ctx.send(embed=embeds.error("Nothing is playing. Give a song name or link after the playlist name."))
        if track is None:
            return
        await self.bot.db.insert("INSERT INTO playlist_tracks (playlist_id, title, url, duration) VALUES (?, ?, ?, ?)", (row["id"], track.title, track.url, track.duration))
        await ctx.send(embed=embeds.notice(f"Added **{track.title}** to **{row['name']}**.", "plus"))

    @playlist.command(name="remove")
    async def playlist_remove(self, ctx: commands.Context, name: str, position: int) -> None:
        """Remove a track by its number: playlist remove chill 3"""
        row = await self._playlist(ctx, name)
        if row is None:
            return
        tracks = await self.bot.db.fetchall("SELECT id, title FROM playlist_tracks WHERE playlist_id=? ORDER BY id", (row["id"],))
        if not 1 <= position <= len(tracks):
            await ctx.send(embed=embeds.error("No track with that number."))
            return
        await self.bot.db.execute("DELETE FROM playlist_tracks WHERE id=?", (tracks[position - 1]["id"],))
        await ctx.send(embed=embeds.notice(f"Removed **{tracks[position - 1]['title']}**.", "minus"))

    @playlist.command(name="show")
    async def playlist_show(self, ctx: commands.Context, name: str) -> None:
        """Show the tracks of a playlist."""
        row = await self._playlist(ctx, name)
        if row is None:
            return
        tracks = await self.bot.db.fetchall("SELECT title, duration FROM playlist_tracks WHERE playlist_id=? ORDER BY id LIMIT 40", (row["id"],))
        await ctx.send(embed=embeds.make(f"🎶 {row['name']}", "\n".join(f"`{i}.` {t['title']} [{fmt_length(t['duration'])}]" for i, t in enumerate(tracks, 1)) or "Empty."))

    @playlist.command(name="play")
    @commands.guild_only()
    async def playlist_play(self, ctx: commands.Context, name: str) -> None:
        """Queue a whole playlist."""
        row = await self._playlist(ctx, name)
        if row is None:
            return
        tracks = await self.bot.db.fetchall("SELECT title, url, duration FROM playlist_tracks WHERE playlist_id=? ORDER BY id", (row["id"],))
        if not tracks:
            await ctx.send(embed=embeds.error("That playlist is empty."))
            return
        vc = await self._voice_for_play(ctx)
        if vc is None:
            return
        player = self.players.setdefault(ctx.guild.id, GuildPlayer())
        player.text_channel_id = ctx.channel.id
        added = 0
        for t in tracks:
            try:
                player.queue.add(Track(t["title"], t["url"], t["duration"], ctx.author.id))
                added += 1
            except ValueError:
                break
        await ctx.send(embed=embeds.success(f"Queued **{added}** track(s) from **{row['name']}**."))
        if player.queue.current is None and not (vc.is_playing() or vc.is_paused()):
            await self._start_next(ctx.guild)

    @commands.command(aliases=["fav", "like"])
    async def favorite(self, ctx: commands.Context) -> None:
        """Save the current track to your `favorites` playlist."""
        player = self.players.get(ctx.guild.id) if ctx.guild else None
        track = player.queue.current if player else None
        if track is None:
            await ctx.send(embed=embeds.error("Nothing is playing right now."))
            return
        row = await self.bot.db.fetchone("SELECT id FROM playlists WHERE user_id=? AND name='favorites'", (ctx.author.id,))
        pid = row["id"] if row else await self.bot.db.insert("INSERT INTO playlists (user_id, name) VALUES (?, 'favorites')", (ctx.author.id,))
        n = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM playlist_tracks WHERE playlist_id=?", (pid,))
        if n["n"] >= MAX_PLAYLIST_TRACKS:
            await ctx.send(embed=embeds.error("Your favorites playlist is full."))
            return
        await self.bot.db.insert("INSERT INTO playlist_tracks (playlist_id, title, url, duration) VALUES (?, ?, ?, ?)", (pid, track.title, track.url, track.duration))
        await ctx.send(embed=embeds.notice(f"Saved **{track.title}** to your favorites. Play them with `{ctx.clean_prefix}playlist play favorites`.", "star_bounce"))

    @commands.command(aliases=["favs"])
    async def favorites(self, ctx: commands.Context) -> None:
        """Show your favorites playlist."""
        row = await self.bot.db.fetchone("SELECT id FROM playlists WHERE user_id=? AND name='favorites'", (ctx.author.id,))
        tracks = await self.bot.db.fetchall("SELECT title, duration FROM playlist_tracks WHERE playlist_id=? ORDER BY id LIMIT 40", (row["id"],)) if row else []
        await ctx.send(embed=embeds.make("⭐ Your favorites", "\n".join(f"`{i}.` {t['title']} [{fmt_length(t['duration'])}]" for i, t in enumerate(tracks, 1)) or f"Nothing yet. Use `{ctx.clean_prefix}favorite` while a song plays."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Music(bot))
