from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from utils.checks import is_admin
from discord.ext import commands

from utils.achievements import ACHIEVEMENTS
from utils.embeds import build_audit_embed

if TYPE_CHECKING:
    from main import EnigmaBot

log = logging.getLogger("enigma_bot")


async def achievement_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    return [
        app_commands.Choice(name=f"{data[0]} {data[1]}", value=key)
        for key, data in ACHIEVEMENTS.items()
        if current.lower() in key.lower() or current.lower() in data[1].lower()
    ][:25]


class AdminCog(commands.Cog, name="Admin"):
    def __init__(self, bot: EnigmaBot) -> None:
        self.bot = bot

    async def _send_audit(self, guild_id: int, embed: discord.Embed) -> None:
        try:
            channel_id = await self.bot.db.get_log_channel(guild_id)
            if not channel_id:
                return
            channel = self.bot.get_channel(channel_id)
            if channel:
                await channel.send(embed=embed)
        except Exception:
            log.warning("Falha ao enviar auditoria para guild %s", guild_id)

    # ── /definirregistro ──────────────────────────────────────────────────────

    @app_commands.command(
        name="definirregistro",
        description="Define o canal de registro de tentativas e auditoria (Admin)",
    )
    @is_admin()
    @app_commands.describe(canal="Canal que receberá todos os registros e auditorias")
    async def definir_registro(self, interaction: discord.Interaction, canal: discord.TextChannel) -> None:
        try:
            await self.bot.db.set_log_channel(interaction.guild_id, canal.id)
            await interaction.response.send_message(
                f"✅ Canal de registro definido como {canal.mention}.\n"
                "Tentativas de resposta, auditoria de pontos e eventos de enigmas serão registrados lá.",
                ephemeral=True,
            )
        except Exception:
            log.exception("Erro em /definirregistro")
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ Erro ao salvar configuração.", ephemeral=True)

    # ── /darpontos ────────────────────────────────────────────────────────────

    @app_commands.command(name="darpontos", description="Adiciona ou remove pontos de um usuário (Admin)")
    @is_admin()
    @app_commands.describe(
        usuario="Usuário alvo",
        quantidade="Pontos a adicionar (negativo para remover — mínimo resultante: 0)",
    )
    async def dar_pontos(
        self, interaction: discord.Interaction, usuario: discord.Member, quantidade: int
    ) -> None:
        try:
            if quantidade == 0:
                await interaction.response.send_message("❌ A quantidade não pode ser zero.", ephemeral=True)
                return

            await self.bot.db.get_or_create_player(usuario.id, interaction.guild_id)
            stats = await self.bot.db.adjust_points(usuario.id, interaction.guild_id, quantidade)

            sinal = "+" if quantidade > 0 else ""
            await interaction.response.send_message(
                f"✅ {sinal}{quantidade} pontos aplicados a {usuario.mention}.\n"
                f"Score atual: **{stats['score']}** pts",
                ephemeral=True,
            )

            await self._send_audit(
                guild_id=interaction.guild_id,
                embed=build_audit_embed(
                    "Pontos Ajustados",
                    f"{sinal}{quantidade} pts para {usuario.mention} · Score atual: **{stats['score']}**",
                    interaction.user,
                ),
            )

        except Exception:
            log.exception("Erro em /darpontos")
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ Erro ao ajustar pontos.", ephemeral=True)

    # ── /darconquista ─────────────────────────────────────────────────────────

    @app_commands.command(name="darconquista", description="Concede uma conquista a um usuário (Admin)")
    @is_admin()
    @app_commands.describe(usuario="Usuário alvo", conquista="Conquista a conceder")
    @app_commands.autocomplete(conquista=achievement_autocomplete)
    async def dar_conquista(
        self, interaction: discord.Interaction, usuario: discord.Member, conquista: str
    ) -> None:
        try:
            if conquista not in ACHIEVEMENTS:
                await interaction.response.send_message("❌ Conquista inválida.", ephemeral=True)
                return

            awarded        = await self.bot.db.award_achievement(usuario.id, interaction.guild_id, conquista)
            emoji, name, _ = ACHIEVEMENTS[conquista]

            if awarded:
                await interaction.response.send_message(
                    f"✅ Conquista **{emoji} {name}** concedida a {usuario.mention}.", ephemeral=True
                )
                await self._send_audit(
                    guild_id=interaction.guild_id,
                    embed=build_audit_embed(
                        "Conquista Concedida",
                        f"{emoji} **{name}** → {usuario.mention}",
                        interaction.user,
                    ),
                )
            else:
                await interaction.response.send_message(
                    f"❌ {usuario.mention} já possui essa conquista.", ephemeral=True
                )

        except Exception:
            log.exception("Erro em /darconquista")
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ Erro ao conceder conquista.", ephemeral=True)

    # ── /removerconquista ─────────────────────────────────────────────────────

    @app_commands.command(name="removerconquista", description="Remove uma conquista de um usuário (Admin)")
    @is_admin()
    @app_commands.describe(usuario="Usuário alvo", conquista="Conquista a remover")
    @app_commands.autocomplete(conquista=achievement_autocomplete)
    async def remover_conquista(
        self, interaction: discord.Interaction, usuario: discord.Member, conquista: str
    ) -> None:
        try:
            if conquista not in ACHIEVEMENTS:
                await interaction.response.send_message("❌ Conquista inválida.", ephemeral=True)
                return

            removed        = await self.bot.db.remove_achievement(usuario.id, interaction.guild_id, conquista)
            emoji, name, _ = ACHIEVEMENTS[conquista]

            if removed:
                await interaction.response.send_message(
                    f"✅ Conquista **{emoji} {name}** removida de {usuario.mention}.", ephemeral=True
                )
                await self._send_audit(
                    guild_id=interaction.guild_id,
                    embed=build_audit_embed(
                        "Conquista Removida",
                        f"{emoji} **{name}** removida de {usuario.mention}",
                        interaction.user,
                    ),
                )
            else:
                await interaction.response.send_message(
                    f"❌ {usuario.mention} não possui essa conquista.", ephemeral=True
                )

        except Exception:
            log.exception("Erro em /removerconquista")
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ Erro ao remover conquista.", ephemeral=True)

    async def cog_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        if isinstance(error, (app_commands.MissingPermissions, app_commands.CheckFailure)):
            msg = "🔒 Você precisa da permissão **Gerenciar Servidor**."
        else:
            log.exception("Erro de app_command em AdminCog: %s", error)
            msg = "❌ Ocorreu um erro inesperado."

        if not interaction.response.is_done():
            await interaction.response.send_message(msg, ephemeral=True)
        else:
            await interaction.followup.send(msg, ephemeral=True)


async def setup(bot: EnigmaBot) -> None:
    await bot.add_cog(AdminCog(bot))
