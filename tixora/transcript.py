"""Self-contained HTML transcript generator.

All message data is HTML-escaped, and the page ships a Content-Security-Policy
that forbids scripts, so a transcript is safe to open in a browser.
"""

from __future__ import annotations

import asyncio
import html
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp")

# Images are only ever loaded from Discord's own CDN, so opening a transcript can
# never ping a third-party server (tracking pixels, IP logging).
MEDIA_HOSTS = frozenset({"cdn.discordapp.com", "media.discordapp.net"})

# Hard cap so a huge channel cannot exhaust the bot's memory.
MAX_MESSAGES = 25_000


@dataclass
class Attachment:
    filename: str
    url: str
    size: int = 0


@dataclass
class Embed:
    title: str = ""
    description: str = ""
    author: str = ""
    footer: str = ""
    color: int | None = None
    fields: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class Message:
    author_name: str
    author_id: int
    avatar_url: str
    is_bot: bool
    content: str
    created_at: datetime
    edited: bool = False
    attachments: list[Attachment] = field(default_factory=list)
    embeds: list[Embed] = field(default_factory=list)
    stickers: list[str] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=dict)  # mention token -> display name


@dataclass
class TranscriptInfo:
    guild_name: str
    channel_name: str
    details: list[tuple[str, str]]


# --------------------------------------------------------------------------
# Collecting messages from Discord
# --------------------------------------------------------------------------

_MENTION = re.compile(r"<(@!?|@&|#)(\d{15,22})>")


def _resolve_names(texts: list[str], guild: Any) -> dict[str, str]:
    names: dict[str, str] = {}
    for text in texts:
        for kind, raw_id in _MENTION.findall(text):
            prefix = "@" if kind.startswith("@") else "#"
            lookup = {"@&": guild.get_role, "#": guild.get_channel}.get(kind, guild.get_member)
            target = lookup(int(raw_id))
            if target is not None:
                name = getattr(target, "display_name", None) or target.name
                names[f"{kind.rstrip('!')}{raw_id}"] = f"{prefix}{name}"
    return names


def convert_message(message: Any, guild: Any) -> Message:
    """Convert a discord.Message into the plain structure used by the renderer."""
    embeds = [
        Embed(
            title=e.title or "",
            description=e.description or "",
            author=(e.author.name or "") if e.author else "",
            footer=(e.footer.text or "") if e.footer else "",
            color=e.colour.value if e.colour else None,
            fields=[(f.name or "", f.value or "") for f in e.fields],
        )
        for e in message.embeds
    ]
    content = message.content or getattr(message, "system_content", "") or ""
    texts = [content] + [e.description for e in embeds] + [v for e in embeds for _, v in e.fields]
    return Message(
        author_name=message.author.display_name,
        author_id=message.author.id,
        avatar_url=str(message.author.display_avatar.url),
        is_bot=message.author.bot,
        content=content,
        created_at=message.created_at,
        edited=message.edited_at is not None,
        attachments=[Attachment(a.filename, a.url, a.size) for a in message.attachments],
        embeds=embeds,
        stickers=[s.name for s in message.stickers],
        names=_resolve_names(texts, guild),
    )


async def collect_messages(channel: Any) -> tuple[list[Message], bool]:
    """Read the channel history, oldest first.

    Returns (messages, truncated). *truncated* is True if MAX_MESSAGES was reached.
    """
    messages: list[Message] = []
    async for message in channel.history(limit=None, oldest_first=True):
        if len(messages) >= MAX_MESSAGES:
            return messages, True
        messages.append(convert_message(message, channel.guild))
    return messages, False


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------

_TOKEN = re.compile(
    r"```(?:[A-Za-z0-9_+-]*\n)?(?P<block>.*?)```"
    r"|`(?P<code>[^`\n]+)`"
    r"|<(?P<kind>@!?|@&|#)(?P<mid>\d{15,22})>"
    r"|<a?:(?P<emoji>\w+):\d{15,22}>"
    r"|<t:(?P<time>-?\d{1,12})(?::[tTdDfFR])?>"
    r"|(?P<url>https?://[^\s<>\"'`]+)",
    re.DOTALL,
)


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


# Characters that reverse text direction. In short labels (names, file names) they can
# make "evil\u202egpj.exe" look like "evilexe.jpg", so they are dropped there.
_BIDI_OVERRIDES = re.compile(r"[\u202a-\u202e\u2066-\u2069]")


