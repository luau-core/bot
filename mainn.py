import os
import io
import base64
import re
import html
import zipfile
import logging
import asyncio
import sqlite3
import textwrap
from PIL import Image, ImageDraw, ImageFont

import discord
from discord.ext import commands
from discord import app_commands
from typing import Optional

# VΛLTRIX HTML — configuración
TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
GUILD_ID = 1419519314226319472
TICKET_CATEGORY_ID = 1578874570453025008
VIP_ROLE_ID = 1578874887265853443
VIP_ROLE_NAME = "🖤・𝐕𝐈𝐏 𝐏𝐋𝐔𝐒"
DB_PATH = os.getenv("VALTRIX_DB_PATH", "/data/valtrix.sqlite3")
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


def init_database():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS vip_settings (
                guild_id INTEGER PRIMARY KEY,
                role_id INTEGER,
                enabled INTEGER NOT NULL DEFAULT 1
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS free_settings (
                guild_id INTEGER PRIMARY KEY,
                role_id INTEGER,
                enabled INTEGER NOT NULL DEFAULT 1
            )
        """)
        db.commit()


def get_vip_settings(guild_id: int):
    with sqlite3.connect(DB_PATH) as db:
        row = db.execute(
            "SELECT role_id, enabled FROM vip_settings WHERE guild_id = ?",
            (guild_id,)
        ).fetchone()
    if row is None:
        return None, True
    return row[0], bool(row[1])


def save_vip_settings(guild_id: int, role_id=None, enabled=None):
    current_role, current_enabled = get_vip_settings(guild_id)
    if current_role is None and role_id is None:
        current_role = VIP_ROLE_ID or None
    new_role = role_id if role_id is not None else current_role
    new_enabled = enabled if enabled is not None else current_enabled
    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            """INSERT INTO vip_settings (guild_id, role_id, enabled)
               VALUES (?, ?, ?)
               ON CONFLICT(guild_id) DO UPDATE SET
                 role_id = excluded.role_id,
                 enabled = excluded.enabled""",
            (guild_id, new_role, int(new_enabled))
        )
        db.commit()


def get_free_settings(guild_id: int):
    with sqlite3.connect(DB_PATH) as db:
        row = db.execute(
            "SELECT role_id, enabled FROM free_settings WHERE guild_id = ?",
            (guild_id,)
        ).fetchone()
    if row is None:
        return None, True
    return row[0], bool(row[1])


def save_free_settings(guild_id: int, role_id=None, enabled=None):
    current_role, current_enabled = get_free_settings(guild_id)
    new_role = role_id if role_id is not None else current_role
    new_enabled = enabled if enabled is not None else current_enabled
    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            """INSERT INTO free_settings (guild_id, role_id, enabled)
               VALUES (?, ?, ?)
               ON CONFLICT(guild_id) DO UPDATE SET
                 role_id = excluded.role_id,
                 enabled = excluded.enabled""",
            (guild_id, new_role, int(new_enabled))
        )
        db.commit()


def member_has_free(member: discord.Member) -> bool:
    role_id, enabled = get_free_settings(member.guild.id)
    if not enabled:
        return False
    if role_id is None:
        return True
    role = member.guild.get_role(role_id)
    return role is not None and role in member.roles


def vip_is_enabled(guild: discord.Guild) -> bool:
    return get_vip_settings(guild.id)[1]


def get_vip_role(guild: discord.Guild):
    configured_role_id, _ = get_vip_settings(guild.id)
    role_id = configured_role_id if configured_role_id is not None else VIP_ROLE_ID
    role = guild.get_role(role_id) if role_id else None
    if role is not None:
        return role
    if configured_role_id is None:
        role = discord.utils.get(guild.roles, name=VIP_ROLE_NAME)
        if role is not None:
            return role
        return next(
            (r for r in guild.roles if "vip" in r.name.casefold() and "plus" in r.name.casefold()),
            None
        )
    return None


def member_has_vip(member: discord.Member) -> bool:
    if not vip_is_enabled(member.guild):
        return False
    role = get_vip_role(member.guild)
    return role is not None and role in member.roles


def get_ticket_category(guild: discord.Guild):
    channel = guild.get_channel(TICKET_CATEGORY_ID)
    if isinstance(channel, discord.CategoryChannel):
        return channel

    # Fallback por nombre: permite usar 🎫・tickets, TICKETS, tickets, etc.
    categories = [c for c in guild.categories if "ticket" in c.name.casefold()]
    if categories:
        return categories[0]
    return None


def safe_name(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9_-]+", "-", value.lower()).strip("-")
    return value[:40] or "valtrix-page"


def safe_asset_path(url_path: str, fallback: str) -> str:
    from urllib.parse import unquote
    raw = unquote(url_path.split("?", 1)[0].split("#", 1)[0])
    raw = raw.replace("\\", "/").lstrip("/")
    parts = [p for p in raw.split("/") if p not in ("", ".", "..")]
    clean = re.sub(r"[^a-zA-Z0-9._/-]+", "-", "/".join(parts)).strip("/")
    return clean[:180] or fallback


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


def run_vip_local_audit(page_url: str, html_source: str, asset_files: dict) -> tuple[str, str]:
    """Auditoría local determinista; no usa API, claves, créditos ni servicios externos."""
    from collections import Counter
    from urllib.parse import urlparse
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html_source, "html.parser")
    tags = Counter(node.name for node in soup.find_all(True))
    assets = list(asset_files.keys())
    ext_counts = Counter((os.path.splitext(name.lower())[1] or "[sin extensión]") for name in assets)
    css_files = [name for name in assets if name.lower().endswith(".css")]
    js_files = [name for name in assets if name.lower().endswith((".js", ".mjs"))]
    image_files = [name for name in assets if name.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif"))]
    headings = []
    for level in range(1, 7):
        for node in soup.find_all(f"h{level}"):
            value = " ".join(node.get_text(" ", strip=True).split())
            if value:
                headings.append(f"H{level}: {value[:140]}")
    title = soup.title.get_text(" ", strip=True) if soup.title else "No detectado"
    description = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
    viewport = soup.find("meta", attrs={"name": re.compile("^viewport$", re.I)})
    lang = soup.html.get("lang") if soup.html else None
    images = soup.find_all("img")
    missing_alt = [img for img in images if not img.has_attr("alt") or not str(img.get("alt", "")).strip()]
    links = soup.find_all("a")
    empty_links = [a for a in links if not a.get("href") or a.get("href") == "#"]
    buttons = soup.find_all("button")
    unnamed_buttons = [b for b in buttons if not (b.get("aria-label") or b.get_text(" ", strip=True))]
    landmarks = [name for name in ("header", "nav", "main", "aside", "footer") if soup.find(name)]
    inline_style_count = len(soup.find_all(style=True))
    style_blocks = len(soup.find_all("style"))
    forms_remaining = len(soup.find_all("form"))
    scripts_remaining = len(soup.find_all("script"))
    external_hosts = set()
    parsed_page = urlparse(page_url)
    for node in soup.find_all(["a", "img", "source", "link"]):
        attr = "href" if node.name in ("a", "link") else "src"
        value = node.get(attr, "")
        if isinstance(value, str) and value.startswith(("http://", "https://")):
            host = urlparse(value).netloc.lower()
            if host and host != (parsed_page.netloc or "").lower():
                external_hosts.add(host)

    findings = []
    strengths = []
    if viewport:
        strengths.append("Incluye meta viewport para adaptación móvil.")
    else:
        findings.append("Falta meta viewport; la visualización móvil puede ser deficiente.")
    if lang:
        strengths.append(f"Idioma del documento declarado: {lang}.")
    else:
        findings.append("Falta el atributo lang en la etiqueta html.")
    if title != "No detectado":
        strengths.append(f"Título detectado: {title[:180]}.")
    else:
        findings.append("No se detectó un título de página.")
    if description and description.get("content"):
        strengths.append("Incluye meta description.")
    else:
        findings.append("No se detectó meta description.")
    if missing_alt:
        findings.append(f"{len(missing_alt)} de {len(images)} imágenes carecen de texto alt útil.")
    elif images:
        strengths.append("Todas las imágenes detectadas tienen atributo alt no vacío.")
    if empty_links:
        findings.append(f"Se detectaron {len(empty_links)} enlaces sin destino útil o con href='#'.")
    if unnamed_buttons:
        findings.append(f"Se detectaron {len(unnamed_buttons)} botones sin texto ni aria-label.")
    if "main" not in landmarks:
        findings.append("No se detectó un landmark <main>.")
    if inline_style_count:
        findings.append(f"Hay {inline_style_count} elementos con estilos inline; conviene centralizar estilos repetidos.")
    if not css_files and not style_blocks:
        findings.append("No se recuperaron hojas CSS ni bloques style; la apariencia puede depender de estilos no capturados.")
    if external_hosts:
        findings.append("Quedan referencias externas a estos hosts: " + ", ".join(sorted(external_hosts)[:15]) + ".")
    if scripts_remaining:
        findings.append(f"El HTML analizado aún contiene {scripts_remaining} etiquetas script; esta exportación segura no las ejecuta ni las incluye.")
    if forms_remaining:
        findings.append(f"Se detectaron {forms_remaining} formularios en el HTML analizado; no se habilita envío ni captura de datos.")
    if not findings:
        findings.append("No se encontraron alertas básicas con las comprobaciones locales disponibles; esto no equivale a una auditoría completa.")

    report = [
        "VΛLTRIX HTML — INFORME TÉCNICO LOCAL",
        "=" * 46,
        "Motor: analizador local determinista (sin OpenAI, API key, créditos ni conexión de IA).",
        f"URL de referencia: {page_url}",
        f"Título: {title}",
        f"Idioma HTML: {lang or 'No declarado'}",
        f"Descripción: {(description.get('content', '')[:300] if description else 'No detectada')}",
        "",
        "1. INVENTARIO DE ESTRUCTURA",
        f"Elementos HTML detectados: {sum(tags.values())}",
        "Etiquetas más frecuentes: " + (", ".join(f"{name} ({count})" for name, count in tags.most_common(15)) or "ninguna"),
        "Encabezados: " + (" | ".join(headings[:25]) if headings else "No se detectaron encabezados."),
        "Landmarks semánticos: " + (", ".join(landmarks) if landmarks else "No detectados"),
        f"Enlaces: {len(links)} | Botones: {len(buttons)} | Imágenes: {len(images)}",
        f"Bloques style: {style_blocks} | Estilos inline: {inline_style_count}",
        f"Formularios detectados: {forms_remaining} | Scripts detectados: {scripts_remaining}",
        "",
        "2. INVENTARIO DE RECURSOS RECUPERADOS",
        f"Archivos: {len(assets)} | CSS: {len(css_files)} | JavaScript referenciado: {len(js_files)} | Imágenes: {len(image_files)}",
        "Tipos: " + (", ".join(f"{ext} ({count})" for ext, count in ext_counts.most_common(15)) or "No se recuperaron recursos externos."),
        "Archivos CSS: " + (", ".join(css_files[:40]) if css_files else "Ninguno"),
        "Otros recursos: " + (", ".join([name for name in assets if name not in css_files][:60]) or "Ninguno"),
        "",
        "3. PUNTOS POSITIVOS",
        *(["• " + item for item in strengths] or ["• No hay fortalezas suficientes para confirmar con las comprobaciones básicas."]),
        "",
        "4. HALLAZGOS Y MEJORAS",
        *["• " + item for item in findings],
        "",
        "5. LIMITACIONES Y CONFIANZA",
        "Este informe solo describe el HTML sanitizado y los recursos que el servidor permitió recuperar públicamente.",
        "No inspecciona código del servidor, bases de datos, APIs privadas, autenticación, contenido detrás de sesiones ni lógica JavaScript ejecutable.",
        "No verifica visualmente el sitio en un navegador ni garantiza igualdad pixel-perfect.",
        "Nivel de confianza: alto para los conteos del material recibido; limitado para funciones, diseño y recursos que no se pudieron descargar.",
        "",
        "6. RECOMENDACIONES",
        "• Revisar manualmente la página original en móvil y escritorio.",
        "• Comparar capturas autorizadas para ajustar espaciados, tipografía y estados visuales.",
        "• Probar navegación con teclado, contraste, etiquetas accesibles y enlaces.",
        "• Mantener scripts y formularios desactivados hasta implementar y revisar una funcionalidad propia y segura.",
    ]
    report_text = "\n".join(report)

    prompt = f"""VΛLTRIX HTML — PROMPT MAESTRO DE IMPLEMENTACIÓN
=================================================

OBJETIVO
Construir un proyecto frontend original y mantenible basado exclusivamente en las características observables del material descrito abajo. No afirmar que se recuperó el backend ni inventar funciones que no estén documentadas.

REFERENCIA AUTORIZADA
{page_url}

RESUMEN TÉCNICO OBSERVADO
- Título: {title}
- Idioma: {lang or 'No declarado'}
- Etiquetas: {', '.join(f'{name}:{count}' for name, count in tags.most_common(20))}
- Encabezados: {'; '.join(headings[:20]) or 'No detectados'}
- Landmarks: {', '.join(landmarks) or 'No detectados'}
- Enlaces: {len(links)}, botones: {len(buttons)}, imágenes: {len(images)}
- CSS recuperado: {len(css_files)}
- Recursos estáticos recuperados: {len(assets)}
- Problemas detectados: {'; '.join(findings[:12])}

INSTRUCCIONES DE CONSTRUCCIÓN
1. Antes de programar, crea un inventario de páginas, secciones, componentes, estados y recursos que estén realmente respaldados por el HTML/CSS disponible.
2. Si falta información, escribe "no verificable" y utiliza una solución neutral; no inventes pantallas, textos, integraciones, cuentas, precios ni funcionalidades.
3. Organiza el proyecto en archivos claros: index.html, CSS por responsabilidad, assets/ y README con instrucciones.
4. Usa HTML semántico, landmarks, jerarquía de encabezados coherente, etiquetas accesibles, alt descriptivo, foco visible y navegación por teclado.
5. Crea CSS responsive mobile-first con variables para colores, tipografía, espaciado, radios y sombras. Evita estilos inline repetidos.
6. Implementa únicamente interacciones inocuas y demostrativas. No incluyas login real, captura/transmisión de contraseñas, cookies, tokens, datos personales, formularios de recolección ni envío a servidores.
7. No ejecutes scripts descargados de la referencia. Reescribe desde cero cualquier interacción permitida y explica su comportamiento.
8. Optimiza imágenes, carga recursos locales, evita dependencias innecesarias y añade estados vacíos, error y carga cuando correspondan.
9. Conserva una identidad visual original; no suplantes marcas, dominios, organizaciones ni páginas de terceros.
10. Entrega todos los archivos completos, sin omitir código, con instrucciones de ejecución y una lista de pruebas manuales.

PRUEBAS Y CRITERIOS DE ACEPTACIÓN
- La página carga sin errores de consola ni recursos rotos.
- Se adapta a móvil, tablet y escritorio.
- Navegación por teclado y foco visible.
- Contraste y nombres accesibles razonables.
- Enlaces y botones tienen propósito claro.
- No existen formularios de captura ni transmisión de credenciales.
- README documenta estructura, instalación, ejecución y limitaciones.

REGLA FINAL
Distingue siempre entre hechos observados, decisiones de diseño e información no disponible. No afirmes que la implementación es una copia exacta ni que incluye backend privado.
"""
    return report_text, prompt

class DeliveryView(discord.ui.View):
    def __init__(self, *, vip: bool, filename: str, html_output: bytes, assets: dict,
                 ai_report: str = "", ai_prompt: str = ""):
        super().__init__(timeout=300)
        self.vip, self.filename = vip, filename
        self.html_output, self.assets = html_output, assets
        self.ai_report, self.ai_prompt = ai_report, ai_prompt

    @staticmethod
    def _server_emoji(guild, keywords, fallback):
        """Usa emojis del servidor si sus nombres coinciden; mantiene fallback universal."""
        if guild is None:
            return fallback
        for emoji in guild.emojis:
            name = emoji.name.casefold()
            if any(word in name for word in keywords):
                return str(emoji)
        return fallback

    async def _progress(self, interaction, stage, detail, percent, state="En proceso"):
        guild = interaction.guild
        # Emojis animados oficiales del servidor VΛLTRIX (IDs proporcionados por el propietario).
        # Se usan menciones directas para que no dependan de coincidencias parciales del nombre.
        e_work = "<a:dexload:1579024047906492426>"
        e_done = "<a:dexdone:1579023825700524123>"
        e_box = self._server_emoji(guild, ("file", "archivo", "folder", "carpeta", "zip"), "📦")
        e_shield = self._server_emoji(guild, ("shield", "secure", "verify", "seguro"), "🛡️")
        bar_full = max(0, min(10, round(percent / 10)))
        bar = "▰" * bar_full + "▱" * (10 - bar_full)
        embed = discord.Embed(
            title="VΛLTRIX  /  CENTRO DE EXPORTACIÓN",
            description=(
                f"**{e_work} {stage}**\n{detail}\n\n"
                f"{bar}  **{percent}%**\n"
                f"{e_done} Preparación de contenido\n"
                f"{e_shield} Verificación de archivos\n"
                f"{e_box} Empaquetado y entrega"
            ),
            color=COLOR
        )
        embed.add_field(name="ESTADO", value=f"**{state}**", inline=True)
        embed.add_field(name="PROYECTO", value=f"`{self.filename}`", inline=True)
        embed.set_footer(text="VΛLTRIX WEB STUDIO • No cierres esta respuesta mientras termina")
        await interaction.edit_original_response(embed=embed)

    async def deliver(self, interaction: discord.Interaction, as_zip: bool):
        if interaction.guild is None or interaction.guild.id != GUILD_ID:
            return await interaction.response.send_message(
                "🔒 Para utilizar VΛLTRIX HTML debes estar dentro del servidor **V A L T R I X 🎀**.",
                ephemeral=True
            )
        if not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("No pude verificar tu membresía en el servidor.", ephemeral=True)
        if self.vip and not member_has_vip(interaction.user):
            return await interaction.response.send_message("👑 Esta entrega requiere el rol VIP PLUS autorizado.", ephemeral=True)
        if not self.vip and not member_has_free(interaction.user):
            return await interaction.response.send_message("🌐 Tu rol no tiene habilitado el acceso FREE.", ephemeral=True)

        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            await self._progress(interaction, "Iniciando exportación", "Preparando tu entrega y organizando los recursos disponibles…", 12)
            await asyncio.sleep(0.8)

            if as_zip:
                memory = io.BytesIO()
                with zipfile.ZipFile(memory, "w", zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr(f"HTML/{self.filename}.html", self.html_output)
                    if self.vip:
                        for asset_path, data in self.assets.items():
                            folder = "CSS/" if asset_path.lower().endswith(".css") else "ASSETS/"
                            archive.writestr(folder + asset_path, data)
                        archive.writestr("TECHNICAL-AUDIT.txt", self.ai_report or "Informe técnico no disponible.")
                        archive.writestr("PROMPT-MAESTRO.txt", self.ai_prompt or "Prompt maestro no disponible.")
                        archive.writestr("JS/README.txt", "Los scripts ejecutables no se incluyen en esta exportación segura.")
                    archive.writestr("README.txt",
                        "VΛLTRIX HTML — Exportación autorizada\n"
                        + ("VIP PLUS: HTML, hojas CSS y recursos estáticos públicos.\n" if self.vip else "FREE: documento HTML únicamente.\n")
                        + "Formularios y scripts ejecutables se han desactivado por seguridad.\n"
                    )
                memory.seek(0)
                await self._progress(interaction, "Construyendo paquete ZIP", "Comprimiendo HTML, estilos, recursos e informe técnico cuando corresponda…", 55)
                await asyncio.sleep(1.0)
                await self._progress(interaction, "Verificando el paquete", "Comprobando que el archivo final esté listo para adjuntarse…", 82)
                await asyncio.sleep(0.8)
                await interaction.followup.send(
                    content="**VΛLTRIX • EXPORTACIÓN COMPLETADA**\nTu paquete está listo. Gracias por utilizar Web Studio.",
                    file=discord.File(memory, filename=f"{self.filename}-VALTRIX.zip"),
                    ephemeral=True
                )
                await self._progress(interaction, "Entrega completada", "El archivo ZIP ya fue enviado correctamente en el mensaje anterior.", 100, "Completado")
            else:
                output_files = [discord.File(io.BytesIO(self.html_output), filename=f"HTML__{self.filename}.html")]
                if self.vip:
                    output_files.append(discord.File(io.BytesIO((self.ai_report or "Informe técnico no disponible.").encode("utf-8")), filename="TECHNICAL-AUDIT.txt"))
                    output_files.append(discord.File(io.BytesIO((self.ai_prompt or "Prompt maestro no disponible.").encode("utf-8")), filename="PROMPT-MAESTRO.txt"))
                    for asset_path, data in self.assets.items():
                        folder = "CSS" if asset_path.lower().endswith(".css") else "ASSETS"
                        output_files.append(discord.File(io.BytesIO(data), filename=f"{folder}__{asset_path.replace('/', '__')}"))
                total_batches = (len(output_files) + 9) // 10
                await self._progress(interaction, "Preparando archivos individuales", f"Se han organizado **{len(output_files)} archivos** en **{total_batches} lote(s)**.", 45)
                await asyncio.sleep(0.9)
                for batch_index, start in enumerate(range(0, len(output_files), 10), start=1):
                    batch = output_files[start:start + 10]
                    pct = min(95, 50 + int(45 * batch_index / total_batches))
                    await self._progress(
                        interaction,
                        f"Enviando lote {batch_index}/{total_batches}",
                        f"Adjuntando **{len(batch)} archivo(s)**. El envío se realiza por partes para evitar límites de Discord.",
                        pct
                    )
                    await asyncio.sleep(0.9)
                    await interaction.followup.send(
                        content=(
                            "**VΛLTRIX • ARCHIVOS DE TU PROYECTO**\n"
                            "Descarga los adjuntos y conserva sus nombres para mantener el orden."
                        ) if batch_index == 1 else f"**VΛLTRIX • LOTE {batch_index}/{total_batches}**",
                        files=batch, ephemeral=True
                    )
                await self._progress(interaction, "Todos los archivos enviados", f"Se entregaron correctamente **{len(output_files)} archivos**.", 100, "Completado")
        except Exception:
            log.exception("Error preparando la entrega VΛLTRIX")
            await interaction.followup.send("❌ **No se pudo completar la exportación.** Revisa los registros de Railway o vuelve a intentarlo.", ephemeral=True)

    @discord.ui.button(label="Descargar paquete ZIP", emoji="📦", style=discord.ButtonStyle.success)
    async def zip_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.deliver(interaction, True)

    @discord.ui.button(label="Recibir archivos separados", emoji="🗂️", style=discord.ButtonStyle.secondary)
    async def separate_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.deliver(interaction, False)


class PageModal(discord.ui.Modal):
    def __init__(self, vip: bool = False):
        super().__init__(title="VΛLTRIX • VIP PLUS" if vip else "VΛLTRIX • FREE", timeout=300)
        self.vip = vip
        self.url_input = discord.ui.TextInput(
            label="URL de tu página autorizada",
            placeholder="https://tudominio.com",
            max_length=300
        )
        self.add_item(self.url_input)

    async def on_submit(self, interaction: discord.Interaction):
        # Confirmar inmediatamente: Discord exige reconocer la interacción en pocos segundos.
        await interaction.response.defer(ephemeral=True, thinking=True)

        try:
            if self.vip:
                if not isinstance(interaction.user, discord.Member) or not member_has_vip(interaction.user):
                    return await interaction.followup.send("👑 El acceso VIP PLUS está desactivado o necesitas el rol configurado por administración.", ephemeral=True)

            from urllib.parse import urlparse
            from aiohttp import ClientSession, ClientTimeout
            import ipaddress
            from bs4 import BeautifulSoup

            raw_url = self.url_input.value.strip()
            try:
                parsed = urlparse(raw_url)
                hostname = parsed.hostname
                port = parsed.port or (443 if parsed.scheme == "https" else 80)
            except ValueError:
                return await interaction.followup.send("❌ La URL no es válida. Revisa el formato.", ephemeral=True)

            if parsed.scheme not in ("http", "https") or not hostname or parsed.username or parsed.password:
                return await interaction.followup.send("❌ Introduce una URL HTTP/HTTPS válida.", ephemeral=True)

            # Solo se permiten destinos públicos; se rechazan IP privadas/locales.
            try:
                addresses = await asyncio.wait_for(
                    asyncio.get_running_loop().getaddrinfo(hostname, port, type=__import__("socket").SOCK_STREAM),
                    timeout=8
                )
            except Exception:
                return await interaction.followup.send("❌ No pude encontrar esa página. Comprueba la URL e inténtalo otra vez.", ephemeral=True)

            if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
                return await interaction.followup.send("❌ Esa dirección no es pública y no se puede importar.", ephemeral=True)

            from urllib.parse import urljoin, urlparse

            timeout = ClientTimeout(total=45, connect=10, sock_read=20)
            current_url = raw_url
            redirect_codes = {301, 302, 303, 307, 308}

            async with ClientSession(timeout=timeout, headers={"User-Agent": "Mozilla/5.0 (compatible; ValtrixHTML/1.0)"}) as session:
                response = None
                for hop in range(6):
                    # Validar DNS de cada destino, incluidos los destinos de redirección.
                    current = urlparse(current_url)
                    current_host = current.hostname
                    current_port = current.port or (443 if current.scheme == "https" else 80)
                    if current.scheme not in ("http", "https") or not current_host:
                        return await interaction.followup.send("❌ La redirección apunta a una URL no válida.", ephemeral=True)

                    try:
                        resolved = await asyncio.wait_for(
                            asyncio.get_running_loop().getaddrinfo(
                                current_host, current_port,
                                type=__import__("socket").SOCK_STREAM
                            ),
                            timeout=8
                        )
                    except Exception:
                        return await interaction.followup.send("❌ No pude resolver el destino de la página.", ephemeral=True)

                    if not resolved or any(not ipaddress.ip_address(item[4][0]).is_global for item in resolved):
                        return await interaction.followup.send("❌ La página intenta redirigir a una dirección privada o no pública.", ephemeral=True)

                    response = await session.get(current_url, allow_redirects=False)
                    if response.status not in redirect_codes:
                        break

                    location = response.headers.get("Location")
                    response.release()
                    if not location or hop == 5:
                        return await interaction.followup.send("❌ La página tiene demasiadas redirecciones o una redirección incompleta.", ephemeral=True)
                    current_url = urljoin(current_url, location)

                if response is None or response.status != 200:
                    status = response.status if response is not None else "desconocido"
                    if response is not None:
                        response.release()
                    return await interaction.followup.send(
                        f"❌ La página respondió con HTTP {status} después de seguir sus redirecciones.",
                        ephemeral=True
                    )

                async with response:
                    if "text/html" not in response.headers.get("Content-Type", "").lower():
                        return await interaction.followup.send("❌ El enlace no devuelve una página HTML.", ephemeral=True)
                    body = await response.content.read(1_500_001)
                    if len(body) > 1_500_000:
                        return await interaction.followup.send("❌ La página supera el límite de 1.5 MB.", ephemeral=True)
                    source = body.decode(response.charset or "utf-8", errors="replace")

            from urllib.parse import urljoin, urlparse
            import mimetypes

            soup = BeautifulSoup(source, "html.parser")
            removed_forms = len(soup.find_all("form"))
            for form in soup.find_all("form"):
                notice = soup.new_tag("div")
                notice["class"] = ["valtrix-form-notice"]
                notice["role"] = "status"
                notice["style"] = "margin:16px 0;padding:14px 16px;border:1px solid #d93648;border-radius:12px;background:#241216;color:#fff;font:14px/1.5 Arial,sans-serif"
                notice.string = ("Formulario desactivado en VΛLTRIX FREE. Esta exportación es solo visual; completa cualquier formulario únicamente en la página original y verifica que sea de confianza."
                                 if not self.vip else
                                 "Formulario desactivado en esta exportación segura. No se recopilan ni transmiten datos personales.")
                form.replace_with(notice)
            for field in soup.find_all(["input", "textarea", "select"]):
                field_type = (field.get("type") or "").lower()
                if field_type == "password":
                    field.decompose()

            # No se exportan scripts ejecutables ni manejadores inline.
            # Se conservan HTML, CSS, imágenes, fuentes e iconos públicos del mismo host.
            for node in soup(["script", "iframe", "object", "embed"]):
                node.decompose()
            for node in soup.find_all(True):
                for attr in list(node.attrs):
                    if attr.lower().startswith("on"):
                        del node.attrs[attr]

            page_title = soup.title.string.strip() if soup.title and soup.title.string else "VΛLTRIX Page"
            if soup.title:
                soup.title.string = page_title
            elif soup.head:
                title_node = soup.new_tag("title")
                title_node.string = page_title
                soup.head.insert(0, title_node)

            base_url = current_url
            origin = urlparse(base_url)
            asset_map = {}
            assets = {}
            max_asset_bytes = 2_000_000
            max_total_assets = 12_000_000

            async def fetch_asset(asset_url, suggested_name):
                parsed_asset = urlparse(asset_url)
                if parsed_asset.scheme not in ("http", "https") or parsed_asset.hostname != origin.hostname:
                    return None
                try:
                    resolved_asset = await asyncio.wait_for(
                        asyncio.get_running_loop().getaddrinfo(
                            parsed_asset.hostname,
                            parsed_asset.port or (443 if parsed_asset.scheme == "https" else 80),
                            type=__import__("socket").SOCK_STREAM
                        ),
                        timeout=5
                    )
                    if not resolved_asset or any(
                        not ipaddress.ip_address(item[4][0]).is_global for item in resolved_asset
                    ):
                        return None
                    async with ClientSession(timeout=timeout, headers={"User-Agent": "Mozilla/5.0 (compatible; ValtrixHTML/1.0)"}) as asset_session:
                        async with asset_session.get(asset_url, allow_redirects=False) as asset_response:
                            if asset_response.status != 200:
                                return None
                            ctype = asset_response.headers.get("Content-Type", "").lower()
                            if any(x in ctype for x in ("text/html", "javascript", "json", "xml")):
                                return None
                            data = await asset_response.content.read(max_asset_bytes + 1)
                            if not data or len(data) > max_asset_bytes:
                                return None
                        path = safe_asset_path(parsed_asset.path, suggested_name)
                        if "." not in path.rsplit("/", 1)[-1]:
                            ext = mimetypes.guess_extension(ctype.split(";", 1)[0]) or ""
                            path += ext
                        if path in assets:
                            return path
                        if sum(len(v) for v in assets.values()) + len(data) > max_total_assets:
                            return None
                        assets[path] = data
                        return path
                except Exception:
                    return None

            def local_asset_reference(local_path: str) -> str:
                if self.vip:
                    return "../ASSETS/" + local_path
                content = assets.get(local_path)
                if content is None:
                    return ""
                mime = mimetypes.guess_type(local_path)[0] or "application/octet-stream"
                encoded = base64.b64encode(content).decode("ascii")
                return f"data:{mime};base64,{encoded}"

            # FREE: CSS y recursos públicos se incrustan dentro del único HTML.
            # VIP PLUS: se guardan en carpetas y se enlazan como archivos separados.
            stylesheet_links = list(soup.find_all("link", href=True))
            for link in stylesheet_links:
                rel = [str(x).lower() for x in (link.get("rel") or [])]
                if "stylesheet" not in rel:
                    continue
                asset_url = urljoin(base_url, link["href"])
                path = await fetch_asset(asset_url, "style.css")
                if not path:
                    continue
                css_text = assets[path].decode("utf-8", errors="replace")
                urls = re.findall(r"url\((['\"]?)(.*?)\1\)", css_text, flags=re.I)
                for _, ref in urls:
                    ref = ref.strip()
                    if not ref or ref.startswith(("data:", "#")):
                        continue
                    local = await fetch_asset(urljoin(asset_url, ref), "asset.bin")
                    if local:
                        replacement = local_asset_reference(local)
                        if replacement:
                            css_text = css_text.replace(ref, replacement)
                if self.vip:
                    assets[path] = css_text.encode("utf-8")
                    link["href"] = "../CSS/" + path
                else:
                    style_tag = soup.new_tag("style")
                    style_tag.string = css_text
                    link.replace_with(style_tag)

            # Imágenes y recursos referenciados desde atributos HTML.
            for node in soup.find_all(["img", "source"]):
                if node.get("src"):
                    local = await fetch_asset(urljoin(base_url, node["src"]), "image.bin")
                    if local:
                        replacement = local_asset_reference(local)
                        if replacement:
                            node["src"] = replacement
                if node.get("srcset"):
                    if not self.vip:
                        # srcset se elimina para evitar referencias rotas en el HTML autónomo.
                        node.attrs.pop("srcset", None)

            # Recursos usados por estilos inline y bloques <style>.
            for node in soup.find_all(style=True):
                style = node["style"]
                for match in re.findall(r"url\((['\"]?)(.*?)\1\)", style, flags=re.I):
                    ref = match[1].strip()
                    if ref and not ref.startswith(("data:", "#")):
                        local = await fetch_asset(urljoin(base_url, ref), "asset.bin")
                        if local:
                            replacement = local_asset_reference(local)
                            if replacement:
                                style = style.replace(ref, replacement)
                node["style"] = style

            for style_node in soup.find_all("style"):
                css_text = style_node.string or style_node.get_text()
                for match in re.findall(r"url\((['\"]?)(.*?)\1\)", css_text, flags=re.I):
                    ref = match[1].strip()
                    if ref and not ref.startswith(("data:", "#")):
                        local = await fetch_asset(urljoin(base_url, ref), "asset.bin")
                        if local:
                            replacement = local_asset_reference(local)
                            if replacement:
                                css_text = css_text.replace(ref, replacement)
                style_node.string = css_text

            filename = safe_name(page_title)
            html_output = str(soup).encode("utf-8")
            export_assets = assets if self.vip else {}
            ai_report = ""
            ai_prompt = ""
            if self.vip:
                await interaction.followup.send(
                    "🔬 **VΛLTRIX Site Architect está realizando el análisis técnico local.** "
                    "No necesita OpenAI, claves API ni créditos.",
                    ephemeral=True
                )
                try:
                    ai_report, ai_prompt = await asyncio.wait_for(
                        asyncio.to_thread(
                            run_vip_local_audit,
                            base_url,
                            str(soup),
                            assets
                        ),
                        timeout=30
                    )
                except asyncio.TimeoutError:
                    log.exception("El analizador local superó el límite de tiempo.")
                    ai_report = (
                        "ANÁLISIS LOCAL INCOMPLETO\n"
                        "El análisis superó el límite de 30 segundos. La exportación de archivos continúa.\n"
                    )
                    ai_prompt = (
                        "Analiza manualmente el HTML y los recursos incluidos. "
                        "Documenta lo observado, lo inferido y lo que no se pudo verificar. "
                        "No inventes funciones ni implementes captura de credenciales."
                    )
                except Exception:
                    log.exception("Error en el analizador local VIP PLUS.")
                    ai_report = (
                        "ANÁLISIS LOCAL NO DISPONIBLE\n"
                        "Ocurrió un error en el analizador. La exportación estática continúa.\n"
                    )
                    ai_prompt = (
                        "Revisa manualmente los archivos entregados y crea una implementación "
                        "frontend original, accesible y responsive. No inventes funciones ni "
                        "implementes captura de credenciales."
                    )

            export_summary = (
                "✅ **Página procesada correctamente.**\n"
                f"• Modalidad: {'👑 VIP PLUS' if self.vip else '🌐 FREE'}\n"
                "• HTML preparado: 1 archivo\n"
                + (f"• CSS y recursos estáticos: {len(export_assets)}\n" if self.vip else "• Exportación HTML únicamente\n")
                + f"• Formularios desactivados: {removed_forms}\n"
                + "• Scripts ejecutables excluidos por seguridad.\n"
                + ("• Auditoría técnica local y prompt maestro incluidos.\n" if self.vip else "")
                + "\n**Selecciona el formato de entrega:**\n"
                "📦 **1. ZIP:** entrega los archivos en un paquete organizado.\n"
                "📁 **2. Separados:** envía cada archivo como adjunto individual."
            )
            await interaction.followup.send(
                export_summary,
                view=DeliveryView(
                    vip=self.vip,
                    filename=filename,
                    html_output=html_output,
                    assets=export_assets,
                    ai_report=ai_report,
                    ai_prompt=ai_prompt
                ),
                ephemeral=True
            )

        except asyncio.TimeoutError:
            await interaction.followup.send("⌛ La página tardó demasiado en responder. Inténtalo de nuevo.", ephemeral=True)
        except Exception:
            log.exception("Error procesando URL en PageModal")
            try:
                await interaction.followup.send(
                    "❌ No pude procesar esa página. Revisa que el enlace sea público y vuelve a intentarlo.",
                    ephemeral=True
                )
            except discord.HTTPException:
                log.exception("Tampoco se pudo enviar el mensaje de error a Discord")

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
            if not isinstance(interaction.user, discord.Member) or not member_has_vip(interaction.user):
                return await interaction.response.send_message(
                    "👑 El acceso VIP PLUS está desactivado o necesitas el rol configurado por administración.", ephemeral=True
                )
        await interaction.response.send_modal(PageModal(self.vip))


class StartView(discord.ui.View):
    def __init__(self, vip: bool = False):
        super().__init__(timeout=None)
        self.add_item(StartButton(vip))
        self.add_item(CloseTicketButton())


class CloseTicketButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="Cerrar ticket",
            emoji="🔒",
            style=discord.ButtonStyle.danger,
            custom_id="valtrix:ticket:close"
        )

    async def callback(self, interaction: discord.Interaction):
        channel = interaction.channel
        guild = interaction.guild
        if not isinstance(channel, discord.TextChannel) or guild is None:
            return await interaction.response.send_message(
                "❌ Este botón solo funciona dentro de un ticket.", ephemeral=True
            )

        owner_id = None
        if channel.topic:
            match = re.search(r"valtrix-owner:(\d+)", channel.topic)
            if match:
                owner_id = int(match.group(1))

        is_admin = isinstance(interaction.user, discord.Member) and interaction.user.guild_permissions.manage_channels
        if owner_id != interaction.user.id and not is_admin:
            return await interaction.response.send_message(
                "❌ Solo quien abrió el ticket o un administrador puede cerrarlo.",
                ephemeral=True
            )

        bot_member = guild.me or (guild.get_member(bot.user.id) if bot.user else None)
        if bot_member is None or not channel.permissions_for(bot_member).manage_channels:
            return await interaction.response.send_message(
                "❌ El bot necesita **Gestionar canales** en este ticket para borrarlo.",
                ephemeral=True
            )

        await interaction.response.send_message(
            "🔒 Ticket cerrado. Este canal se eliminará automáticamente en **5 segundos**.",
            ephemeral=True
        )
        try:
            await channel.send("🔒 **Ticket cerrado.** Este canal se eliminará en 5 segundos.")
            await asyncio.sleep(5)
            await channel.delete(reason=f"Ticket VΛLTRIX HTML cerrado por {interaction.user}")
        except discord.NotFound:
            log.info("El ticket %s ya había sido eliminado antes de completar el cierre.", channel.id)
        except discord.Forbidden:
            log.exception("Discord denegó borrar el ticket")
            try:
                await interaction.followup.send(
                    "❌ Discord no permitió borrar el canal. Revisa **Gestionar canales** en el rol del bot y los permisos de la categoría.",
                    ephemeral=True
                )
            except discord.HTTPException:
                pass
        except discord.HTTPException:
            log.exception("No se pudo borrar el ticket")

class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(CloseTicketButton())


async def create_ticket(interaction: discord.Interaction, vip: bool = False):
    guild = interaction.guild
    if guild is None or not isinstance(interaction.user, discord.Member):
        return await interaction.response.send_message(
            "Este botón solo funciona dentro del servidor.", ephemeral=True
        )

    if vip:
        if not member_has_vip(interaction.user):
            return await interaction.response.send_message(
                "👑 El acceso VIP PLUS está desactivado o necesitas el rol configurado por administración.", ephemeral=True
            )
    elif not member_has_free(interaction.user):
        return await interaction.response.send_message(
            "🌐 El acceso FREE está desactivado o necesitas el rol configurado por administración.", ephemeral=True
        )

    category = get_ticket_category(guild)
    if category is None:
        found = ", ".join(c.name for c in guild.categories) or "ninguna"
        return await interaction.response.send_message(
            "❌ No encuentro una categoría de tickets. Crea una categoría cuyo nombre contenga 'ticket'. "
            f"Categorías detectadas: {found}",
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
            title="🎀 VΛLTRIX • WEB STUDIO",
            description=(
                "🎀 **WEB STUDIO • CREA Y CONSTRUYE**\n\n"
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



# ── VΛLTRIX PAGE CREATOR: generador local sin API de pago ──

def _builder_font(size: int, bold: bool = False):
    paths = (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"]
        if bold else
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"]
    )
    for path in paths:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            pass
    return ImageFont.load_default()


def create_brand_banner() -> bytes:
    """Banner oscuro con interferencias glitch para los paneles de Discord."""
    width, height = 1200, 420
    image = Image.new("RGB", (width, height))
    pixels = image.load()
    for y in range(height):
        for x in range(width):
            glow = max(0, 1 - abs(x - 900) / 650) * 18
            pixels[x, y] = (12 + int(glow * 0.35), 12, 19 + int(glow * 0.55))
    draw = ImageDraw.Draw(image, "RGBA")
    for y in range(18, height, 31):
        draw.rectangle((0, y, width, y + 2), fill=(235, 235, 245, 18))
    for i in range(24):
        y = (i * 47 + 19) % height
        x = (i * 83 + 120) % width
        draw.rectangle((x, y, min(width, x + 90 + (i % 5) * 35), y + 3), fill=(220, 45, 68, 65))
    draw.rounded_rectangle((34, 28, width - 34, height - 28), radius=28,
                           outline=(225, 55, 78, 180), width=2, fill=(8, 8, 14, 95))
    # Lazo decorativo dibujado con formas para no depender de fuentes emoji.
    draw.ellipse((1010, 72, 1054, 112), outline=(255, 160, 180, 255), width=7)
    draw.ellipse((1050, 72, 1094, 112), outline=(255, 160, 180, 255), width=7)
    draw.ellipse((1041, 86, 1064, 109), fill=(255, 160, 180, 255))
    draw.polygon([(1046, 105), (1030, 145), (1050, 132)], fill=(255, 160, 180, 230))
    draw.polygon([(1058, 105), (1080, 145), (1056, 132)], fill=(255, 160, 180, 230))
    draw.text((82, 105), "VΛLTRIX", font=_builder_font(76, True), fill=(248, 246, 250, 255),
              stroke_width=1, stroke_fill=(220, 45, 68, 170))
    draw.text((88, 208), "WEB STUDIO  •  HTML / CSS / CREATOR", font=_builder_font(27),
              fill=(238, 105, 125, 255))
    draw.text((90, 285), "DISEÑA TU IDEA. CONSTRUYE TU PÁGINA.", font=_builder_font(18, True),
              fill=(185, 185, 198, 255))
    output = io.BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def _builder_colors(raw: str):
    found = re.findall(r"#[0-9a-fA-F]{6}", raw or "")
    if found:
        return found[0], found[1] if len(found) > 1 else "#171923"
    description = (raw or "").lower()
    palettes = [
        (("rojo", "red", "carmes", "escarlata"), "#E53950"),
        (("azul", "blue", "celeste"), "#3987F5"),
        (("morado", "purpura", "púrpura", "violeta", "purple"), "#9257E8"),
        (("verde", "green", "esmeralda"), "#20B981"),
        (("dorado", "oro", "gold", "amarillo"), "#D6A83E"),
        (("rosa", "rosado", "pink"), "#E879B5"),
        (("cyan", "cian", "turquesa"), "#22C7D6"),
        (("naranja", "orange"), "#F28A38"),
    ]
    primary = next((color for words, color in palettes if any(word in description for word in words)), "#D93648")
    secondary = "#F4F6FA" if any(word in description for word in ("claro", "blanco", "light")) and not any(word in description for word in ("oscuro", "dark", "negro")) else "#171923"
    return primary, secondary


def _builder_sections(raw: str):
    items = [x.strip(" -•\t") for x in re.split(r"[,;\n]+", raw or "") if x.strip(" -•\t")]
    return items[:8] or ["Sobre nosotros", "Servicios", "Contacto"]


def _builder_safe_link(raw: str):
    value = (raw or "").strip()
    if value.startswith(("https://", "http://", "mailto:")):
        return html.escape(value, quote=True)
    return "#contacto"


def _safe_preview_text(draw, xy, value, font, fill):
    value = str(value)
    try:
        draw.text(xy, value, font=font, fill=fill)
    except UnicodeEncodeError:
        draw.text(xy, value.encode("latin-1", "replace").decode("latin-1"), font=font, fill=fill)


ENGINEERING_PROFILE = """\
PERFIL DE INGENIERÍA VΛLTRIX
Actúa como arquitecto de software y desarrollador web sénior: trabaja con rigor,
criterio técnico, seguridad por diseño, accesibilidad, rendimiento y mantenimiento.
Antes de implementar: identifica objetivo, usuarios, requisitos, restricciones,
estructura, componentes y riesgos. Elige la solución más simple que cumpla el objetivo.
Durante la implementación: escribe código semántico, modular, legible y responsive;
valida entradas; evita secretos en el cliente; aplica mínimo privilegio; documenta APIs.
Antes de entregar: revisa rutas, enlaces, dependencias, estados vacíos, errores,
móvil/escritorio, accesibilidad básica y consistencia entre archivos.
No inventes pruebas, resultados, títulos, certificaciones ni capacidades. Distingue
entre lo generado, lo inspeccionado y lo realmente ejecutado. Si falta información,
declara el supuesto y solicita el dato esencial. Rechaza funciones de robo de credenciales,
exfiltración, malware, evasión de controles o acceso no autorizado.
La mejora continua consiste en convertir errores reproducibles en pruebas y correcciones,
no en afirmar que el sistema aprende por sí solo.
"""


def build_engineering_review(answers: dict, vip: bool) -> str:
    """Genera una especificación/revisión técnica determinista, sin fingir razonamiento de IA."""
    name = (answers.get("name") or "Proyecto web").strip()
    kind = (answers.get("kind") or "Página web").strip()
    purpose = (answers.get("purpose") or "No especificado").strip()
    features = (answers.get("features") or "Diseño responsive y navegación").strip()
    api_need = (answers.get("api_need") or "No").strip()
    api_requested = vip and bool(re.match(r"^(si|sí|yes|y|true)\b", api_need.lower()))
    api_type = (answers.get("api_type") or "No especificada").strip()
    sections = _builder_sections(answers.get("sections", ""))
    checks = [
        "HTML semántico y estructura de encabezados: revisar en navegador.",
        "Diseño adaptable: comprobar anchos móvil, tablet y escritorio.",
        "Accesibilidad: teclado, foco visible, contraste, etiquetas y texto alternativo.",
        "Seguridad: no insertar secretos en HTML/JS; validar cualquier dato del servidor.",
        "Rendimiento: optimizar imágenes, limitar dependencias y evitar scripts innecesarios.",
        "Enlaces y navegación: verificar destinos y estados de error.",
    ]
    if api_requested:
        checks.extend([
            "API: definir contrato, esquema de entrada/salida, errores y autenticación antes de producción.",
            "Servidor: configurar CORS restrictivo, límites, validación y registros sin datos sensibles.",
            "Pruebas: crear pruebas unitarias e integración para cada endpoint.",
        ])
    return (
        "VΛLTRIX HTML — ESPECIFICACIÓN Y REVISIÓN DE INGENIERÍA\n"
        "====================================================\n\n"
        + ENGINEERING_PROFILE + "\n"
        + f"PROYECTO: {name}\nTIPO: {kind}\nOBJETIVO: {purpose}\n"
        + f"PLAN: {'VIP PLUS' if vip else 'FREE'}\n"
        + f"FUNCIONES SOLICITADAS: {features}\n"
        + f"SECCIONES: {', '.join(sections)}\n"
        + f"API: {'Base inicial solicitada; comportamiento personalizado pendiente de implementación' if api_requested else 'No solicitada / no incluida'}\n"
        + f"DETALLE API: {api_type}\n\n"
        + "LISTA DE CONTROL ANTES DE PUBLICAR\n"
        + "\n".join("- [ ] " + item for item in checks)
        + "\n\nESTADO HONESTO\n"
        + "- Archivos generados localmente mediante plantillas y reglas deterministas.\n"
        + "- Esta revisión no ejecuta un navegador, no realiza pruebas automáticas y no certifica seguridad.\n"
        + "- La API, si existe, es una estructura inicial; no implementa por sí sola la lógica de negocio solicitada.\n"
        + "- Revisa y prueba el proyecto antes de desplegarlo.\n"
    )


def build_api_guide(answers: dict) -> str:
    requested = (answers.get("api_type") or "No se especificó lógica personalizada.").strip()
    lines = [
        "VΛLTRIX WEB STUDIO - GUÍA DE API",
        "================================",
        "",
        "Qué es: una API es un servidor que recibe peticiones y devuelve datos en JSON.",
        "Incluido: GET /api/health comprueba el estado; GET /api/info devuelve APP_NAME.",
        "Seguridad básica: Helmet, límite JSON de 20 KB y 60 peticiones por minuto.",
        "Las demás rutas devuelven 404. Esta base NO implementa automáticamente tu lógica personalizada.",
        "No incluye base de datos, login, autenticación ni claves secretas.",
        "",
        "Instalación local: instala Node.js 18+, abre terminal en api/, ejecuta npm install y npm start.",
        "Pruebas: abre http://localhost:3000/api/health y http://localhost:3000/api/info.",
        "Conexión desde frontend: fetch(API_URL + '/api/health').then(r => r.json()).then(console.log).",
        "Sustituye API_URL por el dominio público y configura CORS para permitir solo tu frontend.",
        "",
        "Hosting: Vercel y Netlify alojan index.html y CSS. Railway aloja Express: Root Directory api/, Start Command npm start.",
        "GitHub Pages solo sirve archivos estáticos y no ejecuta Node.js.",
        "",
        "Lo que solicitaste para la API:",
        requested,
        "",
        "Antes de producción implementa y prueba las rutas, valida entradas y protege secretos en variables de entorno.",
        "Nunca subas .env al repositorio."
    ]
    return chr(10).join(lines)

def _builder_stock_photo_url(kind: str) -> str:
    """Fotografía editorial pública de Unsplash según el tipo de proyecto."""
    text_kind = (kind or "").casefold()
    choices = [
        (("gaming", "esport", "juego", "videojuego"), "photo-1542751371-adc38448a05e"),
        (("comunidad", "discord", "social"), "photo-1529156069898-49953e39b3ac"),
        (("tienda", "producto", "marca"), "photo-1523275335684-37898b6baf30"),
        (("evento", "promocionar", "promoción"), "photo-1492684223066-81342ee5ff30"),
        (("portafolio", "programación", "programacion", "dashboard", "aplicación", "aplicacion"), "photo-1498050108023-c5249f4df085"),
        (("negocio", "empresa", "servicio"), "photo-1497366754035-f200968a6e72"),
        (("restaurante", "comida"), "photo-1517248135467-4c7edcad34c4"),
        (("música", "musica", "artista"), "photo-1516280440614-37939bbacd81"),
        (("turismo", "viaje"), "photo-1500530855697-b586d89ba3ee"),
    ]
    photo_id = next((pid for words, pid in choices if any(word in text_kind for word in words)), "photo-1516321318423-f06f85e504b3")
    return f"https://images.unsplash.com/{photo_id}?auto=format&fit=crop&w=1400&q=88"


def build_builder_project(answers: dict, vip: bool, premium_finish: bool = False):
    """Crea una web estática original y una vista previa PNG. No ejecuta código generado."""
    name = (answers.get("name") or "Mi página").strip()[:90]
    purpose = (answers.get("purpose") or "Presentar un proyecto").strip()[:4000]
    kind = (answers.get("kind") or "Página informativa").strip()[:90]
    description = (answers.get("description") or purpose).strip()[:4000]
    language = (answers.get("language") or "Español").strip()[:40]
    style_hint = (answers.get("style") or "Moderno y limpio").strip()[:4000]
    primary, secondary = _builder_colors(style_hint + " " + (answers.get("extra") or ""))
    section_names = _builder_sections(answers.get("sections", ""))
    cta = (answers.get("cta") or "Conocer más").strip()[:70]
    cta_url = _builder_safe_link(answers.get("cta_url", ""))
    features = (answers.get("features") or "Diseño adaptable y navegación sencilla").strip()[:4000]
    # La API solo existe en el plan VIP PLUS; nunca confiar en valores enviados por FREE.
    api_need = (answers.get("api_need") or "No").strip()[:40] if vip else "No"
    api_type = (answers.get("api_type") or "").strip()[:2000] if vip else ""
    contact = (answers.get("contact") or "").strip()[:1000]
    extra = (answers.get("extra") or "").strip()[:4000]

    visual_request = (style_hint + " " + (answers.get("extra") or "")).lower()
    glass = any(word in visual_request for word in ("liquid glass", "glassmorphism", "glass", "cristal", "vidrio"))
    dark = any(word in (visual_request + " " + secondary).lower()
               for word in ("oscuro", "dark", "negro", "gaming", "neon", "liquid glass", "glass"))
    bg = "#10121A" if dark else "#F4F6FA"
    surface = "#191D29" if dark else "#FFFFFF"
    ink = "#F7F8FC" if dark else "#202433"
    muted = "#B7BDCC" if dark else "#626B7B"
    safe_name = html.escape(name)
    safe_purpose = html.escape(purpose)
    safe_description = html.escape(description)
    safe_kind = html.escape(kind)
    safe_cta = html.escape(cta)
    safe_contact = html.escape(contact)
    safe_features = html.escape(features)
    safe_extra = html.escape(extra)
    safe_sections = [html.escape(x[:90]) for x in section_names]
    photo_data = answers.get("photo_data")
    photo_ext = answers.get("photo_ext", "jpg")
    photo_placement = (answers.get("photo_request") or "Imagen destacada").strip()
    no_photo_requested = bool(re.match(r"^(?:no\\b|sin\\s+foto\\b|ninguna\\b|no\\s+quiero\\b)", photo_placement.lower()))
    photo_url = answers.get("photo_url", "")
    photo_src = f"assets/user-photo.{photo_ext}" if photo_data else photo_url
    photo_markup = (
        f'<figure class="photo-feature"><img src="{html.escape(photo_src, quote=True)}" alt="{html.escape(answers.get("photo_alt") or name, quote=True)}" loading="eager"><figcaption>{html.escape(photo_placement[:180])}</figcaption></figure>'
        if (photo_data or (photo_url and not no_photo_requested)) else ""
    )
    nav = "".join(f'<a href="#section-{i+1}">{label}</a>' for i, label in enumerate(safe_sections))
    cards = "".join(
        f'<article class="card" id="section-{i+1}"><span class="number">0{i+1}</span>'
        f'<h2>{label}</h2><p>{safe_description if i == 0 else safe_features if i == 1 else safe_extra or safe_purpose}</p></article>'
        for i, label in enumerate(safe_sections)
    )
    contact_section = f'<p class="contact">{safe_contact}</p>' if contact else '<p class="contact">Añade aquí tus datos de contacto.</p>'
    vip_controls = """<div class="vip-controls"><button class="ui-btn" id="themeToggle" type="button" aria-label="Cambiar tema">◐ Tema</button><button class="ui-btn menu-toggle" id="menuToggle" type="button" aria-expanded="false" aria-controls="siteNav">☰ Menú</button></div>""" if vip else ""
    html_page = f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{html.escape(description[:155], quote=True)}">
<title>{safe_name}</title>
<link rel="stylesheet" href="styles.css">
</head>
<body>
<header class="topbar"><a class="brand" href="#inicio">{safe_name}</a><nav id="siteNav">{nav}</nav>{vip_controls}</header>
<main>
<section class="hero" id="inicio">
<div class="hero-copy"><span class="eyebrow">{safe_kind}</span>
<h1>{safe_name}</h1>
<p class="lead">{safe_description}</p>
<a class="cta" href="{cta_url}">{safe_cta} <span aria-hidden="true">↗</span></a></div>
{photo_markup if any(w in photo_placement.lower() for w in ("hero", "portada", "banner", "principal", "inicio")) else ""}
</section>
<section class="section-grid" aria-label="Contenido principal">{cards}</section>
{photo_markup if photo_data and not any(w in photo_placement.lower() for w in ("hero", "portada", "banner", "principal", "inicio")) else ""}
<section class="contact-panel" id="contacto"><div><span class="eyebrow">HABLEMOS</span><h2>¿Lo hacemos realidad?</h2>{contact_section}</div><a class="cta" href="{cta_url}">{safe_cta}</a></section>
</main>
<footer>Creado con VΛLTRIX HTML · {html.escape(language)}</footer>
{"<script src='script.js' defer></script>" if vip else ""}
</body></html>"""

    css = f"""/* VΛLTRIX HTML · Hoja de estilos */
:root{{--primary:{primary};--bg:{bg};--surface:{surface};--ink:{ink};--muted:{muted};--secondary:{secondary};--radius:22px}}
*{{box-sizing:border-box}}
html{{scroll-behavior:smooth}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;line-height:1.65}}
a{{color:inherit;text-decoration:none}}
.topbar{{max-width:1180px;margin:auto;padding:22px 5%;display:flex;justify-content:space-between;align-items:center;gap:20px}}
.brand{{font-weight:850;letter-spacing:-.04em;font-size:1.15rem}}
nav{{display:flex;gap:18px;flex-wrap:wrap;color:var(--muted);font-size:.9rem}}
nav a:hover{{color:var(--primary)}}
main{{max-width:1180px;margin:auto;padding:36px 5% 80px}}
.hero{{padding:clamp(45px,9vw,110px) clamp(24px,7vw,90px);border-radius:32px;background:linear-gradient(135deg,var(--surface),color-mix(in srgb,var(--primary) 12%,var(--surface)));border:1px solid color-mix(in srgb,var(--primary) 28%,transparent)}}
.eyebrow{{color:var(--primary);font-size:.76rem;font-weight:800;letter-spacing:.16em;text-transform:uppercase}}
h1{{font-size:clamp(2.6rem,7vw,5.7rem);line-height:1.03;letter-spacing:-.065em;max-width:850px;margin:16px 0}}
.lead{{font-size:clamp(1rem,2vw,1.22rem);color:var(--muted);max-width:700px;margin:0 0 30px}}
.cta{{display:inline-flex;gap:16px;align-items:center;background:var(--primary);color:#fff;padding:13px 21px;border-radius:999px;font-weight:800;box-shadow:0 12px 30px color-mix(in srgb,var(--primary) 25%,transparent)}}
.section-grid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px;margin:24px 0}}
.card{{background:var(--surface);border:1px solid color-mix(in srgb,var(--ink) 10%,transparent);border-radius:var(--radius);padding:28px;min-height:210px}}
.number{{font-size:.78rem;color:var(--primary);font-weight:850}}
.card h2{{font-size:1.3rem;letter-spacing:-.03em;margin:18px 0 8px}}
.card p,.contact{{color:var(--muted);overflow-wrap:anywhere}}
.contact-panel{{display:flex;justify-content:space-between;align-items:center;gap:25px;padding:34px;margin-top:28px;background:var(--surface);border-radius:var(--radius)}}
.contact-panel h2{{font-size:clamp(1.5rem,3vw,2.4rem);margin:8px 0}}
footer{{text-align:center;padding:25px;color:var(--muted);font-size:.82rem}}
a:focus-visible{{outline:3px solid var(--primary);outline-offset:4px}}
@media(max-width:760px){{.topbar{{align-items:flex-start;flex-direction:column}}nav{{gap:12px}}.section-grid{{grid-template-columns:1fr}}.contact-panel{{align-items:flex-start;flex-direction:column}}main{{padding-top:18px}}}}
"""
    if any(word in visual_request for word in ("particula", "partícula", "particle", "estrellas", "stars", "polvo brillante")):
        css += """
/* Fondo con particulas decorativas */
body { background-image: radial-gradient(circle at 12% 22%, color-mix(in srgb,var(--primary) 70%,transparent) 0 1px, transparent 2px), radial-gradient(circle at 78% 34%, color-mix(in srgb,var(--primary) 55%,transparent) 0 1px, transparent 2px), radial-gradient(circle at 42% 78%, color-mix(in srgb,var(--primary) 48%,transparent) 0 1px, transparent 2px), radial-gradient(circle at 90% 82%, color-mix(in srgb,var(--primary) 62%,transparent) 0 1px, transparent 2px); background-size: 180px 180px, 230px 230px, 270px 270px, 310px 310px; }
.hero { box-shadow: 0 0 55px color-mix(in srgb,var(--primary) 14%,transparent); }
"""
    if glass:
        css += """
/* Liquid glass / glassmorphism */
body { background: radial-gradient(circle at 12% 8%, color-mix(in srgb,var(--primary) 25%,transparent), transparent 34%), var(--bg); }
.topbar, .hero, .card, .contact-panel {
  background: color-mix(in srgb, var(--surface) 66%, transparent);
  border: 1px solid color-mix(in srgb, #ffffff 24%, var(--primary));
  box-shadow: 0 18px 55px rgba(0,0,0,.16), inset 0 1px 0 rgba(255,255,255,.28);
  backdrop-filter: blur(22px) saturate(165%);
  -webkit-backdrop-filter: blur(22px) saturate(165%);
}
.hero { background: linear-gradient(135deg, color-mix(in srgb,var(--surface) 70%,transparent), color-mix(in srgb,var(--primary) 18%,transparent)); }
.card { transition: transform .25s ease, box-shadow .25s ease; }
.card:hover { transform: translateY(-6px); box-shadow: 0 24px 60px rgba(0,0,0,.22); }
"""
    css += """
/* VΛLTRIX DESIGN SYSTEM — acabado profesional para FREE y VIP */
:root { --shadow-soft:0 18px 55px rgba(0,0,0,.16); --ease:cubic-bezier(.2,.75,.25,1); }
body { min-height:100vh; background-image:radial-gradient(ellipse at 12% 4%,color-mix(in srgb,var(--primary) 17%,transparent),transparent 36%),radial-gradient(ellipse at 92% 42%,color-mix(in srgb,var(--primary) 9%,transparent),transparent 34%); }
.topbar { position:sticky;top:0;z-index:20;max-width:none;padding:16px max(5%,calc((100% - 1180px)/2));background:color-mix(in srgb,var(--bg) 78%,transparent);border-bottom:1px solid color-mix(in srgb,var(--ink) 9%,transparent);backdrop-filter:blur(18px); }
.brand:before { content:'';display:inline-block;width:10px;height:10px;margin-right:10px;border-radius:50%;background:var(--primary);box-shadow:0 0 22px var(--primary); }
nav a { padding:9px 12px;border-radius:999px;transition:background .2s,color .2s; }
nav a:hover { background:color-mix(in srgb,var(--primary) 12%,transparent); }
.hero { position:relative;isolation:isolate;overflow:hidden;min-height:390px;display:flex;flex-direction:column;justify-content:center;box-shadow:var(--shadow-soft); }
.hero:after { content:'';position:absolute;z-index:-1;width:360px;height:360px;right:-100px;top:-140px;border-radius:50%;border:1px solid color-mix(in srgb,var(--primary) 30%,transparent);box-shadow:0 0 0 35px color-mix(in srgb,var(--primary) 4%,transparent),0 0 0 75px color-mix(in srgb,var(--primary) 3%,transparent); }
h1 { max-width:900px;text-wrap:balance; }
.lead { line-height:1.85; }
.cta { transition:transform .22s var(--ease),box-shadow .22s var(--ease),filter .22s; }
.cta:hover { transform:translateY(-3px);filter:brightness(1.08);box-shadow:0 18px 38px color-mix(in srgb,var(--primary) 34%,transparent); }
.section-grid { grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:20px;margin:30px 0; }
.card { position:relative;overflow:hidden;box-shadow:0 10px 30px rgba(0,0,0,.07);transition:transform .25s var(--ease),border-color .25s,box-shadow .25s; }
.card:after { content:'';position:absolute;width:100px;height:100px;right:-48px;bottom:-55px;border-radius:50%;background:color-mix(in srgb,var(--primary) 13%,transparent); }
.card:hover { transform:translateY(-7px);border-color:color-mix(in srgb,var(--primary) 45%,transparent);box-shadow:var(--shadow-soft); }
.contact-panel { border:1px solid color-mix(in srgb,var(--primary) 22%,transparent);box-shadow:var(--shadow-soft); }
footer { margin-top:40px;border-top:1px solid color-mix(in srgb,var(--ink) 9%,transparent); }
::selection { background:var(--primary);color:white; }
@media(max-width:760px) { .topbar { position:relative;padding:18px 5%; } .hero { min-height:320px; } h1 { font-size:clamp(2.4rem,13vw,4rem); } }
@media(prefers-reduced-motion:reduce) { *,*::before,*::after { scroll-behavior:auto!important;transition:none!important;animation:none!important; } }
"""
    if premium_finish:
        css += """
/* VΛLTRIX FINAL POLISH — segunda pasada */
main { padding-top:54px; }
.hero { min-height:460px;padding:clamp(54px,10vw,125px);border-radius:38px; }
.hero .lead { max-width:760px;font-size:clamp(1.08rem,2.2vw,1.34rem); }
.section-grid { margin-top:34px;gap:24px; }
.card { min-height:245px;padding:34px;border-radius:28px; }
.card h2 { font-size:1.48rem; }
.contact-panel { padding:clamp(28px,5vw,54px);border-radius:30px; }
"""
    css += """
/* VΛLTRIX SIGNATURE MOTION + EDITORIAL LAYOUT */
body { overflow-x:hidden; background-attachment:fixed; }
body:before { content:'';position:fixed;inset:0;pointer-events:none;z-index:-1;background:radial-gradient(circle at 8% 18%,color-mix(in srgb,var(--primary) 13%,transparent),transparent 27%),radial-gradient(circle at 88% 78%,color-mix(in srgb,var(--secondary) 12%,transparent),transparent 30%); }
.topbar { width:100%; }
.hero { display:grid;grid-template-columns:minmax(0,1.15fr) minmax(260px,.85fr);align-items:center;gap:clamp(24px,5vw,68px);min-height:460px;padding:clamp(36px,6vw,78px);border-radius:34px;box-shadow:0 30px 90px rgba(0,0,0,.18);animation:valtrix-rise .85s both; }
.hero-copy { position:relative;z-index:1; }
.hero:after { animation:valtrix-orbit 18s linear infinite; }
h1 { font-size:clamp(3rem,7vw,6.2rem);line-height:.98;letter-spacing:-.075em;margin:18px 0 24px; }
.eyebrow { display:inline-flex;padding:9px 13px;border:1px solid color-mix(in srgb,var(--primary) 38%,transparent);border-radius:999px;background:color-mix(in srgb,var(--primary) 9%,transparent);backdrop-filter:blur(12px); }
.section-grid { grid-template-columns:repeat(auto-fit,minmax(min(100%,275px),1fr));gap:22px;margin:clamp(34px,6vw,76px) 0; }
.card { min-height:250px;padding:clamp(25px,3vw,38px);border-radius:26px;background:linear-gradient(145deg,color-mix(in srgb,var(--surface) 94%,transparent),color-mix(in srgb,var(--primary) 5%,var(--surface)));backdrop-filter:blur(16px); }
.card:nth-child(3n+2) { transform:translateY(18px); }
.card h2 { font-size:clamp(1.3rem,2vw,1.65rem);line-height:1.15; }
.number { display:inline-grid;place-items:center;width:42px;height:42px;border-radius:14px;background:color-mix(in srgb,var(--primary) 15%,transparent); }
.contact-panel { border-radius:30px;padding:clamp(28px,5vw,54px);background:linear-gradient(120deg,color-mix(in srgb,var(--surface) 95%,transparent),color-mix(in srgb,var(--primary) 9%,var(--surface)));backdrop-filter:blur(16px); }
.photo-feature { position:relative;margin:0;min-width:0;overflow:hidden;border-radius:28px;aspect-ratio:4/3;background:var(--surface);box-shadow:0 25px 65px rgba(0,0,0,.24); }
.photo-feature img { display:block;width:100%;height:100%;object-fit:cover;transition:transform .9s cubic-bezier(.2,.7,.2,1),filter .6s; }
.photo-feature:hover img { transform:scale(1.055);filter:saturate(1.08); }
.photo-feature figcaption { position:absolute;left:14px;right:14px;bottom:14px;padding:12px 16px;border:1px solid rgba(255,255,255,.2);border-radius:15px;background:rgba(10,12,18,.55);color:white;backdrop-filter:blur(14px);font-size:.82rem; }
.cta { min-height:50px;padding:15px 23px; }
@keyframes valtrix-rise { from { opacity:0;transform:translateY(24px); } to { opacity:1;transform:translateY(0); } }
@keyframes valtrix-orbit { to { transform:rotate(360deg); } }
@keyframes valtrix-float { 0%,100% { transform:translateY(0); } 50% { transform:translateY(-8px); } }
.card:nth-child(odd) .number { animation:valtrix-float 5s ease-in-out infinite; }
@media(max-width:760px) {
 .hero { grid-template-columns:1fr;min-height:0; }
 .card:nth-child(3n+2) { transform:none; }
 .photo-feature { aspect-ratio:16/10; }
}
@media(prefers-reduced-motion:reduce) {
 *,*::before,*::after { animation-duration:.01ms!important;animation-iteration-count:1!important;scroll-behavior:auto!important;transition-duration:.01ms!important; }
}
"""
    if vip:
        css += """
/* Controles VIP PLUS */
.vip-controls { display:flex; gap:10px; align-items:center; }
.ui-btn { border:1px solid color-mix(in srgb,var(--primary) 45%,transparent); background:var(--surface); color:var(--ink); border-radius:999px; padding:10px 15px; cursor:pointer; font:inherit; }
.menu-toggle { display:none; }
.reveal { opacity:0; transform:translateY(18px); transition:opacity .55s ease, transform .55s ease; }
.reveal.is-visible { opacity:1; transform:translateY(0); }
body.light-mode { --bg:#F2F5FA; --surface:rgba(255,255,255,.82); --ink:#202433; --muted:#626B7B; }
@media(max-width:760px) {
  .topbar { position:relative; }
  .menu-toggle { display:inline-flex; }
  nav#siteNav { display:none; width:100%; flex-direction:column; padding:14px; border-radius:18px; background:var(--surface); }
  nav#siteNav.is-open { display:flex; }
  .vip-controls { margin-left:auto; }
}
@media(prefers-reduced-motion:reduce) { .reveal,.card { transition:none; } html { scroll-behavior:auto; } }
"""
    js = """// Interacciones locales incluidas en VIP PLUS.
const nav = document.getElementById("siteNav");
const menuToggle = document.getElementById("menuToggle");
if (menuToggle && nav) {
  menuToggle.addEventListener("click", () => {
    const opened = nav.classList.toggle("is-open");
    menuToggle.setAttribute("aria-expanded", String(opened));
  });
}
const themeToggle = document.getElementById("themeToggle");
if (themeToggle) themeToggle.addEventListener("click", () => document.body.classList.toggle("light-mode"));
document.querySelectorAll('a[href^="#"]').forEach((link) => {
  link.addEventListener("click", (event) => {
    const target = document.querySelector(link.getAttribute("href"));
    if (target) { event.preventDefault(); target.scrollIntoView({ behavior: "smooth", block: "start" }); }
  });
});
const revealItems = document.querySelectorAll(".card, .hero, .contact-panel");
if ("IntersectionObserver" in window) {
  const observer = new IntersectionObserver((entries) => entries.forEach((entry) => {
    if (entry.isIntersecting) { entry.target.classList.add("is-visible"); observer.unobserve(entry.target); }
  }), { threshold: 0.12 });
  revealItems.forEach((item) => { item.classList.add("reveal"); observer.observe(item); });
}
"""
    wants_api = vip and bool(re.match(r"^(si|sí|yes|y|true)\b", api_need.lower()))
    api_files = {}
    if wants_api:
        api_files["api/server.js"] = """// API inicial segura para VΛLTRIX. Completa y revisa antes de publicar.
const express = require('express');
const helmet = require('helmet');
const rateLimit = require('express-rate-limit');
const app = express();
app.use(helmet());
app.use(express.json({ limit: '20kb' }));
app.use(rateLimit({ windowMs: 60 * 1000, limit: 60 }));
app.get('/api/health', (_req, res) => res.json({ ok: true, service: 'valtrix-api' }));
app.get('/api/info', (_req, res) => res.json({ name: process.env.APP_NAME || 'VΛLTRIX project' }));
// Rutas específicas: implementa aquí únicamente la lógica autorizada y validada.
app.use((_req, res) => res.status(404).json({ error: 'Not found' }));
const port = Number(process.env.PORT || 3000);
app.listen(port, () => console.log('API listening on ' + port));
"""
        api_files["api/package.json"] = """{
  "name": "valtrix-generated-api",
  "version": "1.0.0",
  "private": true,
  "scripts": { "start": "node server.js" },
  "dependencies": {
    "express": "^4.21.2",
    "helmet": "^8.0.0",
    "express-rate-limit": "^7.5.0"
  }
}
"""
        api_files["api/.env.example"] = "PORT=3000\nAPP_NAME=VΛLTRIX project\n"
        api_files["api/API-NOTES.txt"] = (
            "Solicitud descrita por el usuario:\n" + api_type + "\n\n"
            "Se entrega una base de API con health/info, límites de petición y cabeceras seguras. "
            "No contiene claves reales, autenticación, base de datos ni endpoints privados. "
            "Completa y prueba las rutas antes de desplegar. Nunca subas .env al repositorio.\n"
        )
        api_files["api/GUIA-API.txt"] = build_api_guide(answers)

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("index.html", html_page)
        archive.writestr("styles.css", css)
        if vip:
            archive.writestr("ENGINEERING-REVIEW.txt", build_engineering_review(answers, vip))
            archive.writestr(
                "FUNCIONES-Y-ALCANCE.txt",
                "VΛLTRIX HTML — QUÉ HACE ESTE PROYECTO\n"
                "=====================================\n\n"
                "Implementado: estructura semántica, menú de secciones, CTA, diseño responsive y controles VIP.\n"
                "Solicitudes y requisitos: " + features + "\n" + extra + "\n\n"
                "Las funciones personalizadas y la API requieren lógica, configuración y pruebas antes de producción.\n"
            )
            archive.writestr("VIP-ADVANCED-SPEC.txt", "VIP PLUS STUDIO\nEstilo: " + style_hint + "\nFunciones: " + features + "\nAPI solicitada: " + api_type + "\nDetalles: " + extra + "\n")
            archive.writestr("README.txt",
                "VΛLTRIX PAGE CREATOR VIP PLUS\n"
                f"Nombre: {name}\nTipo: {kind}\nObjetivo: {purpose}\n"
                "Abre index.html. Personaliza styles.css. Revisa script.js y completa las funciones personalizadas.\n"
                + ("Incluye carpeta api/ con una base inicial que debes completar y probar.\n" if api_files else "")
                + "No se han creado claves, cuentas ni secretos.\n"
            )
            archive.writestr("script.js", js)
            for path, content in api_files.items():
                archive.writestr(path, content)
        if photo_data:
            archive.writestr(f"assets/user-photo.{photo_ext}", photo_data)

    width, height = 1200, 850
    image = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(image)
    font_small = _builder_font(17)
    font_body = _builder_font(22)
    font_title = _builder_font(58, True)
    font_heading = _builder_font(28, True)
    font_brand = _builder_font(23, True)
    draw.rounded_rectangle((38, 28, width-38, height-28), radius=24, fill=surface, outline=primary, width=2)
    draw.rounded_rectangle((38, 28, width-38, 88), radius=24, fill="#252938" if dark else "#E9ECF3")
    draw.ellipse((62, 51, 78, 67), fill="#F26B6B")
    draw.ellipse((88, 51, 104, 67), fill="#F0C35B")
    draw.ellipse((114, 51, 130, 67), fill="#58BD83")
    draw.rounded_rectangle((205, 43, 995, 73), radius=12, fill=bg)
    _safe_preview_text(draw, (225, 48), "preview · VALTRIX HTML", font_small, muted)
    _safe_preview_text(draw, (88, 125), name[:54], font_brand, ink)
    _safe_preview_text(draw, (88, 205), kind[:65], font_small, primary)
    title_lines = textwrap.wrap(name, width=27)[:2]
    y = 245
    for line in title_lines:
        _safe_preview_text(draw, (88, y), line, font_title, ink)
        y += 72
    desc_lines = textwrap.wrap(description, width=78)[:3]
    y += 8
    for line in desc_lines:
        _safe_preview_text(draw, (92, y), line, font_body, muted)
        y += 34
    draw.rounded_rectangle((88, y+24, 335, y+82), radius=25, fill=primary)
    _safe_preview_text(draw, (112, y+40), cta[:22], font_small, "#FFFFFF")
    card_y = min(y+125, 600)
    gap = 18
    card_w = (width - 2*88 - 2*gap) // 3
    for i, label in enumerate(section_names[:3]):
        x = 88 + i*(card_w+gap)
        draw.rounded_rectangle((x, card_y, x+card_w, card_y+150), radius=18,
                               fill=bg, outline="#41495B" if dark else "#DCE1EA", width=2)
        _safe_preview_text(draw, (x+20, card_y+22), f"0{i+1}", font_small, primary)
        _safe_preview_text(draw, (x+20, card_y+60), label[:22], font_heading, ink)
        _safe_preview_text(draw, (x+20, card_y+105), "Contenido de seccion", font_small, muted)
    if photo_data:
        try:
            from PIL import ImageOps
            uploaded = Image.open(io.BytesIO(photo_data)).convert("RGB")
            uploaded = ImageOps.fit(uploaded, (365, 250), method=Image.Resampling.LANCZOS)
            photo_mask = Image.new("L", (365, 250), 0)
            ImageDraw.Draw(photo_mask).rounded_rectangle((0, 0, 364, 249), radius=24, fill=255)
            image.paste(uploaded, (width - 88 - 365, 175), photo_mask)
            draw.rounded_rectangle((width - 88 - 365, 175, width - 88, 425), radius=24, outline=primary, width=3)
        except Exception:
            log.exception("No se pudo incluir la foto en la vista previa")
    elif photo_url:
        # Si la descarga de la foto no estuvo disponible, muestra una composición editorial,
        # nunca el círculo vacío anterior.
        draw.rounded_rectangle((width - 88 - 365, 175, width - 88, 425), radius=24, fill=primary, outline=primary, width=3)
        draw.rounded_rectangle((width - 335, 210, width - 105, 390), radius=20, fill=surface)
        draw.ellipse((width - 280, 235, width - 160, 355), fill=primary)
        _safe_preview_text(draw, (width - 315, 365), "IMAGEN DESTACADA", font_small, ink)
    else:
        draw.rounded_rectangle((width - 88 - 365, 175, width - 88, 425), radius=24, fill=surface, outline=primary, width=2)
        _safe_preview_text(draw, (width - 335, 285), "SIN FOTOGRAFÍA", font_small, muted)
    _safe_preview_text(draw, (88, 790), "DISENO RESPONSIVE · " + ("VIP PLUS" if vip else "FREE"), font_small, muted)
    preview = io.BytesIO()
    image.save(preview, format="PNG", optimize=True)
    return zip_buffer.getvalue(), preview.getvalue(), {
        "name": name, "vip": vip, "api": bool(api_files), "sections": len(section_names),
        "style": style_hint, "features": features, "glass": glass,
        "particles": any(word in visual_request for word in ("particula", "partícula", "particle", "estrellas", "stars", "polvo brillante")),
        "requested_api": api_need, "photo": bool(photo_data or photo_url),
        "photo_placement": photo_placement
    }


class BuilderStepTwoView(discord.ui.View):
    def __init__(self, vip: bool, answers: dict):
        super().__init__(timeout=600)
        self.vip, self.answers = vip, dict(answers)

    @discord.ui.button(label="CONTINUAR • DISEÑO VISUAL", emoji="🎨", style=discord.ButtonStyle.primary)
    async def continue_step(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(BuilderStepTwo(self.vip, self.answers))


class BuilderStepThreeView(discord.ui.View):
    def __init__(self, vip: bool, answers: dict):
        super().__init__(timeout=600)
        self.vip, self.answers = vip, dict(answers)

    @discord.ui.button(label="CONTINUAR • FUNCIONES Y DETALLES", emoji="⚙️", style=discord.ButtonStyle.primary)
    async def continue_step(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(BuilderStepThree(self.vip, self.answers))


class BuilderStepTwo(discord.ui.Modal):
    def __init__(self, vip: bool, answers: dict):
        super().__init__(title="VΛLTRIX • Diseño visual", timeout=600)
        self.vip, self.answers = vip, dict(answers)
        self.style = discord.ui.Label(
            text="Estilo visual",
            description="Describe fondo, colores, luces, partículas, letras y animaciones; sin códigos HEX.",
            component=discord.ui.TextInput(
                style=discord.TextStyle.paragraph,
                placeholder="Ej.: oscuro negro y rojo, partículas flotantes, luces, Liquid Glass, botones brillantes...",
                max_length=4000
            )
        )
        self.sections = discord.ui.Label(
            text="Secciones y contenido",
            description="Indica cada bloque y qué mostrará. Ej.: Inicio, Galería, Normas y Contacto.",
            component=discord.ui.TextInput(placeholder="Inicio, Galería, Comunidad, Normas...", max_length=1000)
        )
        self.cta = discord.ui.Label(
            text="Texto del botón principal",
            description="Texto visible del botón principal. Ej.: Unirme, Comprar o Ver más.",
            component=discord.ui.TextInput(max_length=100, required=False, default="Conocer más")
        )
        self.cta_url = discord.ui.Label(
            text="Enlace del botón",
            description="Página que se abrirá al pulsar. Pega un enlace https://; opcional.",
            component=discord.ui.TextInput(placeholder="https://discord.gg/...", max_length=500, required=False)
        )
        self.photo_request = discord.ui.Label(
            text="¿Deseas colocar una foto? ¿Dónde y cómo?",
            description="Di sí/no y, si sí, indica ubicación y aspecto: hero, galería, tarjeta, recorte, bordes, etc.",
            component=discord.ui.TextInput(style=discord.TextStyle.paragraph, max_length=1000, required=False, placeholder="Sí. En el hero a la derecha, grande, recorte panorámico con bordes redondeados."))
        for item in (self.style, self.sections, self.cta, self.cta_url, self.photo_request):
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction):
        self.answers.update({"style": self.style.component.value,
                             "sections": self.sections.component.value, "cta": self.cta.component.value,
                             "cta_url": self.cta_url.component.value,
                             "photo_request": self.photo_request.component.value})
        await interaction.response.send_message(
            "✅ **Parte 2 guardada.** Pulsa el botón para continuar con funciones, API y detalles extra.",
            view=BuilderStepThreeView(self.vip, self.answers), ephemeral=True
        )



class DeploymentPlatformSelect(discord.ui.Select):
    def __init__(self, api_enabled: bool):
        self.api_enabled = api_enabled
        options = [
            discord.SelectOption(label="Vercel", value="vercel", description="Frontend estático", emoji="🔺"),
            discord.SelectOption(label="Netlify", value="netlify", description="Frontend estático", emoji="🌐"),
            discord.SelectOption(label="GitHub Pages", value="github", description="Frontend estático", emoji="🐙"),
            discord.SelectOption(label="Railway", value="railway", description="API / servidor Node.js", emoji="🚂"),
        ]
        super().__init__(placeholder="¿Dónde vas a subir tu página?", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        guides = {
            "vercel": ("▲ VERCEL • FRONTEND", "1. Entra en https://vercel.com/ y conecta GitHub.\n2. Importa el repositorio o prepara los archivos descomprimidos.\n3. Asegúrate de que index.html quede en la raíz publicada.\n4. Para HTML/CSS puro no necesitas Build Command.\n5. Pulsa Deploy. Vercel aloja el frontend, no la API Express."),
            "netlify": ("🌐 NETLIFY • FRONTEND", "1. Entra en https://app.netlify.com/.\n2. Descomprime el ZIP.\n3. Usa Add new site → Deploy manually y arrastra la carpeta que contiene index.html.\n4. Espera la URL .netlify.app. Netlify aloja el frontend; la API va por separado."),
            "github": ("🐙 GITHUB PAGES • FRONTEND", "1. Crea un repositorio en https://github.com/.\n2. Sube index.html y styles.css a la raíz.\n3. Abre Settings → Pages.\n4. Selecciona Deploy from a branch, main y /(root).\n5. Guarda y espera la URL. GitHub Pages no ejecuta Node.js."),
            "railway": ("🚂 RAILWAY • API / SERVIDOR", "1. Entra en https://railway.com/ y crea un proyecto desde GitHub.\n2. Configura Root Directory como api/.\n3. Start Command: npm start.\n4. Genera un dominio en Settings → Networking.\n5. Prueba /api/health y /api/info. No subas .env.")
        }
        title, body = guides[self.values[0]]
        if self.values[0] == "railway" and not self.api_enabled:
            body += "\n\nEste proyecto no contiene API; Railway no es necesario para HTML/CSS."
        elif self.values[0] != "railway" and self.api_enabled:
            body += "\n\nTu ZIP contiene api/: publícala por separado en Railway u otro hosting Node.js."
        await interaction.response.send_message(embed=discord.Embed(title=title, description=body, color=COLOR), ephemeral=True)


class DeploymentPlatformView(discord.ui.View):
    def __init__(self, api_enabled: bool):
        super().__init__(timeout=300)
        self.add_item(DeploymentPlatformSelect(api_enabled))


class DeploymentHelpButton(discord.ui.Button):
    def __init__(self, api_enabled: bool):
        super().__init__(label="¿Dónde vas a subirla?", emoji="🚀", style=discord.ButtonStyle.primary, row=2)
        self.api_enabled = api_enabled

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_message("🚀 **ELIGE TU PLATAFORMA**\nSelecciona dónde publicar tu proyecto.", view=DeploymentPlatformView(self.api_enabled), ephemeral=True)

class BuilderDownloadView(discord.ui.View):
    def __init__(self, zip_data: bytes, project_name: str, api_enabled: bool = False):
        super().__init__(timeout=900)
        self.zip_data = zip_data
        self.project_name = safe_name(project_name)
        self.add_item(DeploymentHelpButton(api_enabled))

    @discord.ui.button(label="Descargar ZIP", emoji="📦", style=discord.ButtonStyle.success)
    async def download_zip(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(
            "📦 Aquí tienes el proyecto completo en un solo ZIP.",
            file=discord.File(io.BytesIO(self.zip_data), filename=f"{self.project_name}-VALTRIX.zip"),
            ephemeral=True
        )

    @discord.ui.button(label="Archivos separados", emoji="📁", style=discord.ButtonStyle.primary)
    async def download_separate(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            with zipfile.ZipFile(io.BytesIO(self.zip_data), "r") as archive:
                files = [
                    discord.File(io.BytesIO(archive.read(name)), filename=name.replace("/", "-"))
                    for name in archive.namelist() if not name.endswith("/")
                ]
            await interaction.response.send_message(
                f"📁 Proyecto separado en **{len(files)} archivos**. Se enviarán en grupos para respetar el límite de Discord.",
                files=files[:10], ephemeral=True
            )
            for offset in range(10, len(files), 10):
                await interaction.followup.send(
                    files=files[offset:offset + 10], ephemeral=True
                )
        except Exception:
            log.exception("No se pudieron preparar los archivos separados")
            await interaction.response.send_message(
                "❌ No pude preparar los archivos separados. Prueba la opción ZIP.",
                ephemeral=True
            )


class BuilderRefineView(discord.ui.View):
    def __init__(self, answers: dict, vip: bool, zip_data: bytes, info: dict):
        super().__init__(timeout=900)
        self.answers = dict(answers)
        self.vip = vip
        self.zip_data = zip_data
        self.info = dict(info)

    @discord.ui.button(label="Sí, complétala y mejórala", emoji="✨", style=discord.ButtonStyle.success)
    async def refine_yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(thinking=True, ephemeral=True)
        try:
            refined_zip, refined_preview, refined_info = await asyncio.wait_for(
                asyncio.to_thread(build_builder_project, self.answers, self.vip, True), timeout=35
            )
            embed = discord.Embed(
                title="✨ VΛLTRIX • Página completada y refinada",
                description=(
                    f"**Proyecto:** {refined_info['name']}\n"
                    "**Mejoras aplicadas:** jerarquía visual más marcada, composición ampliada, "
                    "tarjetas con más presencia, espaciado refinado, mejor adaptación móvil y "
                    "acabado visual de segunda pasada.\n\n"
                    f"**Archivos incluidos:** {len(zipfile.ZipFile(io.BytesIO(refined_zip)).namelist())}. "
                    "Elige ZIP o archivos separados."
                ), color=COLOR
            )
            embed.set_image(url="attachment://preview-refinada.png")
            await interaction.followup.send(
                embed=embed,
                files=[discord.File(io.BytesIO(refined_preview), filename="preview-refinada.png")],
                view=BuilderDownloadView(refined_zip, refined_info["name"], bool(refined_info.get("api", False))), ephemeral=True
            )
        except Exception:
            log.exception("Error en la segunda pasada de acabado")
            await interaction.followup.send(
                "❌ No pude completar la segunda pasada. La primera versión sigue disponible; usa el mensaje anterior.",
                ephemeral=True
            )

    @discord.ui.button(label="No, así está bien", emoji="👌", style=discord.ButtonStyle.secondary)
    async def refine_no(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(
            "Perfecto. No haré cambios adicionales. Elige cómo quieres recibir tu página:",
            view=BuilderDownloadView(self.zip_data, self.info["name"], bool(self.info.get("api", False))), ephemeral=True
        )


async def deliver_builder_result(interaction: discord.Interaction, answers: dict, vip: bool):
    e_work = "<a:dexload:1579024047906492426>"
    e_done = "<a:dexdone:1579023825700524123>"

    async def progress(stage: str, detail: str, percent: int, finished: bool = False):
        bar_count = max(0, min(10, round(percent / 10)))
        bar = "▰" * bar_count + "▱" * (10 - bar_count)
        progress_embed = discord.Embed(
            title="VΛLTRIX  /  WEB STUDIO",
            description=f"**{e_done if finished else e_work} {stage}**\n{detail}\n\n{bar}  **{percent}%**",
            color=COLOR
        )
        progress_embed.set_footer(text="VΛLTRIX • Preparación de tu proyecto")
        await interaction.edit_original_response(embed=progress_embed)

    try:
        # Nunca permitir que un estado o campo manipulado de FREE active una API.
        answers = dict(answers)
        if not vip:
            answers.pop("api_need", None)
            answers.pop("api_type", None)
        # Si no pidió expresamente omitir imágenes y no subió una, integrar una fotografía
        # pública de alta resolución adecuada al tipo de página.
        photo_request = (answers.get("photo_request") or "").strip().lower()
        explicit_no_photo = bool(re.match(r"^(?:no\\b|sin\\s+foto\\b|ninguna\\b|no\\s+quiero\\b)", photo_request))
        if not answers.get("photo_data") and not explicit_no_photo:
            try:
                from aiohttp import ClientSession, ClientTimeout
                photo_url = _builder_stock_photo_url(answers.get("kind", ""))
                async with ClientSession(timeout=ClientTimeout(total=9, connect=4)) as session:
                    async with session.get(photo_url, allow_redirects=True) as response:
                        if response.status == 200 and (response.headers.get("Content-Type", "").lower().startswith("image/")):
                            image_bytes = await response.read()
                            if 1024 < len(image_bytes) <= 8 * 1024 * 1024:
                                answers["photo_data"] = image_bytes
                                answers["photo_ext"] = "jpg"
                                answers["photo_alt"] = f"Imagen ilustrativa para {answers.get('kind', 'el proyecto')}"
                                answers["photo_request"] = answers.get("photo_request") or "Imagen destacada"
            except Exception:
                log.warning("No se pudo descargar la fotografía de muestra; se conservará una alternativa visual.", exc_info=True)
                answers["photo_url"] = _builder_stock_photo_url(answers.get("kind", ""))
        await progress("Analizando tu solicitud", "Organizando secciones, estilo visual y fotografía…", 12)
        zip_data, preview_data, info = await asyncio.wait_for(
            asyncio.to_thread(build_builder_project, answers, vip), timeout=55
        )
        await progress("Generando y revisando archivos", "La estructura HTML, CSS y los recursos están preparados. Comprobando el paquete…", 72)
        with zipfile.ZipFile(io.BytesIO(zip_data), "r") as check_zip:
            bad_file = check_zip.testzip()
            names = check_zip.namelist()
            if bad_file:
                raise ValueError(f"ZIP dañado: {bad_file}")
            if "index.html" not in names or "styles.css" not in names:
                raise ValueError("Faltan los archivos principales HTML/CSS.")
        if not preview_data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("La vista previa no es un PNG válido.")
        await progress("Preparando la entrega", f"{len(names)} archivos verificados. Preparando vista previa y descargas…", 92)

        embed = discord.Embed(
            title="✨ Tu página profesional está preparada",
            description=(
                f"**Nombre:** {info['name']}\n"
                f"**Plan:** {'👑 VIP PLUS' if info['vip'] else '🌐 FREE'}\n"
                f"**Secciones:** {info['sections']}\n"
                f"**Estilo:** {info['style'][:220]}\n"
                + ("**Fotografía integrada:** Sí — " + info.get("photo_placement", "")[:140] + "\n" if info.get("photo") else "**Fotografía integrada:** No se adjuntó ninguna.\n")
                + "\n**Acabado visual:** sistema editorial, capas de profundidad, tarjetas elaboradas, microinteracciones, animaciones CSS, responsive y respeto por movimiento reducido.\n"
                + ("**VIP PLUS:** menú móvil, cambio de tema, desplazamiento suave y animaciones JavaScript.\n" if info["vip"] else "**FREE:** solo HTML + CSS; incluye animaciones CSS sin JavaScript.\n")
                + ("**API:** se adjunta un esqueleto inicial; las rutas específicas requieren implementación y pruebas.\n" if info["api"] else "")
                + f"\n**Archivos:** {len(names)}. Elige ZIP o archivos separados después de revisar la página.\n"
                + "La vista previa es ilustrativa; revisa el sitio en navegador antes de publicarlo."
            ), color=COLOR
        )
        if info.get("api"):
            embed.add_field(
                name="🔌 API INCLUIDA • QUÉ HACE Y CÓMO USARLA",
                value="El ZIP incluye api/GUIA-API.txt con endpoints, instalación, pruebas, conexión desde la web y publicación. Incluye /api/health y /api/info; la lógica personalizada solicitada todavía debe implementarse y probarse.",
                inline=False
            )
        embed.set_image(url="attachment://preview.png")
        await progress("Entrega lista", "Los archivos pasaron la verificación básica del ZIP y la vista previa.", 100, True)
        await interaction.followup.send(
            embed=embed, files=[discord.File(io.BytesIO(preview_data), filename="preview.png")],
            view=BuilderRefineView(answers, vip, zip_data, info)
        )
    except asyncio.TimeoutError:
        await progress("La generación tardó demasiado", "No se completó dentro del tiempo permitido. No se entregó un ZIP incompleto.", 0)
        await interaction.followup.send("⏳ El generador tardó demasiado. Vuelve a intentarlo.", ephemeral=True)
    except Exception:
        log.exception("Error generando página desde el cuestionario")
        try:
            await progress("No se pudo completar la entrega", "Se detectó un error al generar o verificar los archivos. No se enviará un paquete incompleto.", 0)
        except Exception:
            pass
        await interaction.followup.send("❌ No pude generar el proyecto. Revisa los registros e inténtalo otra vez.", ephemeral=True)


class BuilderPhotoUploadView(discord.ui.View):
    def __init__(self, answers: dict, vip: bool, owner_id: int):
        super().__init__(timeout=900)
        self.answers, self.vip, self.owner_id = dict(answers), vip, owner_id

    async def _finish(self, interaction: discord.Interaction, with_photo: bool):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Este cuestionario pertenece a otra persona.", ephemeral=True)
        await interaction.response.defer(thinking=True, ephemeral=True)
        if not with_photo:
            self.answers["photo_request"] = "no"
        if with_photo:
            if interaction.channel is None:
                return await interaction.followup.send("No encuentro el ticket para buscar la foto.", ephemeral=True)
            found = None
            async for message in interaction.channel.history(limit=35):
                if message.author.id != self.owner_id:
                    continue
                for attachment in message.attachments:
                    content_type = (attachment.content_type or "").lower()
                    ext = attachment.filename.rsplit(".", 1)[-1].lower() if "." in attachment.filename else ""
                    if content_type in ("image/jpeg", "image/png", "image/webp") and ext in ("jpg", "jpeg", "png", "webp"):
                        found = attachment
                        break
                if found:
                    break
            if not found:
                return await interaction.followup.send(
                    "No encontré una foto tuya reciente. Adjunta JPG, PNG o WEBP en este ticket y vuelve a pulsar el botón. Máximo 8 MB.",
                    ephemeral=True
                )
            if found.size > 8 * 1024 * 1024:
                return await interaction.followup.send("La imagen supera 8 MB. Envía una versión más ligera.", ephemeral=True)
            self.answers["photo_data"] = await found.read()
            self.answers["photo_ext"] = "jpg" if found.filename.lower().endswith((".jpg", ".jpeg")) else found.filename.rsplit(".", 1)[-1].lower()
            self.answers["photo_alt"] = self.answers.get("name", "Fotografía del proyecto")
        await deliver_builder_result(interaction, self.answers, self.vip)

    @discord.ui.button(label="Ya adjunté mi foto • Generar", emoji="🖼️", style=discord.ButtonStyle.success)
    async def with_photo(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._finish(interaction, True)

    @discord.ui.button(label="Generar sin foto", emoji="➡️", style=discord.ButtonStyle.secondary)
    async def without_photo(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._finish(interaction, False)


class BuilderStepThree(discord.ui.Modal):
    def __init__(self, vip: bool, answers: dict):
        super().__init__(title="VΛLTRIX • Funciones y detalles", timeout=600)
        self.vip, self.answers = vip, dict(answers)
        self.features = discord.ui.Label(text="Funciones de la página", description="Di qué hará cada botón, menú, galería o buscador. Ej.: abrir, filtrar o mostrar.", component=discord.ui.TextInput(style=discord.TextStyle.paragraph, placeholder="Describe el comportamiento paso a paso; si no sabes, explica tu idea.", max_length=4000, required=False))
        self.contact = discord.ui.Label(text="Contacto y redes", description="Pega solo datos públicos que quieras mostrar: Discord, correo o redes.", component=discord.ui.TextInput(max_length=1000, required=False))
        self.extra = discord.ui.Label(text="Otros detalles", description="Añade ejemplos, referencias o requisitos que falten. Es opcional.", component=discord.ui.TextInput(style=discord.TextStyle.paragraph, max_length=4000, required=False))
        self.add_item(self.features)
        if vip:
            self.api_need = discord.ui.Label(text="¿Necesita una API?", description="VIP PLUS: responde Sí si requiere datos, cuentas, base de datos o servicios externos.", component=discord.ui.TextInput(max_length=40, required=False, default="No"))
            self.api_type = discord.ui.Label(text="Qué debe hacer la API", description="Describe datos, entradas, respuestas, permisos y conexiones que necesitas.", component=discord.ui.TextInput(style=discord.TextStyle.paragraph, max_length=2000, required=False, placeholder="Ej.: consultar estadísticas públicas y guardar preferencias..."))
            self.add_item(self.api_need)
            self.add_item(self.api_type)
        self.add_item(self.contact)
        self.add_item(self.extra)

    async def on_submit(self, interaction: discord.Interaction):
        self.answers.update({"features": self.features.component.value,
                             "contact": self.contact.component.value,
                             "extra": self.extra.component.value})
        if self.vip:
            self.answers["api_need"] = self.api_need.component.value
            self.answers["api_type"] = self.api_type.component.value
        else:
            self.answers.pop("api_need", None)
            self.answers.pop("api_type", None)
        wants_photo = self.answers.get("photo_request", "").strip().lower()
        no_photo = bool(re.match(r"^(?:no\b|sin\s+foto\b|ninguna\b|no\s+quiero\b)", wants_photo))
        if wants_photo and not no_photo:
            await interaction.response.send_message(
                "🖼️ **Fotografía del proyecto**\n"
                "Adjunta una imagen JPG, PNG o WEBP directamente en este ticket. "
                "El bot la integrará según la ubicación y el estilo que describiste. "
                "Después pulsa **Ya adjunté mi foto • Generar**. Si prefieres no usar una, pulsa el otro botón.",
                view=BuilderPhotoUploadView(self.answers, self.vip, interaction.user.id), ephemeral=True
            )
        else:
            await interaction.response.defer(thinking=True, ephemeral=True)
            await deliver_builder_result(interaction, self.answers, self.vip)


BUILDER_PAGE_TYPES = [
    ("Promocionar", "Dar a conocer un servidor, marca, proyecto o evento"),
    ("Comunidad", "Comunidad gaming, social, fans o grupos"),
    ("Tienda online", "Catálogo de productos y escaparate de ventas"),
    ("Landing page", "Página de presentación con un objetivo y botón principal"),
    ("Portafolio", "Mostrar trabajos, proyectos y habilidades"),
    ("Negocio o empresa", "Presentar servicios, equipo y datos de contacto"),
    ("Gaming / eSports", "Equipos, torneos, clanes, rankings y noticias"),
    ("Servidor de Discord", "Invitación, ventajas, normas y canales"),
    ("Evento", "Fecha, horario, ubicación e inscripción"),
    ("Blog o noticias", "Publicaciones, artículos y novedades"),
    ("Comida y restaurante", "Menú, carta, reservas y ubicación"),
    ("Música o artista", "Lanzamientos, álbumes, vídeos y fechas"),
    ("Educación o curso", "Lecciones, información e inscripción"),
    ("Comunidad de creadores", "Perfiles, contenido y colaboraciones"),
    ("Aplicación web", "Interfaz de una herramienta o panel web"),
    ("Dashboard / panel", "Estadísticas, tarjetas, controles y gráficos"),
    ("Documentación", "Guías, tutoriales, preguntas frecuentes"),
    ("Inmobiliaria", "Propiedades, galerías y contacto"),
    ("Turismo y viajes", "Destinos, paquetes y reservas"),
    ("Salud y bienestar", "Información de servicios y citas"),
    ("Organización sin fines de lucro", "Campañas, donaciones e información"),
    ("Página personal", "Biografía, enlaces y redes sociales"),
    ("Foro o comunidad de ayuda", "Preguntas, respuestas y recursos"),
    ("Galería / showcase", "Imágenes, vídeos y colecciones"),
    ("Otro / personalizado", "Describe cualquier idea que no aparezca aquí"),
]


class BuilderPageTypeSelect(discord.ui.Select):
    def __init__(self, vip: bool):
        self.vip = vip
        options = [
            discord.SelectOption(label=label, description=desc, value=label)
            for label, desc in BUILDER_PAGE_TYPES
        ]
        super().__init__(
            placeholder="Elige qué tipo de página quieres crear...",
            min_values=1, max_values=1, options=options
        )

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(BuilderStepOne(self.vip, self.values[0]))


class BuilderPageTypeView(discord.ui.View):
    def __init__(self, vip: bool):
        super().__init__(timeout=300)
        self.add_item(BuilderPageTypeSelect(vip))


class BuilderStepOne(discord.ui.Modal):
    def __init__(self, vip: bool, selected_kind: str):
        super().__init__(title="VΛLTRIX • Tu nueva página", timeout=600)
        self.vip = vip
        self.name = discord.ui.Label(text="Nombre de la página", description="Nombre visible en el encabezado y la pestaña del navegador.", component=discord.ui.TextInput(max_length=90, placeholder="Ej.: VΛLTRIX Community"))
        self.kind = discord.ui.Label(text="Tipo de página elegido", description="Categoría seleccionada antes; orienta la estructura de la página.", component=discord.ui.TextInput(placeholder="Tipo seleccionado", max_length=90, default=selected_kind))
        self.purpose = discord.ui.Label(text="Objetivo de la página", description="¿Qué quieres lograr? Ej.: presentar mi comunidad y atraer miembros.", component=discord.ui.TextInput(style=discord.TextStyle.paragraph, max_length=4000, placeholder="Explica para qué servirá. Puedes escribir poco o mucho."))
        self.description = discord.ui.Label(text="Texto principal", description="Texto inicial que verá la visita: presentación, frase o explicación.", component=discord.ui.TextInput(style=discord.TextStyle.paragraph, max_length=4000, placeholder="Pega el texto completo o describe la idea si aún no lo tienes."))
        self.language = discord.ui.Label(text="Idioma", description="Idioma de títulos, botones y textos. Ej.: español o inglés.", component=discord.ui.TextInput(max_length=50, required=False, default="Español"))
        for item in (self.name, self.kind, self.purpose, self.description, self.language):
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction):
        answers = {"name": self.name.component.value, "kind": self.kind.component.value,
                   "purpose": self.purpose.component.value, "description": self.description.component.value,
                   "language": self.language.component.value}
        await interaction.response.send_message(
            "✅ **Parte 1 guardada.** Ahora pulsa el botón para configurar el diseño, colores y estilo visual.",
            view=BuilderStepTwoView(self.vip, answers), ephemeral=True
        )


class BuilderStartView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(CloseTicketButton())

    @discord.ui.button(label="Dame ideas para mi página", emoji="💡", style=discord.ButtonStyle.secondary, row=1, custom_id="valtrix:builder:ideas")
    async def ideas(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = discord.Embed(title="💡 VΛLTRIX • INSPIRACIÓN WEB", description="Puedes combinar ideas o describir una completamente diferente.", color=COLOR)
        embed.add_field(name="🎮 Gaming / comunidad", value="Perfiles, rankings, eventos, galería de clips, noticias, normas y botón para unirse a Discord.", inline=False)
        embed.add_field(name="🛍️ Tienda / marca", value="Catálogo, filtros, fichas de producto, promociones, preguntas frecuentes y contacto.", inline=False)
        embed.add_field(name="👤 Portafolio / creador", value="Presentación, proyectos, estadísticas, redes, testimonios y contacto.", inline=False)
        embed.add_field(name="📊 Dashboard / herramienta", value="Métricas, gráficos, actividad reciente, controles y estados vacíos.", inline=False)
        embed.add_field(name="🎟️ Evento", value="Cuenta atrás, agenda, invitados, patrocinadores, ubicación y preguntas frecuentes.", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)
    @discord.ui.button(label="EMPEZAR CUESTIONARIO", emoji="✨",
                       style=discord.ButtonStyle.success, custom_id="valtrix:builder:start")
    async def start(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("Usa este botón dentro del servidor.", ephemeral=True)
        vip = member_has_vip(interaction.user)
        is_vip_ticket = bool(interaction.channel and interaction.channel.topic and "valtrix-mode:builder-vip" in interaction.channel.topic)
        if is_vip_ticket and not vip:
            return await interaction.response.send_message("Este creador avanzado es exclusivo de VIP PLUS.", ephemeral=True)
        if not vip and not member_has_free(interaction.user):
            return await interaction.response.send_message("Tu acceso FREE o VIP PLUS no está habilitado.", ephemeral=True)
        await interaction.response.send_message(
            "**Primero elige el tipo de página que quieres crear.** Hay opciones para tiendas, comunidades, promoción, negocios, portafolios y más.",
            view=BuilderPageTypeView(vip), ephemeral=True
        )


async def create_builder_ticket(interaction: discord.Interaction, vip_required: bool = False):
    guild = interaction.guild
    if guild is None or not isinstance(interaction.user, discord.Member):
        return await interaction.response.send_message("Este botón solo funciona dentro del servidor.", ephemeral=True)
    vip = member_has_vip(interaction.user)
    if vip_required and not vip:
        return await interaction.response.send_message("👑 Este botón es exclusivo para miembros VIP PLUS.", ephemeral=True)
    if not vip and not member_has_free(interaction.user):
        return await interaction.response.send_message("🌐 Necesitas el rol FREE habilitado o VIP PLUS para crear tu página.", ephemeral=True)
    category = get_ticket_category(guild)
    if category is None:
        return await interaction.response.send_message("❌ No encuentro la categoría de tickets. Crea una categoría cuyo nombre contenga 'ticket'.", ephemeral=True)
    marker = f"valtrix-owner:{interaction.user.id}"
    mode_marker = "valtrix-mode:builder-vip" if vip_required else "valtrix-mode:builder"
    existing = next((ch for ch in category.text_channels if ch.topic and marker in ch.topic and mode_marker in ch.topic), None)
    if existing:
        return await interaction.response.send_message(f"Ya tienes un creador abierto: {existing.mention}", ephemeral=True)
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        bot_member = guild.me or await guild.fetch_member(bot.user.id)
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True),
            bot_member: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_channels=True)
        }
        channel = await guild.create_text_channel(
            name=f"crear-{safe_name(interaction.user.name)}", category=category,
            overwrites=overwrites, topic=f"{marker};{mode_marker}",
            reason=f"Creador de página VΛLTRIX solicitado por {interaction.user}"
        )
        embed = discord.Embed(
            title=("🎀 VΛLTRIX • WEB STUDIO VIP PLUS" if vip_required else "🎀 VΛLTRIX • WEB STUDIO"),
            description=(
                ("Estudio avanzado VIP PLUS: especifica diseño, efectos, componentes y funciones.\n\n" if vip_required else "Completa tres partes guiadas. Escribe corto, largo o con faltas: el creador tomará tu idea y sus detalles.\n\n")
                + f"**Plan detectado:** {'👑 VIP PLUS' if vip else '🌐 FREE'}\n"
                + ("HTML + CSS + JavaScript + base de API cuando corresponda." if vip
                   else "HTML + CSS. Sin JavaScript ni generación de API en el plan FREE.")
                + "\n\nNo escribas contraseñas, tokens ni claves secretas."
            ), color=COLOR
        )
        embed.set_image(url="attachment://valtrix-studio.png")
        banner_file = discord.File(io.BytesIO(create_brand_banner()), filename="valtrix-studio.png")
        await channel.send(content=interaction.user.mention, embed=embed, view=BuilderStartView(), file=banner_file)
        await interaction.followup.send(f"✅ Tu espacio para crear la página está listo: {channel.mention}", ephemeral=True)
    except discord.Forbidden:
        log.exception("No se pudo crear ticket del constructor")
        await interaction.followup.send("❌ Necesito permisos para gestionar canales.", ephemeral=True)
    except Exception:
        log.exception("Error creando ticket del constructor")
        await interaction.followup.send("❌ No pude abrir el creador. Inténtalo de nuevo.", ephemeral=True)

class MainPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Clonar página pública", emoji="🌐",
        style=discord.ButtonStyle.secondary, custom_id="valtrix:normal"
    )
    async def normal(self, interaction: discord.Interaction, button: discord.ui.Button):
        await create_ticket(interaction, False)

    @discord.ui.button(
        label="Exportación avanzada VIP", emoji="👑",
        style=discord.ButtonStyle.primary, custom_id="valtrix:vip"
    )
    async def vip(self, interaction: discord.Interaction, button: discord.ui.Button):
        await create_ticket(interaction, True)

    @discord.ui.button(
        label="Crear mi propia página", emoji="✨",
        style=discord.ButtonStyle.success, custom_id="valtrix:builder"
    )
    async def builder(self, interaction: discord.Interaction, button: discord.ui.Button):
        await create_builder_ticket(interaction)

    @discord.ui.button(
        label="Abrir Web Studio VIP PLUS", emoji="💎",
        style=discord.ButtonStyle.primary, custom_id="valtrix:builder:vip"
    )
    async def builder_vip(self, interaction: discord.Interaction, button: discord.ui.Button):
        await create_builder_ticket(interaction, vip_required=True)


class ValtrixBot(commands.Bot):
    async def setup_hook(self):
        self.add_view(MainPanel())
        self.add_view(StartView(False))
        self.add_view(StartView(True))
        self.add_view(TicketView())
        self.add_view(BuilderStartView())
        guild = discord.Object(id=GUILD_ID)
        try:
            synced = await self.tree.sync(guild=guild)
            log.info("Comandos sincronizados: %s", len(synced))
            for command in synced:
                log.info("Comando disponible: /%s", command.name)
        except discord.HTTPException:
            log.exception("No se pudieron sincronizar los comandos de Discord")


bot = ValtrixBot(command_prefix="!", intents=intents)
init_database()


@bot.tree.command(
    name="vipconfig",
    description="Configurar el rol y activar o desactivar VIP PLUS",
    guild=discord.Object(id=GUILD_ID)
)
@app_commands.checks.has_permissions(administrator=True)
@app_commands.describe(
    rol="Único rol que tendrá acceso a VIP PLUS",
    activar="Activa o desactiva el botón y el acceso VIP PLUS"
)
async def vipconfig(
    interaction: discord.Interaction,
    rol: discord.Role = None,
    activar: bool = None
):
    if interaction.guild is None:
        return await interaction.response.send_message("Usa este comando dentro del servidor.", ephemeral=True)

    if rol is not None or activar is not None:
        save_vip_settings(
            interaction.guild.id,
            role_id=rol.id if rol is not None else None,
            enabled=activar
        )

    role_id, enabled = get_vip_settings(interaction.guild.id)
    role = interaction.guild.get_role(role_id) if role_id else get_vip_role(interaction.guild)
    role_text = role.mention if role else "No configurado"
    state_text = "🟢 Activado" if enabled else "🔴 Desactivado"
    await interaction.response.send_message(
        f"**Configuración VIP PLUS**\nRol autorizado: {role_text}\nEstado: {state_text}\n\n"
        "Puedes configurar rol y estado con /vipconfig, o solo cambiar activar.",
        ephemeral=True
    )


@vipconfig.error
async def vipconfig_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.MissingPermissions):
        message = "❌ Solo administradores pueden configurar VIP PLUS."
    else:
        log.exception("Error en /vipconfig", exc_info=error)
        message = "❌ No se pudo actualizar la configuración VIP."
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


@bot.tree.command(
    name="rolesconfig",
    description="Configura roles y acceso de FREE y VIP PLUS",
    guild=discord.Object(id=GUILD_ID)
)
@app_commands.checks.has_permissions(administrator=True)
@app_commands.describe(
    free_rol="Rol que podrá usar FREE; vacío = todos",
    vip_rol="Rol que podrá usar VIP PLUS",
    free_activo="Activa o desactiva el servicio FREE",
    vip_activo="Activa o desactiva el servicio VIP PLUS"
)
async def rolesconfig(
    interaction: discord.Interaction,
    free_rol: Optional[discord.Role] = None,
    vip_rol: Optional[discord.Role] = None,
    free_activo: Optional[bool] = None,
    vip_activo: Optional[bool] = None
): 
    # Reconocer la interacción de inmediato para evitar "La aplicación no respondió".
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        if interaction.guild is None:
            return await interaction.followup.send("Usa este comando dentro del servidor.", ephemeral=True)

        if free_rol is not None or free_activo is not None:
            save_free_settings(
                interaction.guild.id,
                role_id=free_rol.id if free_rol is not None else None,
                enabled=free_activo
            )
        if vip_rol is not None or vip_activo is not None:
            save_vip_settings(
                interaction.guild.id,
                role_id=vip_rol.id if vip_rol is not None else None,
                enabled=vip_activo
            )

        free_role_id, free_enabled = get_free_settings(interaction.guild.id)
        vip_role_id, vip_enabled = get_vip_settings(interaction.guild.id)
        free_role = interaction.guild.get_role(free_role_id) if free_role_id else None
        vip_role = interaction.guild.get_role(vip_role_id) if vip_role_id else get_vip_role(interaction.guild)
        free_role_text = free_role.mention if free_role else ("Todos" if free_role_id is None else "Rol no encontrado")
        vip_role_text = vip_role.mention if vip_role else "No configurado"
        await interaction.followup.send(
            "**Configuración de VΛLTRIX HTML**\\n"
            f"🌐 FREE: {'🟢 Activado' if free_enabled else '🔴 Desactivado'} | Rol: {free_role_text}\\n"
            f"👑 VIP PLUS: {'🟢 Activado' if vip_enabled else '🔴 Desactivado'} | Rol: {vip_role_text}\\n\\n"
            "Ejecuta /rolesconfig sin opciones para consultar la configuración.",
            ephemeral=True
        )
    except Exception:
        log.exception("Error interno en /rolesconfig")
        await interaction.followup.send(
            "❌ No se pudo guardar la configuración. Revisa los registros de Railway.",
            ephemeral=True
        )

@rolesconfig.error
async def rolesconfig_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.MissingPermissions):
        message = "❌ Solo administradores pueden configurar los roles."
    else:
        log.exception("Error en /rolesconfig", exc_info=error)
        message = "❌ No se pudo actualizar la configuración de roles."
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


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
            "Selecciona el nivel de acceso disponible:\n\n"
            "🌐 **FREE • HTML**\n"
            "Para miembros con el rol FREE autorizado. Exporta un único archivo HTML; mantiene los enlaces públicos originales, sin descargar CSS ni recursos. Los formularios quedan desactivados y muestran un aviso informativo.\n\n"
            "👑 **VIP PLUS • EXPORTACIÓN AVANZADA**\n"
            "Solo para miembros con el rol VIP PLUS configurado. Exporta HTML, hojas CSS y recursos estáticos públicos del mismo dominio. El analizador técnico local revisa estructura, accesibilidad y recursos recuperados, y genera un informe y un prompt maestro sin OpenAI ni créditos. Permite elegir entrega en ZIP o archivos separados.\n\n"
            "📦 **FORMATOS DE ENTREGA**\n"
            "1 • ZIP: paquete organizado.\n"
            "2 • Separados: adjuntos individuales.\n\n"
            "🔒 **ACCESO DEL SERVIDOR**\n"
            "Debes pertenecer a **V A L T R I X 🎀** para utilizar el servicio.\n\n"
            "✨ **CREA TU PROPIA PÁGINA:** cuestionario guiado, ZIP y vista previa PNG.\n\n"
            "Los formularios, scripts ejecutables y funciones de captura de datos se excluyen por seguridad.\n\n"
            "━━━━━━━━━━━━━━━━━━\nPowered by VΛLTRIX"
        ),
        color=COLOR
    )
    embed.set_footer(text="VΛLTRIX WEB STUDIO 🎀 • Diseño guiado y exportación")

    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        embed.set_image(url="attachment://valtrix-studio.png")
        banner_file = discord.File(io.BytesIO(create_brand_banner()), filename="valtrix-studio.png")
        await channel.send(embed=embed, view=MainPanel(), file=banner_file)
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
            "❌ No se pudo publicar el panel. Revisa los registros del bot.",
            ephemeral=True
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
