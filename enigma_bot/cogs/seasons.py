from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from utils.checks import is_admin
from discord.ext import commands

from utils.embeds import build_season_ranking_embed, build_seasons_list_embed

if TYPE_CHECKING:
    from main import EnigmaBot

log = logging.getLogger("enigma_bot")


class SeasonsCog(commands.Cog, name="Seasons"):
    def __init__(self, bot: EnigmaBot) -> None:
        self.bot = bot

    @app_commands.command(name="criarranking", description="Cria e ativa um novo ranking de temporada (Admin)")
    @is_admin()
    @app_commands.describe(nome="Nome único para esta temporada")
    async def criar_ranking(self, interaction: discord.Interaction, nome: str) -> None:
        try:
            await interaction.response.defer(ephemeral=True)
            season_id = await self.bot.db.create_season(interaction.guild_id, nome, time.time())

            if season_id is None:
                await interaction.followup.send(
                    f"❌ Já existe um ranking com o nome **{nome}**.", ephemeral=True
                )
                return

            await self.bot.db.set_active_season(interaction.guild_id, season_id)
            await interaction.followup.send(
                f"✅ Ranking **{nome}** criado e ativado!\n"
                "Pontos ganhos a partir de agora contam nesta temporada.",
                ephemeral=True,
            )
        except Exception:
            log.exception("Erro em /criarranking")
            await interaction.followup.send("❌ Erro ao criar ranking.", ephemeral=True)

    @app_commands.command(name="deletarranking", description="Deleta um ranking de temporada (Admin)")
    @is_admin()
    @app_commands.describe(nome="Nome exato do ranking a deletar")
    async def deletar_ranking(self, interaction: discord.Interaction, nome: str) -> None:
        try:
            await interaction.response.defer(ephemeral=True)
            deleted = await self.bot.db.delete_season(interaction.guild_id, nome)

            if not deleted:
                await interaction.followup.send(
                    f"❌ Não encontrei um ranking com o nome **{nome}**.", ephemeral=True
                )
                return

            await interaction.followup.send(f"🗑️ Ranking **{nome}** deletado.", ephemeral=True)
        except Exception:
            log.exception("Erro em /deletarranking")
            await interaction.followup.send("❌ Erro ao deletar ranking.", ephemeral=True)

    @app_commands.command(name="rankingseason", description="Exibe o ranking de uma temporada específica")
    @app_commands.describe(nome="Nome da temporada")
    async def ranking_season(self, interaction: discord.Interaction, nome: str) -> None:
        try:
            await interaction.response.defer()
            season = await self.bot.db.get_season_by_name(interaction.guild_id, nome)

            if not season:
                await interaction.followup.send(
                    f"❌ Não encontrei um ranking com o nome **{nome}**.", ephemeral=True
                )
                return

            entries = await self.bot.db.get_season_ranking(season["id"])
            embed   = build_season_ranking_embed(entries, nome, interaction.guild.name)
            await interaction.followup.send(embed=embed)
        except Exception:
            log.exception("Erro em /rankingseason")
            await interaction.followup.send("❌ Erro ao carregar ranking.", ephemeral=True)

    @app_commands.command(name="temporadas", description="Lista todos os rankings do servidor")
    async def temporadas(self, interaction: discord.Interaction) -> None:
        try:
            await interaction.response.defer()
            seasons = await self.bot.db.get_seasons(interaction.guild_id)
            active  = await self.bot.db.get_active_season(interaction.guild_id)
            embed   = build_seasons_list_embed(seasons, active, interaction.guild.name)
            await interaction.followup.send(embed=embed)
        except Exception:
            log.exception("Erro em /temporadas")
            await interaction.followup.send("❌ Erro ao carregar temporadas.", ephemeral=True)

    async def cog_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        if isinstance(error, (app_commands.MissingPermissions, app_commands.CheckFailure)):
            msg = "🔒 Você precisa da permissão **Gerenciar Servidor**."
        else:
            log.exception("Erro de app_command em SeasonsCog: %s", error)
            msg = "❌ Ocorreu um erro inesperado."

        if not interaction.response.is_done():
            await interaction.response.send_message(msg, ephemeral=True)
        else:
            await interaction.followup.send(msg, ephemeral=True)


async def setup(bot: EnigmaBot) -> None:
    await bot.add_cog(SeasonsCog(bot))
