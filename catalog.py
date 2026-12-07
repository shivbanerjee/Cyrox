"""Help-panel categories. A category only shows up in help when a loaded cog uses its key."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    description: str
    emoji: str


CATEGORIES = [
    Category("security", "Security", "Anti-nuke: stop mass deletions, bans and rogue bots", "🛡️"),
    Category("moderation", "Moderation", "Kick, ban, timeout, warn and manage members", "🔨"),
    Category("logging", "Logging", "Log server events to dedicated channels", "📜"),
    Category("automod", "Automod", "Auto-moderate spam, links, invites and bad words", "🤖"),
    Category("greet", "Greet & Farewell", "Welcome and farewell messages, plus auto-role", "👋"),
    Category("leveling", "Leveling", "XP leveling with ranks, leaderboard and role rewards", "⭐"),
    Category("music", "Music", "Play music in voice channels", "🎵"),
    Category("lastfm", "LastFm", "Connect Last.fm and view listening charts", "🎧"),
    Category("giveaways", "Giveaways", "Create, end and reroll server giveaways", "🎁"),
    Category("voicemaster", "Voicemaster", "Join-to-create private voice channels", "🎙️"),
    Category("suggestions", "Suggestions", "Let members submit suggestions for staff to review", "💡"),
    Category("feedback", "Feedback", "Collect member feedback in a dedicated channel", "💬"),
    Category("staff", "Staff", "Staff application forms for your members", "📝"),
    Category("tickets", "Tickets", "Support ticket system with a panel button", "🎫"),
    Category("automation", "Automation", "Auto-respond to message triggers", "⚙️"),
    Category("utility", "Utility", "Server info, user info, prefix and tools", "🛠️"),
    Category("autopost", "Autopost", "Post images to channels on a set interval", "🖼️"),
    Category("selfrole", "Selfrole", "Self-assignable role panels for members", "🏷️"),
    Category("tracking", "Tracking", "Track invites, messages and voice time", "📈"),
    Category("roleplay", "Roleplay", "Anime roleplay actions with GIFs", "🎭"),
    Category("liveleaderboard", "LiveLeaderboard", "Live updating chat leaderboards", "🏆"),
    Category("misc", "Misc", "Polls, dice, coin flips and other small tools", "❓"),
    Category("imagetools", "Image & Meme Tools", "Create memes and apply image effects", "🤣"),
    Category("fun", "Fun", "Text effects, jokes, facts and random fun", "😄"),
    Category("games", "Games", "Play solo or against other members", "🎮"),
    Category("economy", "Economy", "Coins, jobs, shop, gambling and inventory", "💰"),
    Category("tools", "Tools", "Calculator, converters, encoders and generators", "🧰"),
    Category("productivity", "Productivity", "Reminders, AFK, to-dos, notes and tags", "⏰"),
    Category("management", "Management", "Roles, channels, emoji and command settings", "🏗️"),
    Category("community", "Community", "Starboard, birthdays, counting, sticky messages and reaction roles", "🌟"),
]

CATEGORY_BY_KEY = {c.key: c for c in CATEGORIES}
