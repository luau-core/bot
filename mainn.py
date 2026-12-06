import os
import io
import base64
import re
import html
import zipfile
import logging
import asyncio
import sqlite3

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
                await interaction.followup.send(
                    "✅ **Entrega ZIP preparada.** " + ("Incluye HTML, CSS y recursos estáticos." if self.vip else "Incluye únicamente el archivo HTML."),
                    file=discord.File(memory, filename=f"{self.filename}-VALTRIX.zip"),
                    ephemeral=True
                )
            else:
                output_files = [discord.File(io.BytesIO(self.html_output), filename=f"HTML__{self.filename}.html")]
                if self.vip:
                    output_files.append(discord.File(io.BytesIO((self.ai_report or "Informe técnico no disponible.").encode("utf-8")), filename="TECHNICAL-AUDIT.txt"))
                    output_files.append(discord.File(io.BytesIO((self.ai_prompt or "Prompt maestro no disponible.").encode("utf-8")), filename="PROMPT-MAESTRO.txt"))
                    for asset_path, data in self.assets.items():
                        folder = "CSS" if asset_path.lower().endswith(".css") else "ASSETS"
                        output_files.append(discord.File(io.BytesIO(data), filename=f"{folder}__{asset_path.replace('/', '__')}"))
                for start in range(0, len(output_files), 10):
                    batch = output_files[start:start + 10]
                    await interaction.followup.send(
                        content=(
                            "✅ **Entrega por separado preparada.** "
                            + ("Conserva los prefijos HTML__, CSS__ y ASSETS__ al organizar los archivos." if self.vip else "Se adjunta únicamente el HTML.")
                        ) if start == 0 else None,
                        files=batch, ephemeral=True
                    )
        except Exception:
            log.exception("Error preparando la entrega VΛLTRIX")
            await interaction.followup.send("❌ No se pudo preparar la entrega. Inténtalo de nuevo.", ephemeral=True)

    @discord.ui.button(label="1 • ZIP", emoji="📦", style=discord.ButtonStyle.success)
    async def zip_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.deliver(interaction, True)

    @discord.ui.button(label="2 • Separados", emoji="📁", style=discord.ButtonStyle.secondary)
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
                        "ANÁLISIS LOCAL INCOMPLETO\\n"
                        "El análisis superó el límite de 30 segundos. La exportación de archivos continúa.\\n"
                    )
                    ai_prompt = (
                        "Analiza manualmente el HTML y los recursos incluidos. "
                        "Documenta lo observado, lo inferido y lo que no se pudo verificar. "
                        "No inventes funciones ni implementes captura de credenciales."
                    )
                except Exception:
                    log.exception("Error en el analizador local VIP PLUS.")
                    ai_report = (
                        "ANÁLISIS LOCAL NO DISPONIBLE\\n"
                        "Ocurrió un error en el analizador. La exportación estática continúa.\\n"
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
        self.add_view(MainPanel())
        self.add_view(StartView(False))
        self.add_view(StartView(True))
        self.add_view(TicketView())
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
            "Los formularios, scripts ejecutables y funciones de captura de datos se excluyen por seguridad.\n\n"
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
