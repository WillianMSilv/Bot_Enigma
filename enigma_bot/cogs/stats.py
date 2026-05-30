from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from utils.embeds import build_ranking_embed, build_stats_embed

if TYPE_CHECKING:
    from main import EnigmaBot

log = logging.getLogger("enigma_bot")


class StatsCog(commands.Cog, name="Stats"):
    def __init__(self, bot: EnigmaBot) -> None:
        self.bot = bot

    @app_commands.command(name="ranking", description="Exibe o ranking global de pontuação")
    async def ranking(self, interaction: discord.Interaction) -> None:
        try:
            await interaction.response.defer()
            entries = await self.bot.db.get_ranking(interaction.guild_id)
            embed   = build_ranking_embed(entries, interaction.guild.name)
            await interaction.followup.send(embed=embed)
        except Exception:
            log.exception("Erro em /ranking")
            await interaction.followup.send("❌ Não foi possível carregar o ranking.", ephemeral=True)

    @app_commands.command(name="estatisticas", description="Exibe estatísticas de um jogador")
    @app_commands.describe(usuario="Deixe vazio para ver as suas próprias")
    async def estatisticas(
        self, interaction: discord.Interaction, usuario: discord.Member = None
    ) -> None:
        try:
            await interaction.response.defer()
            target       = usuario or interaction.user
            stats        = await self.bot.db.get_player_stats(target.id, interaction.guild_id)
            achievements = await self.bot.db.get_achievements(target.id, interaction.guild_id)
            embed        = build_stats_embed(target, stats, achievements)
            await interaction.followup.send(embed=embed)
        except Exception:
            log.exception("Erro em /estatisticas")
            await interaction.followup.send("❌ Não foi possível carregar as estatísticas.", ephemeral=True)

    async def cog_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        log.exception("Erro de app_command em StatsCog: %s", error)
        msg = "❌ Ocorreu um erro inesperado."
        if not interaction.response.is_done():
            await interaction.response.send_message(msg, ephemeral=True)
        else:
            await interaction.followup.send(msg, ephemeral=True)


async def setup(bot: EnigmaBot) -> None:
    await bot.add_cog(StatsCog(bot))
