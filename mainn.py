
import os
import io
import re
import html
import zipfile
import discord

from discord.ext import commands
from discord import app_commands

# =====================================
# VΛLTRIX HTML - CONFIGURACIÓN
# =====================================

TOKEN = os.getenv("DISCORD_TOKEN", "").strip()

GUILD_ID = 1419519314226319472
TICKET_CATEGORY_ID = 1578874570453025008
VIP_ROLE_ID = 1578874887265853443

COLOR = 0xD93648

intents = discord.Intents.default()
intents.guilds = True
intents.members = True

bot = commands.Bot(
    command_prefix="!",
    intents=intents
)

tree = bot.tree


# =====================================
# UTILIDADES
# =====================================

def safe_name(value):
    value = re.sub(r"[^a-zA-Z0-9_-]", "-", value)
    return value[:40] or "valtrix-page"


def create_page(title, description, vip=False):
    safe_title = html.escape(title)
    safe_description = html.escape(description)

    page = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{safe_title}</title>
<style>
* {{ box-sizing: border-box; }}
body {{
    margin: 0;
    min-height: 100vh;
    display: grid;
    place-items: center;
    padding: 24px;
    background: #101010;
    color: #ffffff;
    font-family: Arial, sans-serif;
}}
main {{
    width: min(650px, 100%);
    padding: 42px 28px;
    border: 1px solid #383838;
    border-radius: 20px;
    background: #191919;
    text-align: center;
}}
h1 {{ color: #e04455; }}
p {{ color: #cccccc; line-height: 1.7; }}
footer {{
    margin-top: 35px;
    color: #888888;
    font-size: 12px;
}}
</style>
</head>
<body>
<main>
<h1>{safe_title}</h1>
<p>{safe_description}</p>
<footer>Powered by VΛLTRIX HTML</footer>
</main>
</body>
</html>
"""

    memory = io.BytesIO()

    with zipfile.ZipFile(
        memory,
        "w",
        zipfile.ZIP_DEFLATED
    ) as archive:
        archive.writestr("index.html", page)
        archive.writestr(
            "README.txt",
            "Página HTML creada con VΛLTRIX HTML."
        )

    memory.seek(0)

    return discord.File(
        memory,
        filename="VALTRIX-HTML.zip"
    )


# =====================================
# MODAL DEL GENERADOR
# =====================================

class PageModal(discord.ui.Modal):
    def __init__(self, vip=False):
        super().__init__(title="VΛLTRIX HTML BUILDER")
        self.vip = vip

        self.page_title = discord.ui.TextInput(
            label="Título de tu página",
            placeholder="Mi página web",
            max_length=70
        )

        self.description = discord.ui.TextInput(
            label="Descripción",
            placeholder="Escribe el contenido de tu página",
            style=discord.TextStyle.paragraph,
            max_length=1000
        )

        self.add_item(self.page_title)
        self.add_item(self.description)

    async def on_submit(self, interaction):
        file = create_page(
            self.page_title.value,
            self.description.value,
            self.vip
        )

        await interaction.response.send_message(
            "✅ Tu página HTML está lista.",
            file=file,
            ephemeral=True
        )


# =====================================
# TICKET
# =====================================

async def create_ticket(interaction, vip=False):
    guild = interaction.guild

    if guild is None:
        return await interaction.response.send_message(
            "Este botón solo funciona en el servidor.",
            ephemeral=True
        )

    if vip:
        role = guild.get_role(VIP_ROLE_ID)

        if role is None or role not in interaction.user.roles:
            return await interaction.response.send_message(
                "👑 Necesitas el rol VIP PLUS.",
                ephemeral=True
            )

    category = guild.get_channel(TICKET_CATEGORY_ID)

    if not isinstance(category, discord.CategoryChannel):
        return await interaction.response.send_message(
            "No encuentro la categoría de tickets.",
            ephemeral=True
        )

    existing = discord.utils.get(
        category.text_channels,
        topic=f"valtrix-owner:{interaction.user.id}"
    )

    if existing:
        return await interaction.response.send_message(
            f"Ya tienes un ticket: {existing.mention}",
            ephemeral=True
        )

    await interaction.response.defer(ephemeral=True)

    bot_member = guild.me

    overwrites = {
        guild.default_role:
            discord.PermissionOverwrite(
                view_channel=False
            ),
        interaction.user:
            discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                attach_files=True
            ),
        bot_member:
            discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                manage_channels=True
            )
    }

    channel = await guild.create_text_channel(
        name=f"html-{safe_name(interaction.user.name)}",
        category=category,
        overwrites=overwrites,
        topic=f"valtrix-owner:{interaction.user.id}"
    )

    await channel.send(
        content=interaction.user.mention,
        embed=discord.Embed(
            title="VΛLTRIX HTML",
            description=(
                "🌐 **HTML & PAGE BUILDER**\n\n"
                "Pulsa START para crear tu página HTML.\n\n"
                f"Servicio: {'👑 VIP PLUS' if vip else '🌐 NORMAL'}"
            ),
            color=COLOR
        ),
        view=StartView(vip)
    )

    await interaction.followup.send(
        f"✅ Ticket creado: {channel.mention}",
        ephemeral=True
    )


# =====================================
# PANEL PRINCIPAL
# =====================================

class MainPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Copiar página",
        emoji="🌐",
        style=discord.ButtonStyle.danger,
        custom_id="valtrix:normal"
    )
    async def normal(self, interaction, button):
        await create_ticket(interaction, False)

    @discord.ui.button(
        label="COPY ALL • VIP PLUS",
        emoji="👑",
        style=discord.ButtonStyle.primary,
        custom_id="valtrix:vip"
    )
    async def vip(self, interaction, button):
        await create_ticket(interaction, True)


# =====================================
# START
# =====================================

class StartView(discord.ui.View):
    def __init__(self, vip=False):
        super().__init__(timeout=None)
        self.vip = vip

    @discord.ui.button(
        label="START",
        emoji="🚀",
        style=discord.ButtonStyle.success,
        custom_id="valtrix:start"
    )
    async def start(self, interaction, button):
        await interaction.response.send_modal(
            PageModal(self.vip)
        )


# =====================================
# COMANDO /PNL
# =====================================

@tree.command(
    name="pnl",
    description="Publicar el panel VΛLTRIX HTML",
    guild=discord.Object(id=GUILD_ID)
)
@app_commands.checks.has_permissions(administrator=True)
async def pnl(interaction: discord.Interaction):
    embed = discord.Embed(
        title="VΛLTRIX HTML",
        description=(
            "🌐 **HTML & PAGE BUILDER**\n\n"
            "Selecciona tu servicio:\n\n"
            "🔴 **Copiar página**\n"
            "Servicio normal.\n\n"
            "👑 **COPY ALL • VIP PLUS**\n"
            "Acceso exclusivo VIP PLUS.\n\n"
            "Los archivos se entregan de forma privada.\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "Powered by VΛLTRIX"
        ),
        color=COLOR
    )

    embed.set_footer(
        text="VΛLTRIX HTML • Premium System"
    )

    await interaction.response.defer(ephemeral=True)

    try:
        await interaction.channel.send(
            embed=embed,
            view=MainPanel()
        )

        await interaction.followup.send(
            "✅ Panel publicado.",
            ephemeral=True
        )

    except discord.Forbidden:
        await interaction.followup.send(
            "❌ Necesito permisos para enviar mensajes y enlaces.",
            ephemeral=True
        )


# =====================================
# ERRORES
# =====================================

@pnl.error
async def pnl_error(interaction, error):
    if isinstance(error, app_commands.MissingPermissions):
        message = "❌ Necesitas permisos de administrador."
    else:
        message = "❌ Ocurrió un error al ejecutar /pnl."
        print(repr(error))

    if interaction.response.is_done():
        await interaction.followup.send(
            message,
            ephemeral=True
        )
    else:
        await interaction.response.send_message(
            message,
            ephemeral=True
        )


# =====================================
# INICIO Y SINCRONIZACIÓN
# =====================================

@bot.event
async def on_ready():
    bot.add_view(MainPanel())
    bot.add_view(StartView(False))
    bot.add_view(StartView(True))

    guild = discord.Object(id=GUILD_ID)

    try:
        synced = await tree.sync(guild=guild)

        print(f"Conectado como {bot.user}")
        print(f"Comandos registrados: {len(synced)}")

        for command in synced:
            print(f"/{command.name}")

        print("VΛLTRIX HTML está funcionando.")

    except Exception as error:
        print(f"Error sincronizando: {error!r}")


if not TOKEN:
    raise RuntimeError(
        "Configura DISCORD_TOKEN en las variables de Railway."
    )

bot.run(TOKEN)
      