def _label(value: object) -> str:
    """Escape a short identifier such as a name or file name."""
    return _esc(_BIDI_OVERRIDES.sub("", str(value)))


def _safe_url(url: str) -> str | None:
    return _esc(url) if url.lower().startswith(("https://", "http://")) else None


def _safe_media_url(url: str) -> str | None:
    """HTTPS URLs on Discord's CDN only (used for anything the page loads by itself)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme != "https" or parts.username or parts.password:
        return None
    return _esc(url) if parts.hostname in MEDIA_HOSTS else None


def format_text(text: str, names: Mapping[str, str] | None = None) -> str:
    """Convert Discord-flavoured text into safe HTML."""
    names = names or {}
    stash: list[str] = []

    def keep(fragment: str) -> str:
        stash.append(fragment)
        return f"\x00{len(stash) - 1}\x00"

    def replace(match: re.Match[str]) -> str:
        if match["block"] is not None:
            return keep(f"<pre><code>{_esc(match['block'])}</code></pre>")
        if match["code"] is not None:
            return keep(f"<code>{_esc(match['code'])}</code>")
        if match["mid"] is not None:
            kind = match["kind"].rstrip("!")
            fallback = f"{'#' if kind == '#' else '@'}unknown ({match['mid']})"
            label = names.get(f"{kind}{match['mid']}", fallback)
            return keep(f'<span class="mention">{_esc(label)}</span>')
        if match["emoji"] is not None:
            return keep(_esc(f":{match['emoji']}:"))
        if match["time"] is not None:
            try:
                moment = datetime.fromtimestamp(int(match["time"]), tz=timezone.utc)
            except (OverflowError, OSError, ValueError):
                return keep(_esc(match.group(0)))
            return keep(_esc(moment.strftime("%Y-%m-%d %H:%M UTC")))
        url = match["url"]
        trimmed = url.rstrip(".,;:!?)]}*_~|")
        safe = _esc(trimmed)
        link = f'<a href="{safe}" rel="noopener noreferrer" target="_blank">{safe}</a>'
        return keep(link) + url[len(trimmed):]

    escaped = _esc(_TOKEN.sub(replace, text.replace("\x00", "")))
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"__(.+?)__", r"<u>\1</u>", escaped)
    escaped = re.sub(r"~~(.+?)~~", r"<s>\1</s>", escaped)
    escaped = re.sub(r"(?<!\*)\*(?!\s)([^*\n]+?)\*(?!\*)", r"<em>\1</em>", escaped)
    return re.sub(r"\x00(\d+)\x00", lambda m: stash[int(m[1])], escaped)


def _render_attachment(item: Attachment) -> str:
    url = _safe_url(item.url)
    if url is None:
        return f'<div class="file">📎 {_label(item.filename)}</div>'
    link = (
        f'<div class="file">📎 <a href="{url}" rel="noopener noreferrer nofollow" target="_blank">'
        f"{_label(item.filename)}</a> <small>{item.size / 1024:,.1f} KB</small></div>"
    )
    media = _safe_media_url(item.url)
    if media and item.filename.lower().endswith(IMAGE_EXTENSIONS):
        link += (
            f'<img class="preview" src="{media}" alt="{_label(item.filename)}" '
            'loading="lazy" referrerpolicy="no-referrer">'
        )
    return link


def _render_embed(embed: Embed, names: Mapping[str, str]) -> str:
    color = f"#{(embed.color if embed.color is not None else 0x6366F1) & 0xFFFFFF:06x}"
    parts = [f'<div class="embed" style="border-left-color:{color}">']
    if embed.author:
        parts.append(f'<div class="small">{_label(embed.author)}</div>')
    if embed.title:
        parts.append(f'<div class="title">{_esc(embed.title)}</div>')
    if embed.description:
        parts.append(f'<div class="text">{format_text(embed.description, names)}</div>')
    for name, value in embed.fields:
        parts.append(
            f'<div class="field"><strong>{_esc(name)}</strong>'
            f'<div class="text">{format_text(value, names)}</div></div>'
        )
    if embed.footer:
        parts.append(f'<div class="small">{_esc(embed.footer)}</div>')
    parts.append("</div>")
    return "".join(parts)


def _render_message(message: Message) -> str:
    avatar = _safe_media_url(message.avatar_url) or ""
    badge = '<span class="badge">BOT</span>' if message.is_bot else ""
    edited = ' <span class="small">(edited)</span>' if message.edited else ""
    stamp = message.created_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    body = []
    if message.content:
        body.append(f'<div class="text" dir="auto">{format_text(message.content, message.names)}{edited}</div>')
    body += [f'<div class="small">Sticker: {_label(name)}</div>' for name in message.stickers]
    body += [_render_attachment(a) for a in message.attachments]
    body += [_render_embed(e, message.names) for e in message.embeds]
    return (
        f'<article><img class="avatar" src="{avatar}" alt="">'
        f'<div class="body"><div><span class="author" title="User ID {int(message.author_id)}">'
        f"{_label(message.author_name)}</span>{badge}<time>{stamp}</time></div>"
        f"{''.join(body)}</div></article>"
    )


STYLE = """
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#0f1117;color:#e5e7eb;font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:920px;margin:0 auto;padding:24px 16px}
header{background:#181b25;border-top:4px solid #6366f1;border-radius:12px;padding:20px 24px;margin-bottom:20px}
h1{margin:0 0 4px;font-size:22px}
dl{display:grid;grid-template-columns:max-content 1fr;gap:4px 16px;margin:16px 0 0}
dt{color:#9ca3af}dd{margin:0;overflow-wrap:anywhere}
article{display:flex;gap:14px;padding:12px 8px;border-bottom:1px solid #1f2330}
.avatar{width:40px;height:40px;border-radius:50%;background:#2a2f3f;flex:none}
.body{min-width:0;flex:1}
.author{font-weight:600}
.badge{background:#6366f1;border-radius:4px;font-size:10px;font-weight:700;padding:1px 5px;margin-left:6px}
time,.small,small{color:#8b93a7;font-size:12px}time{margin-left:8px}
.text{white-space:pre-wrap;overflow-wrap:anywhere}
.text,.author,dd,.title{unicode-bidi:isolate}
.notice{background:#3b2f12;border:1px solid #f59e0b;color:#fde68a;border-radius:8px;padding:10px 14px;margin-bottom:16px}
a{color:#93a5ff}
code{background:#1f2330;border-radius:4px;padding:1px 4px}
pre{background:#1f2330;border-radius:8px;padding:10px;overflow-x:auto;white-space:pre}
.mention{background:#2b2f55;color:#c7d2fe;border-radius:4px;padding:0 3px}
.embed{background:#181b25;border-left:4px solid;border-radius:6px;padding:10px 14px;margin-top:6px;max-width:620px}
.title{font-weight:700;margin-bottom:4px}.field{margin-top:8px}
.preview{display:block;max-width:100%;max-height:360px;border-radius:8px;margin-top:6px}
footer{text-align:center;color:#6b7280;font-size:12px;padding:20px}
"""


def render_transcript(
    info: TranscriptInfo, messages: list[Message], *, truncated: bool = False
) -> str:
    details = "".join(f"<dt>{_label(k)}</dt><dd>{_label(v)}</dd>" for k, v in info.details)
    body = "".join(_render_message(m) for m in messages) or "<p>No messages.</p>"
    if truncated:
        body += (
            f'<div class="notice">⚠️ This transcript was cut off after the first '
            f"{MAX_MESSAGES:,} messages.</div>"
        )
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="referrer" content="no-referrer">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        "script-src 'none'; connect-src 'none'; object-src 'none'; form-action 'none'; "
        "base-uri 'none'; img-src https://cdn.discordapp.com https://media.discordapp.net; "
        "style-src 'unsafe-inline'\">"
        f"<title>Tixora Transcript - #{_label(info.channel_name)}</title><style>{STYLE}</style></head>"
        f"<body><main><header><h1>🎫 Tixora Transcript</h1>"
        f"<div>{_label(info.guild_name)} · #{_label(info.channel_name)}</div>"
        f"<dl>{details}<dt>Messages</dt><dd>{len(messages)}</dd></dl></header>{body}"
        f"<footer>Generated by Tixora · {generated}</footer></main></body></html>"
    )


async def generate_transcript(channel: Any, info: TranscriptInfo) -> bytes:
    messages, truncated = await collect_messages(channel)
    page = await asyncio.to_thread(
        lambda: render_transcript(info, messages, truncated=truncated)
    )
    return page.encode("utf-8", errors="replace")