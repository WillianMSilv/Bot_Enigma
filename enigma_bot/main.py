import logging
import os
import time

import discord
from discord.ext import commands
from dotenv import load_dotenv

from database import Database
from utils.text_utils import _parse_answers

load_dotenv()

TOKEN    = os.getenv("DISCORD_TOKEN")
GUILD_ID = os.getenv("GUILD_ID")

if not TOKEN:
    raise ValueError("DISCORD_TOKEN não encontrado no .env")

TIMEOUT_SECONDS = int(os.getenv("ENIGMA_TIMEOUT", 86400))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("enigma_bot")


class EnigmaBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True

        super().__init__(command_prefix=commands.when_mentioned, intents=intents, help_command=None)

        self.db: Database = Database()
        self.active_enigmas: dict[int, dict] = {}

    async def setup_hook(self) -> None:
        await self.db.initialize()
        log.info("Banco de dados inicializado.")

        for cog in ["cogs.enigma", "cogs.stats", "cogs.seasons", "cogs.admin"]:
            await self.load_extension(cog)
            log.info("Cog carregado: %s", cog)

        if GUILD_ID:
            guild_obj = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=guild_obj)
            synced = await self.tree.sync(guild=guild_obj)
            log.info("Slash commands sincronizados para %s (%d comando(s)).", GUILD_ID, len(synced))
        else:
            synced = await self.tree.sync()
            log.info("Slash commands globais sincronizados (%d comando(s)).", len(synced))

    async def on_ready(self) -> None:
        log.info("Bot online: %s (ID: %s)", self.user, self.user.id)
        await self.change_presence(
            activity=discord.Activity(type=discord.ActivityType.watching, name="🔍 enigmas")
        )
        await self._recover_active_enigmas()

    async def _recover_active_enigmas(self) -> None:
        """
        Recupera enigmas que estavam ativos antes do bot reiniciar.
        Para cada um, recalcula o tempo restante e recria a task de timeout.
        Enigmas que já expiraram durante o downtime são encerrados silenciosamente.
        """
        enigma_cog = self.cogs.get("Enigma")
        if not enigma_cog:
            log.warning("Cog 'Enigma' não encontrado durante recuperação.")
            return

        active_rows = await self.db.get_active_enigmas()
        if not active_rows:
            return

        now       = time.time()
        recovered = 0
        expired   = 0

        for row in active_rows:
            guild_id   = row["guild_id"]
            created_at = row["created_at"]
            remaining  = (created_at + TIMEOUT_SECONDS) - now

            if remaining <= 0:
                # Expirou enquanto o bot estava offline
                await self.db.mark_ended(row["id"], "expired")
                channel = self.get_channel(row["channel_id"])
                if channel:
                    try:
                        from utils.embeds import build_timeout_embed
                        answers = _parse_answers(row["answer"])
                        await channel.send(embed=build_timeout_embed(answers[0], row["title"]))
                    except Exception:
                        log.warning("Falha ao notificar timeout do enigma #%s", row["id"])
                expired += 1
                continue

            if guild_id in self.active_enigmas:
                log.warning(
                    "Guild %s já tem enigma ativo em memória ao recuperar #%s — ignorado.",
                    guild_id, row["id"],
                )
                continue

            answers = _parse_answers(row["answer"])
            enigma_cog._register_enigma(
                guild_id=guild_id,
                enigma_id=row["id"],
                channel_id=row["channel_id"],
                title=row["title"],
                answers=answers,
                created_at=created_at,
                points=row["points"],
                max_attempts=row["max_attempts"],
                cooldown_minutes=row["cooldown_minutes"],
                remaining_seconds=remaining,
            )
            recovered += 1

        if recovered or expired:
            log.info(
                "Recuperação: %d enigma(s) reativado(s), %d expirado(s) durante downtime.",
                recovered, expired,
            )

    async def on_guild_join(self, guild: discord.Guild) -> None:
        log.info("Entrou no servidor: %s (ID: %s)", guild.name, guild.id)


def main() -> None:
    EnigmaBot().run(TOKEN, log_handler=None)


if __name__ == "__main__":
    main()
