from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from utils.checks import is_admin
from discord.ext import commands

from utils.achievements import check_eligible
from utils.embeds import (
    build_audit_embed,
    build_cancelled_embed,
    build_enigma_embed,
    build_guess_log_embed,
    build_hint_embed,
    build_timeout_embed,
    build_winner_embed,
)
from utils.text_utils import _parse_answers, answers_match, normalize_text

if TYPE_CHECKING:
    from main import EnigmaBot

log = logging.getLogger("enigma_bot")

TIMEOUT_SECONDS = int(os.getenv("ENIGMA_TIMEOUT", 86400))
TIMEOUT_HOURS   = TIMEOUT_SECONDS / 3600



def _matches_any(user_input: str, answers: list[str]) -> bool:
    return any(answers_match(user_input, a) for a in answers)


def _task_error_callback(task: asyncio.Task) -> None:
    if not task.cancelled() and not task.exception() is None:
        log.exception("Exceção não tratada na task '%s':", task.get_name(), exc_info=task.exception())


class EnigmaModal(discord.ui.Modal, title="🔍 Criar Novo Enigma"):
    enigma_title = discord.ui.TextInput(
        label="Título do Enigma",
        placeholder="Ex: O Guardião do Tempo",
        min_length=3,
        max_length=100,
    )
    question = discord.ui.TextInput(
        label="Texto do Enigma",
        style=discord.TextStyle.paragraph,
        placeholder="Descreva o enigma...",
        min_length=10,
        max_length=1800,
    )
    answer = discord.ui.TextInput(
        label="Resposta(s) — separe alternativas com |",
        placeholder="Ex: espelho|reflexo|mirror",
        min_length=1,
        max_length=200,
    )
    image_url = discord.ui.TextInput(
        label="URL de Imagem (opcional)",
        placeholder="https://...",
        required=False,
        max_length=500,
    )

    def __init__(
        self,
        cog: EnigmaCog,
        target_channel: discord.TextChannel,
        points: int,
        max_tentativas: int,
        cooldown_minutos: int,
    ) -> None:
        super().__init__()
        self.cog              = cog
        self.target_channel   = target_channel
        self.points           = points
        self.max_tentativas   = max_tentativas
        self.cooldown_minutos = cooldown_minutos

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            guild_id = interaction.guild_id

            if guild_id in self.cog.active_enigmas:
                await interaction.response.send_message(
                    "❌ Já existe um enigma ativo. Use `/enigma_encerrar` primeiro.", ephemeral=True
                )
                return

            title    = self.enigma_title.value.strip()
            question = self.question.value.strip()
            raw_ans  = self.answer.value.strip()
            image    = self.image_url.value.strip() or None

            if image and not image.startswith(("http://", "https://")):
                image = None

            answers = _parse_answers(raw_ans)
            if not answers:
                await interaction.response.send_message(
                    "❌ Forneça ao menos uma resposta válida.", ephemeral=True
                )
                return

            created_at = time.time()

            enigma_id = await self.cog.bot.db.add_enigma(
                guild_id=guild_id,
                channel_id=self.target_channel.id,
                title=title,
                question=question,
                answer=raw_ans,
                image_url=image,
                points=self.points,
                max_attempts=self.max_tentativas,
                cooldown_minutes=self.cooldown_minutos,
                created_at=created_at,
            )

            self.cog._register_enigma(
                guild_id=guild_id,
                enigma_id=enigma_id,
                channel_id=self.target_channel.id,
                title=title,
                answers=answers,
                created_at=created_at,
                points=self.points,
                max_attempts=self.max_tentativas,
                cooldown_minutes=self.cooldown_minutos,
                remaining_seconds=TIMEOUT_SECONDS,
            )

            embed = build_enigma_embed(
                title, question, enigma_id, TIMEOUT_HOURS, image,
                self.points, self.max_tentativas,
            )
            await self.target_channel.send(embed=embed)

            # Auditoria
            await self.cog._send_audit(
                guild_id=guild_id,
                embed=build_audit_embed(
                    "Enigma Criado",
                    f"**{title}** (#{enigma_id}) publicado em {self.target_channel.mention}\n"
                    f"Pontos: **{self.points}** · "
                    f"Tentativas: **{'∞' if self.max_tentativas == 0 else self.max_tentativas}** · "
                    f"Cooldown: **{'—' if self.cooldown_minutos == 0 else f'{self.cooldown_minutos}min'}**\n"
                    f"Resposta(s): ||{raw_ans}||",
                    interaction.user,
                ),
            )

            if self.target_channel.id != interaction.channel_id:
                await interaction.response.send_message(
                    f"✅ Enigma publicado em {self.target_channel.mention}!", ephemeral=True
                )
            else:
                await interaction.response.send_message("✅ Enigma publicado!", ephemeral=True, delete_after=3)

        except Exception:
            log.exception("Erro em EnigmaModal.on_submit")
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ Ocorreu um erro ao criar o enigma.", ephemeral=True)

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        log.exception("Erro não tratado no EnigmaModal")
        if not interaction.response.is_done():
            await interaction.response.send_message("❌ Ocorreu um erro inesperado.", ephemeral=True)


