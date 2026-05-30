from __future__ import annotations

from datetime import datetime, timezone

import discord

from utils.achievements import ACHIEVEMENTS
from utils.levels import get_level_info

C_ENIGMA  = discord.Color.from_rgb(138, 43, 226)
C_WIN     = discord.Color.from_rgb(46, 204, 113)
C_HINT    = discord.Color.from_rgb(241, 196, 15)
C_DANGER  = discord.Color.from_rgb(231, 76, 60)
C_INFO    = discord.Color.from_rgb(52, 152, 219)
C_SEASON  = discord.Color.from_rgb(255, 140, 0)
C_GUESS   = discord.Color.from_rgb(100, 100, 200)
C_AUDIT   = discord.Color.from_rgb(80, 80, 80)


def _human_time(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h}h")
    if m:
        parts.append(f"{m}m")
    parts.append(f"{s}s")
    return " ".join(parts)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def build_enigma_embed(
    title: str,
    question: str,
    enigma_id: int,
    timeout_hours: float,
    image_url: str | None,
    points: int = 1,
    max_attempts: int = 0,
) -> discord.Embed:
    embed = discord.Embed(title=f"🔍 {title}", description=question, color=C_ENIGMA, timestamp=_now())
    embed.add_field(name="⏰ Tempo Limite", value=f"{timeout_hours:.0f}h", inline=True)
    embed.add_field(name="⭐ Pontos", value=str(points), inline=True)

    if max_attempts > 0:
        embed.add_field(name="🎯 Tentativas", value=str(max_attempts), inline=True)

    embed.set_footer(text=f"Enigma #{enigma_id} · Use /decifrar para responder")
    if image_url:
        embed.set_image(url=image_url)
    return embed


def build_winner_embed(
    user: discord.Member,
    answer: str,
    time_taken: float,
    enigma_title: str,
    points: int = 1,
    new_achievements: list[str] | None = None,
) -> discord.Embed:
    pts_label = "ponto" if points == 1 else "pontos"
    embed = discord.Embed(
        title="🏆 Enigma Resolvido!",
        description=f"{user.mention} foi o primeiro a resolver!\n**+{points} {pts_label}** adicionados.",
        color=C_WIN,
        timestamp=_now(),
    )
    embed.add_field(name="📖 Enigma", value=enigma_title, inline=False)
    embed.add_field(name="✅ Resposta", value=f"**{answer}**", inline=True)
    embed.add_field(name="⏱️ Tempo", value=_human_time(time_taken), inline=True)
    embed.set_thumbnail(url=user.display_avatar.url)

    if new_achievements:
        lines = [f"{ACHIEVEMENTS[k][0]} **{ACHIEVEMENTS[k][1]}**" for k in new_achievements]
        embed.add_field(name="🎖️ Conquistas Desbloqueadas", value="\n".join(lines), inline=False)

    return embed


def build_hint_embed(hint: str, enigma_title: str) -> discord.Embed:
    embed = discord.Embed(title="💡 Dica do Administrador", description=hint, color=C_HINT, timestamp=_now())
    embed.set_footer(text=f"Enigma: {enigma_title}")
    return embed


def build_timeout_embed(answer: str, enigma_title: str) -> discord.Embed:
    embed = discord.Embed(
        title="⌛ Tempo Esgotado",
        description="Ninguém resolveu o enigma a tempo.",
        color=C_DANGER,
        timestamp=_now(),
    )
    embed.add_field(name="📖 Enigma", value=enigma_title, inline=False)
    embed.add_field(name="🔑 A resposta era", value=f"**{answer}**", inline=False)
    return embed


def build_cancelled_embed(enigma_title: str, answer: str | None) -> discord.Embed:
    embed = discord.Embed(
        title="🚫 Enigma Encerrado",
        description="O enigma foi encerrado pelo administrador.",
        color=C_DANGER,
        timestamp=_now(),
    )
    embed.add_field(name="📖 Enigma", value=enigma_title, inline=False)
    embed.add_field(
        name="🔑 Resposta",
        value=f"**{answer}**" if answer else "*não revelada*",
        inline=False,
    )
    return embed


def build_guess_log_embed(
    user: discord.Member,
    guess: str,
    correct: bool,
    enigma_title: str,
    enigma_channel: discord.TextChannel,
) -> discord.Embed:
    color  = C_WIN if correct else C_GUESS
    status = "✅ CORRETA" if correct else "❌ Errada"
    embed  = discord.Embed(title=f"Tentativa — {status}", color=color, timestamp=_now())
    embed.add_field(name="👤 Usuário", value=f"{user.mention} (`{user.display_name}`)", inline=True)
    embed.add_field(name="📖 Enigma",  value=enigma_title,       inline=True)
    embed.add_field(name="📍 Canal",   value=enigma_channel.mention, inline=True)
    embed.add_field(name="💬 Resposta", value=f"```{guess[:200]}```", inline=False)
    return embed


