import os
import io
import re
import html
import zipfile
import logging

import discord
from discord.ext import commands
from discord import app_commands

# VΛLTRIX HTML — configuración
TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
GUILD_ID = 1419519314226319472
TICKET_CATEGORY_ID = 1578874570453025008
VIP_ROLE_ID = 1578874887265853443
COLOR = 0xD93648

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
)
log = logging.getLogger("valtrix")

if not TOKEN:
    raise RuntimeError("Falta la variable DISCORD_TOKEN en Railway.")

intents = discord.Intents.default()
intents.guilds = True
intents.members = True


def safe_name(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9_-]+", "-", value.lower()).strip("-")
    return value[:40] or "valtrix-page"


def create_page(title: str, description: str) -> discord.File:
    safe_title = html.escape(title)
    safe_description = html.escape(description)
    page = f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{safe_title}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;background:#101010;color:#fff;font-family:Arial,sans-serif}}
main{{width:min(650px,100%);padding:42px 28px;border:1px solid #383838;border-radius:20px;background:#191919;text-align:center}}
h1{{color:#e04455}}p{{color:#ccc;line-height:1.7;overflow-wrap:anywhere}}footer{{margin-top:35px;color:#888;font-size:12px}}
</style>
</head>
<body><main><h1>{safe_title}</h1><p>{safe_description}</p><footer>Powered by VΛLTRIX HTML</footer></main></body>
</html>"""
    memory = io.BytesIO()
    with zipfile.ZipFile(memory, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("index.html", page)
        archive.writestr("README.txt", "Página HTML creada con VΛLTRIX HTML.")
    memory.seek(0)
    return discord.File(memory, filename="VALTRIX-HTML.zip")


class PageModal(discord.ui.Modal, title="VΛLTRIX HTML BUILDER"):
    def __init__(self):
        super().__init__(timeout=300)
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

    async def on_submit(self, interaction: discord.Interaction):
        try:
            file = create_page(self.page_title.value, self.description.value)
            await interaction.response.send_message(
                "✅ Tu página HTML está lista.",
                file=file,
                ephemeral=True
            )
        except Exception:
            log.exception("Error creando el ZIP")
            message = "❌ No pude generar el archivo. Inténtalo de nuevo."
            if interaction.response.is_done():
                await interaction.followup.send(message, ephemeral=True)
            else:
                await interaction.response.send_message(message, ephemeral=True)


class StartButton(discord.ui.Button):
    def __init__(self, vip: bool):
        self.vip = vip
        super().__init__(
            label="START",
            emoji="🚀",
            style=discord.ButtonStyle.success,
            custom_id=f"valtrix:start:{'vip' if vip else 'normal'}"
        )

    async def callback(self, interaction: discord.Interaction):
        if self.vip:
            role = interaction.guild.get_role(VIP_ROLE_ID) if interaction.guild else None
            if role is None or not isinstance(interaction.user, discord.Member) or role not in interaction.user.roles:
                return await interaction.response.send_message(
                    "👑 Necesitas el rol VIP PLUS.", ephemeral=True
                )
        await interaction.response.send_modal(PageModal())


class StartView(discord.ui.View):
    def __init__(self, vip: bool = False):
        super().__init__(timeout=None)
        self.add_item(StartButton(vip))


async def create_ticket(interaction: discord.Interaction, vip: bool = False):
    guild = interaction.guild
    if guild is None or not isinstance(interaction.user, discord.Member):
        return await interaction.response.send_message(
            "Este botón solo funciona dentro del servidor.", ephemeral=True
        )

    if vip:
        role = guild.get_role(VIP_ROLE_ID)
        if role is None or role not in interaction.user.roles:
            return await interaction.response.send_message(
                "👑 Necesitas el rol VIP PLUS.", ephemeral=True
            )

    category = guild.get_channel(TICKET_CATEGORY_ID)
    if not isinstance(category, discord.CategoryChannel):
        return await interaction.response.send_message(
            "❌ No encuentro la categoría de tickets. Revisa TICKET_CATEGORY_ID.",
            ephemeral=True
        )

    topic = f"valtrix-owner:{interaction.user.id}"
    existing = discord.utils.get(category.text_channels, topic=topic)
    if existing:
        return await interaction.response.send_message(
            f"Ya tienes un ticket abierto: {existing.mention}", ephemeral=True
        )

    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        bot_member = guild.me
        if bot_member is None and bot.user is not None:
            bot_member = guild.get_member(bot.user.id)
        if bot_member is None:
            bot_member = await guild.fetch_member(bot.user.id)

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(
                view_channel=True, send_messages=True,
                read_message_history=True, attach_files=True
            ),
            bot_member: discord.PermissionOverwrite(
                view_channel=True, send_messages=True,
                read_message_history=True, manage_channels=True
            )
        }

        channel = await guild.create_text_channel(
            name=f"html-{safe_name(interaction.user.name)}",
            category=category,
            overwrites=overwrites,
            topic=topic,
            reason=f"Ticket VΛLTRIX HTML solicitado por {interaction.user}"
        )
        embed = discord.Embed(
            title="VΛLTRIX HTML",
            description=(
                "🌐 **HTML & PAGE BUILDER**\n\n"
                "Pulsa START para crear tu página HTML.\n\n"
                f"Servicio: {'👑 VIP PLUS' if vip else '🌐 NORMAL'}"
            ),
            color=COLOR
        )
        await channel.send(content=interaction.user.mention, embed=embed, view=StartView(vip))
        await interaction.followup.send(f"✅ Ticket creado: {channel.mention}", ephemeral=True)
    except discord.Forbidden:
        log.exception("Permisos insuficientes al crear ticket")
        await interaction.followup.send(
            "❌ Me faltan permisos para crear o configurar el canal. Revisa Manage Channels.",
            ephemeral=True
        )
    except discord.HTTPException:
        log.exception("Discord rechazó la creación del ticket")
        await interaction.followup.send(
            "❌ Discord no pudo crear el ticket. Inténtalo otra vez en un momento.",
            ephemeral=True
        )


class MainPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Copiar página", emoji="🌐",
        style=discord.ButtonStyle.danger, custom_id="valtrix:normal"
    )
    async def normal(self, interaction: discord.Interaction, button: discord.ui.Button):
        await create_ticket(interaction, False)

    @discord.ui.button(
        label="COPY ALL • VIP PLUS", emoji="👑",
        style=discord.ButtonStyle.primary, custom_id="valtrix:vip"
    )
    async def vip(self, interaction: discord.Interaction, button: discord.ui.Button):
        await create_ticket(interaction, True)


class ValtrixBot(commands.Bot):
    async def setup_hook(self):
        # Registrar las vistas persistentes una sola vez por proceso.
        self.add_view(MainPanel())
        self.add_view(StartView(False))
        self.add_view(StartView(True))
        guild = discord.Object(id=GUILD_ID)
        try:
            synced = await self.tree.sync(guild=guild)
            log.info("Comandos sincronizados: %s", len(synced))
            for command in synced:
                log.info("Comando disponible: /%s", command.name)
        except discord.HTTPException:
            log.exception("No se pudieron sincronizar los comandos de Discord")


bot = ValtrixBot(command_prefix="!", intents=intents)


@bot.tree.command(
    name="pnl",
    description="Publicar el panel VΛLTRIX HTML",
    guild=discord.Object(id=GUILD_ID)
)
@app_commands.checks.has_permissions(administrator=True)
async def pnl(interaction: discord.Interaction):
    channel = interaction.channel
    guild = interaction.guild
    if channel is None or guild is None:
        await interaction.response.send_message(
            "❌ Ejecuta /pnl dentro de un canal del servidor.", ephemeral=True
        )
        return

    bot_member = guild.me
    if bot_member is None and bot.user is not None:
        try:
            bot_member = await guild.fetch_member(bot.user.id)
        except discord.HTTPException:
            bot_member = None

    if bot_member is not None:
        perms = channel.permissions_for(bot_member)
        missing = []
        if not perms.view_channel:
            missing.append("Ver canal")
        if not perms.send_messages:
            missing.append("Enviar mensajes")
        if not perms.embed_links:
            missing.append("Insertar enlaces (para el diseño)")
        if missing:
            await interaction.response.send_message(
                "🔎 **Diagnóstico de permisos de VΛLTRIX HTML**\n"
                f"Canal: {channel.mention}\n"
                "Permisos que Discord está bloqueando: "
                + ", ".join(missing)
                + "\n\nRevisa los permisos del canal y sus categorías. "
                "Un permiso denegado en el canal puede anular el permiso del rol.",
                ephemeral=True
            )
            return

    embed = discord.Embed(
        title="VΛLTRIX HTML",
        description=(
            "🌐 **HTML & PAGE BUILDER**\n\n"
            "Selecciona tu servicio:\n\n"
            "🔴 **Copiar página**\nServicio normal.\n\n"
            "👑 **COPY ALL • VIP PLUS**\nAcceso exclusivo VIP PLUS.\n\n"
            "Los archivos se entregan de forma privada.\n\n"
            "━━━━━━━━━━━━━━━━━━\nPowered by VΛLTRIX"
        ),
        color=COLOR
    )
    embed.set_footer(text="VΛLTRIX HTML • Premium System")

    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        await channel.send(embed=embed, view=MainPanel())
        await interaction.followup.send("✅ Panel publicado.", ephemeral=True)
    except discord.Forbidden:
        log.exception("Discord rechazó publicar el panel en el canal %s", channel.id)
        await interaction.followup.send(
            "❌ Discord rechazó el envío. Revisa los permisos del canal y de su categoría.",
            ephemeral=True
        )
    except Exception:
        log.exception("Error publicando el panel")
        await interaction.followup.send(
            "❌ No se pudo publicar el panel. Revisa los registros del bot.", ephemeral=True
        )


@pnl.error
async def pnl_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.MissingPermissions):
        message = "❌ Necesitas permisos de administrador."
    else:
        log.exception("Error del comando /pnl", exc_info=error)
        message = "❌ Ocurrió un error al ejecutar /pnl."
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


@bot.event
async def on_ready():
    log.info("Conectado como %s", bot.user)
    if bot.user is not None:
        invite_url = (
            "https://discord.com/oauth2/authorize"
            f"?client_id={bot.user.id}&permissions=85008"
            "&scope=bot%20applications.commands"
        )
        log.info("ENLACE PARA INVITAR EL BOT: %s", invite_url)
    log.info("VΛLTRIX HTML está en línea.")


bot.run(TOKEN)