class EncerrarView(discord.ui.View):
    def __init__(self, cog: EnigmaCog, guild_id: int, actor: discord.Member):
        super().__init__(timeout=30)
        self.cog      = cog
        self.guild_id = guild_id
        self.actor    = actor

    @discord.ui.button(label="Revelar Resposta", style=discord.ButtonStyle.danger)
    async def reveal(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self._finalize(interaction, reveal=True)
        self.stop()

    @discord.ui.button(label="Manter Oculto", style=discord.ButtonStyle.secondary)
    async def hide(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self._finalize(interaction, reveal=False)
        self.stop()

    async def _finalize(self, interaction: discord.Interaction, reveal: bool) -> None:
        try:
            enigma = self.cog.active_enigmas.get(self.guild_id)
            if not enigma:
                await interaction.response.edit_message(content="❌ Enigma já encerrado.", view=None)
                return

            enigma["timeout_task"].cancel()
            await self.cog.bot.db.mark_ended(enigma["id"], "cancelled")

            channel        = self.cog.bot.get_channel(enigma["channel_id"])
            answer_to_show = enigma["display_answer"] if reveal else None
            title          = enigma["title"]

            del self.cog.active_enigmas[self.guild_id]

            embed = build_cancelled_embed(title, answer_to_show)
            if channel:
                await channel.send(embed=embed)

            await self.cog._send_audit(
                guild_id=self.guild_id,
                embed=build_audit_embed(
                    "Enigma Encerrado Manualmente",
                    f"**{title}** encerrado. Resposta {'revelada' if reveal else 'ocultada'}.",
                    self.actor,
                ),
            )

            await interaction.response.edit_message(content="✅ Enigma encerrado.", view=None)

        except Exception:
            log.exception("Erro ao finalizar enigma via EncerrarView")
            if not interaction.response.is_done():
                await interaction.response.edit_message(content="❌ Erro ao encerrar.", view=None)


class EnigmaCog(commands.Cog, name="Enigma"):
    def __init__(self, bot: EnigmaBot) -> None:
        self.bot            = bot
        self.active_enigmas = bot.active_enigmas

    # Centraliza a criação do estado em memória + task de timeout
    def _register_enigma(
        self,
        guild_id: int,
        enigma_id: int,
        channel_id: int,
        title: str,
        answers: list[str],
        created_at: float,
        points: int,
        max_attempts: int,
        cooldown_minutes: int,
        remaining_seconds: float,
    ) -> None:
        timeout_task = asyncio.create_task(
            self._run_timeout(guild_id, enigma_id, remaining_seconds),
            name=f"timeout-{enigma_id}",
        )
        timeout_task.add_done_callback(_task_error_callback)

        self.active_enigmas[guild_id] = {
            "id":              enigma_id,
            "channel_id":      channel_id,
            "title":           title,
            "answers":         answers,
            "display_answer":  answers[0],
            "created_at":      created_at,
            "timeout_task":    timeout_task,
            "locked":          False,
            "hint_count":      0,
            "points":          points,
            "max_attempts":    max_attempts,
            "cooldown_minutes": cooldown_minutes,
            # {user_id: {"count": int, "reset_at": float | None}}
            "user_attempts":   {},
        }

    # ── /enigma_criar ─────────────────────────────────────────────────────────

    @app_commands.command(name="enigma_criar", description="Cria um novo enigma (Admin)")
    @is_admin()
    @app_commands.describe(
        canal="Canal onde o enigma será publicado (padrão: canal atual)",
        pontos="Pontos concedidos ao vencedor (1–100, padrão: 1)",
        tentativas="Máximo de tentativas por jogador via /decifrar (0 = ilimitado)",
        cooldown="Minutos para resetar as tentativas após esgotá-las (0 = sem reset)",
    )
    async def enigma_criar(
        self,
        interaction: discord.Interaction,
        canal: discord.TextChannel = None,
        pontos: app_commands.Range[int, 1, 100] = 1,
        tentativas: app_commands.Range[int, 0, 50] = 0,
        cooldown: app_commands.Range[int, 0, 1440] = 0,
    ) -> None:
        target = canal or interaction.channel
        await interaction.response.send_modal(
            EnigmaModal(self, target, pontos, tentativas, cooldown)
        )

    # ── /enigma_dica ──────────────────────────────────────────────────────────

    @app_commands.command(name="enigma_dica", description="Envia uma dica para o enigma ativo (Admin)")
    @is_admin()
    @app_commands.describe(dica="Texto da dica")
    async def enigma_dica(self, interaction: discord.Interaction, dica: str) -> None:
        try:
            enigma = self.active_enigmas.get(interaction.guild_id)

            if not enigma:
                await interaction.response.send_message("❌ Nenhum enigma ativo.", ephemeral=True)
                return
            if enigma["locked"]:
                await interaction.response.send_message("❌ Enigma já resolvido.", ephemeral=True)
                return

            enigma["hint_count"] += 1
            await self.bot.db.save_hint(enigma["id"], dica)

            channel = self.bot.get_channel(enigma["channel_id"])
            embed   = build_hint_embed(dica, enigma["title"])

            if channel and channel.id != interaction.channel_id:
                await channel.send(embed=embed)
                await interaction.response.send_message("✅ Dica enviada!", ephemeral=True)
            else:
                await interaction.response.send_message(embed=embed)

            await self._send_audit(
                guild_id=interaction.guild_id,
                embed=build_audit_embed(
                    "Dica Enviada",
                    f"Enigma **{enigma['title']}** · Dica #{enigma['hint_count']}: *{dica[:200]}*",
                    interaction.user,
                ),
            )

        except Exception:
            log.exception("Erro em /enigma_dica")
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ Erro ao enviar dica.", ephemeral=True)

    # ── /enigma_encerrar ──────────────────────────────────────────────────────

    @app_commands.command(name="enigma_encerrar", description="Encerra o enigma atual (Admin)")
    @is_admin()
    @app_commands.describe(revelar="Revelar a resposta? (padrão: Sim)")
    async def enigma_encerrar(self, interaction: discord.Interaction, revelar: bool = True) -> None:
        try:
            enigma = self.active_enigmas.get(interaction.guild_id)

            if not enigma:
                await interaction.response.send_message("❌ Nenhum enigma ativo.", ephemeral=True)
                return

            if revelar:
                enigma["timeout_task"].cancel()
                await self.bot.db.mark_ended(enigma["id"], "cancelled")

                channel        = self.bot.get_channel(enigma["channel_id"])
                answer_to_show = enigma["display_answer"]
                title          = enigma["title"]
                del self.active_enigmas[interaction.guild_id]

                embed = build_cancelled_embed(title, answer_to_show)
                if channel and channel.id != interaction.channel_id:
                    await channel.send(embed=embed)
                    await interaction.response.send_message("✅ Enigma encerrado.", ephemeral=True)
                else:
                    await interaction.response.send_message(embed=embed)

                await self._send_audit(
                    guild_id=interaction.guild_id,
                    embed=build_audit_embed(
                        "Enigma Encerrado Manualmente",
                        f"**{title}** encerrado. Resposta revelada.",
                        interaction.user,
                    ),
                )
            else:
                view = EncerrarView(self, interaction.guild_id, interaction.user)
                await interaction.response.send_message(
                    "⚠️ Deseja revelar a resposta ao encerrar?", view=view, ephemeral=True
                )

        except Exception:
            log.exception("Erro em /enigma_encerrar")
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ Erro ao encerrar enigma.", ephemeral=True)

    # ── /decifrar ─────────────────────────────────────────────────────────────

    @app_commands.command(name="decifrar", description="Envie sua resposta secreta para o enigma ativo")
    @app_commands.describe(resposta="Sua tentativa de resposta")
    async def decifrar(self, interaction: discord.Interaction, resposta: str) -> None:
        try:
            enigma = self.active_enigmas.get(interaction.guild_id)

            if not enigma:
                await interaction.response.send_message("Não há nenhum enigma ativo no momento.", ephemeral=True)
                return

            if enigma["locked"]:
                await interaction.response.send_message("Este enigma já foi resolvido.", ephemeral=True)
                return

            if interaction.channel_id != enigma["channel_id"]:
                ch = self.bot.get_channel(enigma["channel_id"])
                ref = ch.mention if ch else "o canal do enigma"
                await interaction.response.send_message(f"Use `/decifrar` em {ref}.", ephemeral=True)
                return

            # ── Verificação de tentativas ──────────────────────────────────
            user_id      = interaction.user.id
            max_attempts = enigma["max_attempts"]

            if max_attempts > 0:
                now          = time.time()
                attempt_data = enigma["user_attempts"].setdefault(
                    user_id, {"count": 0, "reset_at": None}
                )

                # Cooldown expirou → reseta contador
                if attempt_data["reset_at"] and now >= attempt_data["reset_at"]:
                    attempt_data["count"]    = 0
                    attempt_data["reset_at"] = None

                if attempt_data["count"] >= max_attempts:
                    cooldown_min = enigma["cooldown_minutes"]
                    if cooldown_min > 0 and attempt_data["reset_at"]:
                        ts = int(attempt_data["reset_at"])
                        await interaction.response.send_message(
                            f"❌ Tentativas esgotadas. Seu cooldown redefine <t:{ts}:R>.",
                            ephemeral=True,
                        )
                    else:
                        await interaction.response.send_message(
                            "❌ Você esgotou suas tentativas neste enigma.", ephemeral=True
                        )
                    return

                attempt_data["count"] += 1

                # Se acabou de esgotar e há cooldown, marca o reset
                if attempt_data["count"] >= max_attempts and enigma["cooldown_minutes"] > 0:
                    attempt_data["reset_at"] = now + enigma["cooldown_minutes"] * 60

            # ── Valida resposta ────────────────────────────────────────────
            correct = _matches_any(resposta, enigma["answers"])

            if correct:
                await interaction.response.send_message(
                    "✅ Resposta enviada! Aguarde a confirmação.", ephemeral=True
                )
            else:
                remaining_msg = ""
                if max_attempts > 0:
                    used      = enigma["user_attempts"][user_id]["count"]
                    remaining = max_attempts - used
                    remaining_msg = f" ({remaining} tentativa{'s' if remaining != 1 else ''} restante{'s' if remaining != 1 else ''})"
                await interaction.response.send_message(
                    f"❌ Resposta incorreta. Continue tentando!{remaining_msg}", ephemeral=True
                )

            # ── Log no canal de registro ───────────────────────────────────
            log_channel_id = await self.bot.db.get_log_channel(interaction.guild_id)
            if log_channel_id:
                log_channel    = self.bot.get_channel(log_channel_id)
                enigma_channel = self.bot.get_channel(enigma["channel_id"])
                if log_channel and enigma_channel:
                    try:
                        guess_embed = build_guess_log_embed(
                            interaction.user, resposta, correct, enigma["title"], enigma_channel
                        )
                        await log_channel.send(embed=guess_embed)
                    except discord.Forbidden:
                        log.warning("Sem permissão para enviar no canal de log %s", log_channel_id)

            if correct:
                await self._process_win(interaction.user, interaction.guild, enigma)

        except Exception:
            log.exception("Erro em /decifrar")
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ Ocorreu um erro. Tente novamente.", ephemeral=True)

    # ── Lógica de vitória ─────────────────────────────────────────────────────

    async def _process_win(
        self, user: discord.Member, guild: discord.Guild, enigma: dict
    ) -> None:
        if enigma["locked"]:
            return

        enigma["locked"] = True
        enigma["timeout_task"].cancel()

        solved_at     = time.time()
        time_to_solve = solved_at - enigma["created_at"]
        hint_count    = enigma["hint_count"]
        points        = enigma["points"]

        await self.bot.db.mark_solved(enigma["id"], user.id, solved_at, time_to_solve)
        updated_stats = await self.bot.db.record_solve(user.id, guild.id, time_to_solve, points)

        eligible_keys    = check_eligible(updated_stats["total_solved"], time_to_solve, hint_count)
        new_achievements = []
        for key in eligible_keys:
            if await self.bot.db.award_achievement(user.id, guild.id, key):
                new_achievements.append(key)

        title          = enigma["title"]
        display_answer = enigma["display_answer"]
        channel        = self.bot.get_channel(enigma["channel_id"])

        del self.active_enigmas[guild.id]

        if channel:
            embed = build_winner_embed(user, display_answer, time_to_solve, title, points, new_achievements)
            await channel.send(embed=embed)

        await self._send_audit(
            guild_id=guild.id,
            embed=build_audit_embed(
                "Enigma Resolvido",
                f"**{title}** resolvido por {user.mention} em "
                f"{int(time_to_solve)}s · **+{points}** pts",
            ),
        )

    # ── Timeout ───────────────────────────────────────────────────────────────

    async def _run_timeout(self, guild_id: int, enigma_id: int, seconds: float) -> None:
        try:
            await asyncio.sleep(max(seconds, 0))

            enigma = self.active_enigmas.get(guild_id)
            if not enigma or enigma["id"] != enigma_id:
                return

            await self.bot.db.mark_ended(enigma_id, "expired")
            channel = self.bot.get_channel(enigma["channel_id"])
            title   = enigma["title"]
            answer  = enigma["display_answer"]

            del self.active_enigmas[guild_id]

            if channel:
                embed = build_timeout_embed(answer, title)
                await channel.send(embed=embed)

            await self._send_audit(
                guild_id=guild_id,
                embed=build_audit_embed("Enigma Expirado", f"**{title}** expirou sem vencedor."),
            )

        except asyncio.CancelledError:
            pass
        except Exception:
            log.exception("Erro no timeout do enigma %s", enigma_id)

    # ── Utilitário de auditoria ───────────────────────────────────────────────

    async def _send_audit(self, guild_id: int, embed: discord.Embed) -> None:
        try:
            channel_id = await self.bot.db.get_log_channel(guild_id)
            if not channel_id:
                return
            channel = self.bot.get_channel(channel_id)
            if channel:
                await channel.send(embed=embed)
        except Exception:
            log.warning("Falha ao enviar log de auditoria para guild %s", guild_id)

    # ── Error handler ─────────────────────────────────────────────────────────

    async def cog_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        if isinstance(error, (app_commands.MissingPermissions, app_commands.CheckFailure)):
            msg = "🔒 Você precisa da permissão **Gerenciar Servidor**."
        elif isinstance(error, app_commands.RangeError):
            msg = "❌ Valor fora do intervalo permitido."
        else:
            log.exception("Erro de app_command em EnigmaCog: %s", error)
            msg = "❌ Ocorreu um erro inesperado."

        if not interaction.response.is_done():
            await interaction.response.send_message(msg, ephemeral=True)
        else:
            await interaction.followup.send(msg, ephemeral=True)


async def setup(bot: EnigmaBot) -> None:
    await bot.add_cog(EnigmaCog(bot))