def build_audit_embed(event: str, description: str, actor: discord.Member | None = None) -> discord.Embed:
    embed = discord.Embed(title=f"📋 {event}", description=description, color=C_AUDIT, timestamp=_now())
    if actor:
        embed.set_footer(text=f"Por: {actor.display_name}", icon_url=actor.display_avatar.url)
    return embed


def build_ranking_embed(entries: list[dict], guild_name: str) -> discord.Embed:
    embed = discord.Embed(title=f"🏆 Ranking Global — {guild_name}", color=C_ENIGMA, timestamp=_now())

    if not entries:
        embed.description = "Nenhum dado ainda. Resolva um enigma para aparecer aqui!"
        return embed

    medals = ["🥇", "🥈", "🥉"]
    lines  = []
    for i, row in enumerate(entries):
        pos = medals[i] if i < 3 else f"**{i + 1}.**"
        lines.append(f"{pos} <@{row['user_id']}> — **{row['score']}** pts")

    embed.description = "\n".join(lines)
    return embed


def build_season_ranking_embed(entries: list[dict], season_name: str, guild_name: str) -> discord.Embed:
    embed = discord.Embed(
        title=f"🏅 Ranking — {season_name}",
        description=f"Temporada do servidor **{guild_name}**",
        color=C_SEASON,
        timestamp=_now(),
    )

    if not entries:
        embed.description = "Nenhuma pontuação registrada nesta temporada ainda."
        return embed

    medals = ["🥇", "🥈", "🥉"]
    lines  = []
    for i, row in enumerate(entries):
        pos = medals[i] if i < 3 else f"**{i + 1}.**"
        lines.append(f"{pos} <@{row['user_id']}> — **{row['score']}** pts")

    embed.description = "\n".join(lines)
    return embed


def build_seasons_list_embed(seasons: list[dict], active: dict | None, guild_name: str) -> discord.Embed:
    embed = discord.Embed(title=f"📋 Temporadas — {guild_name}", color=C_SEASON, timestamp=_now())

    if not seasons:
        embed.description = "Nenhuma temporada criada ainda. Use `/criarranking`."
        return embed

    lines = []
    for s in seasons:
        marker = "🟢 " if (active and s["id"] == active["id"]) else "⚫ "
        lines.append(f"{marker}**{s['name']}** — criada em <t:{int(s['created_at'])}:d>")

    embed.description = "\n".join(lines)
    embed.set_footer(text="🟢 = temporada ativa")
    return embed


def build_stats_embed(user: discord.Member, stats: dict, user_achievements: list[str]) -> discord.Embed:
    score        = stats.get("score", 0)
    total_solved = stats.get("total_solved", 0)
    total_secs   = stats.get("total_time_secs", 0)

    avg_str = _human_time(total_secs / total_solved) if total_solved > 0 else "—"
    lvl     = get_level_info(score)

    embed = discord.Embed(
        title=f"📊 Estatísticas — {user.display_name}",
        color=C_INFO,
        timestamp=_now(),
    )
    embed.set_thumbnail(url=user.display_avatar.url)

    embed.add_field(
        name=f"Nível {lvl['level']} — {lvl['name']} {lvl['icon']}",
        value=lvl["next_info"],
        inline=False,
    )
    embed.add_field(name="🏅 Pontuação",   value=f"**{score}** pts", inline=True)
    embed.add_field(name="🔍 Resolvidos",  value=str(total_solved),  inline=True)
    embed.add_field(name="⏱️ Tempo Médio", value=avg_str,            inline=True)

    if user_achievements:
        chunks, chunk = [], []
        for k in user_achievements:
            e, n, _ = ACHIEVEMENTS.get(k, ("❓", k, ""))
            chunk.append(f"{e} {n}")
            if len(chunk) == 4:
                chunks.append("  ·  ".join(chunk))
                chunk = []
        if chunk:
            chunks.append("  ·  ".join(chunk))

        embed.add_field(
            name=f"🏆 Conquistas ({len(user_achievements)}/{len(ACHIEVEMENTS)})",
            value="\n".join(chunks),
            inline=False,
        )
    else:
        embed.add_field(name="🏆 Conquistas", value="Nenhuma ainda. Resolva enigmas!", inline=False)

    return embed
