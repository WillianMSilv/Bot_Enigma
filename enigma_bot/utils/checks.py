import discord
from discord import app_commands

ADMIN_ROLE_ID = 1435029625406361732


def is_admin():
    async def predicate(interaction: discord.Interaction) -> bool:
        if interaction.guild is None:
            return False
        if interaction.user.guild_permissions.manage_guild:
            return True
        if any(r.id == ADMIN_ROLE_ID for r in interaction.user.roles):
            return True
        return False
    return app_commands.check(predicate)
