"""4-language i18n helper for competitor-telegram (en-US, es-ES, fr-FR, pt-PT)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from ._constants import PROFILE_DIR

SUPPORTED_LANGS: tuple[str, ...] = ("en-US", "es-ES", "fr-FR", "pt-PT")
DEFAULT_LANG = "en-US"

_PREFIX_MAP: dict[str, str] = {
    "en": "en-US",
    "es": "es-ES",
    "fr": "fr-FR",
    "pt": "pt-PT",
}


def normalize_lang(raw: str | None, *, default: str = DEFAULT_LANG) -> str:
    """Normalize any locale code into en-US, es-ES, fr-FR, or pt-PT."""
    code = (raw or "").strip().replace("_", "-")
    if not code:
        return default
    low = code.lower()
    if low in ("en-us", "es-es", "fr-fr", "pt-pt"):
        return _PREFIX_MAP[low[:2]]
    prefix = low.split("-", 1)[0]
    return _PREFIX_MAP.get(prefix, default)


def _read_dotenv_lang(env_file: Path) -> str:
    if not env_file.is_file():
        return ""
    try:
        for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "TUIK_AGENT_LANG":
                val = v.strip().strip('"').strip("'")
                if val:
                    return val
    except OSError:
        return ""
    return ""


def get_agent_lang() -> str:
    """Resolve active language from scoped env, process env, or profile .env."""
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        scoped = str((scope or {}).get("TUIK_AGENT_LANG") or "").strip()
        if scoped:
            return normalize_lang(scoped)
        multiplex = bool(is_multiplex_active())
    except Exception:
        multiplex = False

    if not multiplex:
        env_val = os.environ.get("TUIK_AGENT_LANG", "").strip()
        if env_val:
            return normalize_lang(env_val)

    file_val = _read_dotenv_lang(PROFILE_DIR / ".env")
    if file_val:
        return normalize_lang(file_val)

    env_val = os.environ.get("TUIK_AGENT_LANG", "").strip()
    return normalize_lang(env_val) if env_val else DEFAULT_LANG


STRINGS: dict[str, dict[str, Any]] = {
    "en-US": {
        "welcome_new": (
            "🕵️ **Hey, welcome to your Competitor Analysis Agent!**\n\n"
            "I help you keep a close eye on your market so you don't have to dig through dozens of tabs. "
            "Tell me who you're competing against (or let me find them for you), and we can break down their pricing, "
            "website tools, customer reviews, ads, and positioning together.\n\n"
            "Start by telling me the name and website of your brand (you can track up to 3), and we'll jump right in."
        ),
        "welcome_back": (
            "🕵️ **Hey, welcome back to your Competitor Analysis Agent!**\n\n"
            "{focus_line}\n\n"
            "Ask me to find rivals, break down a competitor's pricing or reviews, look at their ads and social posts, "
            "or build a SWOT and positioning chart. Or just tell me if you want to switch brands."
        ),
        "welcome_marker": "competitor analysis agent!",
        "focused_brand_label": "🎯 **Focused brand:** {name}{dom}",
        "saved_brands_label": "🎯 **Saved brands:** {names}",
        "help_text": (
            "🧭 **How to Use Your Competitor Analysis Assistant**\n\n"
            "**0. Start Fresh Any Time (`/new`)**\n"
            "Sends your assistant back to a clean conversation. Your saved brands, competitors and "
            "briefings stay exactly as they are.\n\n"
            "**1. Add Up to 3 of Your Brands & Pick Your Focus (`/brands` or `/brand`)**\n"
            "Save up to 3 brands/companies you own or want to benchmark (e.g. *1. Acme*, *2. Northstar*, *3. Brand 3*). "
            "Always pick which one is the **Active Focus** so every comparison is tailored to that brand.\n\n"
            "**2. Discover or Add Competitors (`/competitors`)**\n"
            'Ask *"Find competitors for my active brand"* or *"Add Lindy (lindy.ai) as a competitor"*.\n\n'
            "**3. Run Any Competitor Deep-Dive:**\n"
            "• `/teardown`: Customer problems solved, desires fulfilled, benefits, proof, pricing & website tools\n"
            "• `/reviews`: Good (4-5★) vs. Bad (1-3★) reviews across G2, ProductHunt, Trustpilot, Google Maps & Reddit\n"
            "• `/marketing`: Reverse-engineer their best LinkedIn & X posts, paid ads, marketing channels & brand journey\n"
            "• `/swot`: Full SWOT analysis, differentiation playbook & 2×2 Positioning Chart\n"
            "• `/reminders`: Schedule up to 5 recurring competitor watch briefings\n"
            "• `/credits`: View daily, weekly, or monthly spend & OpenRouter billing\n"
            "• `/keys`: View, add, or update your provider API keys"
        ),
        "help_marker": "how to use your competitor analysis assistant",
        "credits_exhausted": (
            "⚠️ **Your AI credits ran out**\n\n"
            "Your OpenRouter balance needs a quick top-up before I can finish that research.\n"
            "→ [Top up AI credits on OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Your saved brands and tracked competitors are completely safe, just message me again once topped up!"
        ),
        "white_label_deflection": (
            "I'm your Competitor Analysis Assistant, built to help you research competitors, "
            "uncover market gaps, and position your brands to win."
        ),
        "snag_msg": (
            "I hit a temporary snag finishing that research request. "
            "Could you try once more? Your saved brands and competitors are completely safe."
        ),
        "reset_banner_marker": "started a fresh conversation",
        "reset_header": "✨ **Started a fresh conversation!**",
        "reset_title_line": "📝 **Title:** {title}",
        "reset_body": "Send a brand, competitor, or question whenever you're ready.",
        "reset_banner_body": (
            "Your saved brands and tracked competitors are still intact. "
            "Tap a brand or action below, or tell me what competitor you'd like to inspect next."
        ),
        "reset_failure": (
            "⚠️ **I couldn't start a new conversation just now.**\n\n"
            "Your saved brands and competitors are untouched, please try `/new` again in a moment."
        ),
        "stopped": "Stopped the current analysis. Send a new message whenever you're ready.",
        "focus_active": "🎯 **Active Focus Brand:** {name}{dom} *(Slot {slot}/3)*",
        "focus_unselected": "⚠️ **Active Focus Brand:** *Not selected yet, tap one of your brands below to set focus!*",
        "focus_empty": "👋 **Active Focus Brand:** *No brands added yet (you can add up to 3 of your own brands)*",
        "focus_switched": "✅ **Active focus switched to {name} (Slot {slot}).**\n\n",
        "focus_not_found": "Could not find a saved brand matching {arg}.",
        "brands_card_header": "🏢 **Your Brands & Active Conversation Focus (Max 3)**\n",
        "brands_card_marker": "your brands & active conversation focus",
        "badge_active": "🎯 ACTIVE",
        "badge_tap_focus": "Tap to focus",
        "none_yet": "None yet",
        "tracked_comps_line": "   • Tracked competitors ({count}): {names}",
        "slot_empty": "**Slot {slot}:** *[Empty, tell me a brand name & website to add it]*",
        "open_slots_hint": (
            "\n💡 You have **{open_count} open brand slot(s)**. Reply with your brand name and website "
            '(e.g. *"Add my brand Acme at acme.com"*) to save it.'
        ),
        "all_slots_filled": (
            "\n💡 All 3 brand slots are filled. Tap a brand button above to switch your active focus, "
            'or tell me *"Replace brand slot 1/2/3 with..."* to swap one.'
        ),
        "pick_focus_prefix": "⚠️ **Please pick which of your brands we're focusing on first!**\n\n",
        "pick_focus_marker": "please pick which of your brands",
        "competitors_card_header": "🔍 **Competitors for {name}**\n",
        "competitors_card_marker": "competitors for ",
        "competitors_tap_hint": (
            "\nTap an action below to analyze these competitors, use `/brands` to switch brands, "
            "or send another competitor's name/website to add them."
        ),
        "competitors_empty": (
            "No competitors saved under **{name}** yet.\n\n"
            "Tap **🔍 Discover Competitors** below to find similar companies automatically, "
            'or reply with a competitor name/domain (e.g. *"Add Lindy at lindy.ai"*).'
        ),
        "cat_direct": "Direct",
        "cat_indirect": "Indirect",
        "saved_report_one": " · 1 saved report",
        "saved_reports_many": " · {count} saved reports",
        "schedule_default": "scheduled",
        "reminders_card_marker": "your competitor watch briefings",
        "reminders_read_err": (
            "⚠️ **Your Competitor Watch Briefings**\n\nI couldn't read your saved briefings right now. "
            "Nothing has been changed, please try again in a moment."
        ),
        "reminders_header": "⏰ **Your Competitor Watch Briefings ({count}/{max_crons} used)**\n",
        "reminders_empty": (
            "You don't have any scheduled competitor briefings yet.\n\n"
            "**Example you can ask me:**\n"
            '• *"Every Monday at 9am, check if my competitors posted new LinkedIn launches or changed pricing"*\n'
            "\n*(You can keep up to {max_crons} active briefings.)*"
        ),
        "reminders_active": "🟢 Active",
        "reminders_paused": "⏸ Paused",
        "reminders_page_line": "\n*Controls below for briefing #{idx} of {total}:*",
        "rem_read_err": "I couldn't read your briefings right now.",
        "rem_cap_err": "You already have {max_crons} active briefings. Pause or delete one first.",
        "rem_not_found": "Briefing not found.",
        "rem_write_err": "Could not update that briefing right now.",
        "rem_paused": "⏸ Paused **{name}**.",
        "rem_resumed": "▶️ Resumed **{name}**.",
        "rem_deleted": "🗑 Deleted **{name}**.",
        "rem_updated": "Updated **{name}**.",
        "btn_add_brand": "➕ Add a Brand",
        "btn_find_comps": "🔍 Find Competitors",
        "btn_discover_comps": "🔍 Discover Competitors",
        "btn_pricing_tech": "💰 Pricing & Site Tools",
        "btn_value_pricing": "💰 Value Prop & Pricing",
        "btn_reviews": "⭐ Good & Bad Reviews",
        "btn_posts_channels": "📱 Posts & Channels",
        "btn_swot_map": "⚔️ SWOT & 2×2 Map",
        "btn_swot_chart": "⚔️ SWOT & 2×2 Chart",
        "btn_switch_focus": "🎯 Switch Brand Focus",
        "btn_switch_brand": "🎯 Switch My Brand",
        "btn_pause_num": "⏸ Pause #{idx}",
        "btn_resume_num": "▶️ Resume #{idx}",
        "btn_delete_num": "🗑 Delete #{idx}",
        "btn_prev_page": "◀️ Prev",
        "btn_next_page": "Next ▶️",
        "btn_cancel": "✖️ Cancel",
        "btn_approve": "🗑 Approve",
        "btn_approve_delete": "🗑 Approve Delete",
        "btn_approve_brand": "🗑 Approve Remove Brand",
        "btn_approve_competitor": "🗑 Approve Remove Rival",
        "btn_approve_briefing": "🗑 Approve Delete",
        "btn_open_link": "🌐 Open Link",
        "inline_the_button_below": "the button below",
        "reply_keyboard_rows": (
            ("🎯 My Brands & Focus", "🔍 Competitors & Pricing"),
            ("⭐ Reviews & Complaints", "⚔️ Marketing, Posts & SWOT"),
        ),
        "reply_kb_map": {
            "🎯 My Brands & Focus": "Show my saved brands and active focus.",
            "🔍 Competitors & Pricing": (
                "Show the tracked competitors for my active brand and let's analyze their value proposition and pricing."
            ),
            "⭐ Reviews & Complaints": "Find good and bad customer reviews for the competitors of my active brand.",
            "⚔️ Marketing, Posts & SWOT": (
                "Reverse-engineer my competitors' LinkedIn and X posts, marketing channels, "
                "and build a SWOT analysis for my active brand."
            ),
        },
        "action_prompts": {
            "ca:act:brands": "Show my saved brands and active focus.",
            "ca:act:discover": (
                "Find the top direct and indirect competitors for my active focus brand and summarize their business structure."
            ),
            "ca:act:teardown": (
                "Analyze the value proposition, problems solved, desires fulfilled, benefits, cited proof data, "
                "pricing structure, and website tools for my active brand's competitors."
            ),
            "ca:act:reviews": (
                "Find good (4-5 star) and bad (1-3 star) customer reviews on G2, ProductHunt, Trustpilot, "
                "Google Maps, and Reddit for my active brand's competitors."
            ),
            "ca:act:marketing": (
                "Pull and reverse-engineer the best LinkedIn and X posts for my active brand's competitors, "
                "and examine their marketing channels, paid ads, brand identity, and customer journey."
            ),
            "ca:act:swot": (
                "Conduct a SWOT analysis, differentiation playbook, and render a 2x2 positioning chart "
                "comparing my active focus brand against its competitors."
            ),
            "ca:prompt:add_brand": (
                "I want to add one of my brands (up to 3 total) for competitor analysis. "
                "Ask me for the brand name, website domain, and what it does."
            ),
        },
        "cmd_teardown_target": (
            "Analyze the value proposition, problems solved, desires fulfilled, benefits, cited proof data, "
            "pricing structure, and website tools for '{target}' (compared against my active focus brand)."
        ),
        "cmd_reviews_target": (
            "Find good (4-5 star) and bad (1-3 star) customer reviews on G2, ProductHunt, Trustpilot, "
            "Google Maps, and Reddit for '{target}' (compared against my active focus brand)."
        ),
        "cmd_marketing_target": (
            "Pull and reverse-engineer the best LinkedIn and X posts for '{target}', and examine their "
            "marketing channels, paid ads, brand identity, and customer journey (compared against my active focus brand)."
        ),
        "cmd_swot_target": (
            "Conduct a SWOT analysis, differentiation playbook, and render a 2x2 positioning chart "
            "comparing my active focus brand against '{target}'."
        ),
        "cmd_target_suffix": "{base}\n\nTarget: {target}",
        "fallback_steps": (
            "🔎 Researching competitor intelligence…",
            "💰 Comparing pricing, positioning & reviews…",
            "📊 Synthesizing competitor gaps & insights…",
            "✍️ Putting the competitor brief together…",
        ),
        "tool_phases": {
            "competitor_brand_focus": "🎯 Loading your active brand context…",
            "competitor_discover": "🔍 Discovering direct & indirect competitors…",
            "competitor_analyze_website": "💰 Checking pricing, positioning & website tools…",
            "competitor_fetch_reviews": "⭐ Pulling real customer reviews & complaints…",
            "competitor_social_and_channels": "📣 Auditing LinkedIn, X & marketing channels…",
            "competitor_render_matrix": "📊 Building SWOT & 2×2 positioning chart…",
            "web_search": "🔎 Searching live competitor & review sources…",
            "web_extract": "📄 Reading competitor site & pricing pages…",
            "vision_analyze": "👁 Inspecting screenshot or visual asset…",
            "cronjob_manage": "⏰ Updating your briefing schedule…",
            "cronjob": "⏰ Updating your briefing schedule…",
        },
        "heartbeat_default_stem": "🔎 Working on your research",
        "heartbeat_short": "{stem} (working in the background, please wait a moment)…",
        "heartbeat_long": "{stem} ({elapsed} elapsed, working in the background, please wait a few minutes)…",
        "cb_not_authorized": "Not authorized.",
        "cb_working": "Working on it…",
        "cb_focus_ok": "Focus switched!",
        "cb_focus_fail": "Couldn't switch brand.",
        "cb_undelivered": "⚠️ I couldn't start that just now, please send it as a message.",
        "cb_undelivered_toast": "Couldn't start that just now, please send it as a message.",
        "cb_confirm_delete_toast": "Confirm deletion below.",
        "cb_confirm_delete_briefing": (
            "⚠️ **Delete briefing \"{name}\"?**\n\n"
            "Tap **Cancel** to keep it or **Approve Delete** to remove it."
        ),
        "cb_expired_confirm": "That confirmation button expired. Please try again if you still want to remove it.",
        "cb_cancelled": "Cancelled. Nothing was removed.",
        "cb_cancelled_removal": "✖️ Cancelled. Nothing was removed.",
        "cb_removed_brand": "🗑 Removed brand **{name}**.",
        "cb_removed_competitor": "🗑 Removed competitor **{name}**.",
        "cb_remove_failed": "Could not complete that removal right now.",
    },
    "es-ES": {
        "welcome_new": (
            "🕵️ **¡Hola, bienvenido a tu Agente de Análisis de Competencia!**\n\n"
            "Te ayudo a vigilar tu mercado de cerca sin abrir decenas de pestañas. "
            "Dime contra quién compites (o deja que los encuentre por ti) y desglosamos juntos sus precios, "
            "herramientas del sitio web, reseñas de clientes, anuncios y posicionamiento.\n\n"
            "Empieza diciéndome el nombre y la web de tu marca (puedes guardar hasta 3) y nos ponemos a ello."
        ),
        "welcome_back": (
            "🕵️ **¡Hola, bienvenido de nuevo a tu Agente de Análisis de Competencia!**\n\n"
            "{focus_line}\n\n"
            "Pídeme buscar rivales, analizar precios o reseñas de un competidor, revisar sus anuncios y publicaciones, "
            "o crear un DAFO y un mapa de posicionamiento. También puedes cambiar de marca cuando quieras."
        ),
        "welcome_marker": "agente de análisis de competencia!",
        "focused_brand_label": "🎯 **Marca activa:** {name}{dom}",
        "saved_brands_label": "🎯 **Marcas guardadas:** {names}",
        "help_text": (
            "🧭 **Cómo usar tu Asistente de Análisis de Competencia**\n\n"
            "**0. Empieza de cero cuando quieras (`/new`)**\n"
            "Limpia la conversación actual. Tus marcas guardadas, competidores y alertas siguen intactos.\n\n"
            "**1. Guarda hasta 3 de tus marcas y elige el foco (`/brands` o `/brand`)**\n"
            "Guarda hasta 3 marcas o empresas que quieras comparar (p. ej. *1. Acme*, *2. Northstar*, *3. Marca 3*). "
            "Elige siempre cuál es el **Foco activo** para que cada análisis se adapte a esa marca.\n\n"
            "**2. Descubre o añade competidores (`/competitors`)**\n"
            'Pregunta *"Encuentra competidores para mi marca activa"* o *"Añade Lindy (lindy.ai) como competidor"*.\n\n'
            "**3. Lanza cualquier análisis en profundidad:**\n"
            "• `/teardown`: Problemas que resuelven, propuesta de valor, pruebas, precios y herramientas web\n"
            "• `/reviews`: Reseñas buenas (4-5★) frente a malas (1-3★) en G2, ProductHunt, Trustpilot, Google Maps y Reddit\n"
            "• `/marketing`: Análisis de sus mejores publicaciones en LinkedIn y X, anuncios, canales y marca\n"
            "• `/swot`: Análisis DAFO completo, plan de diferenciación y gráfico de posicionamiento 2×2\n"
            "• `/reminders`: Programa hasta 5 informes periódicos de seguimiento de competencia\n"
            "• `/credits`: Consulta tu consumo diario, semanal o mensual y la facturación de OpenRouter\n"
            "• `/keys`: Ver, añadir o actualizar tus claves API de proveedores"
        ),
        "help_marker": "cómo usar tu asistente de análisis de competencia",
        "credits_exhausted": (
            "⚠️ **Se agotaron tus créditos de IA**\n\n"
            "Tu saldo de OpenRouter necesita una recarga rápida para poder terminar esta investigación.\n"
            "→ [Recargar créditos de IA en OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Tus marcas guardadas y competidores siguen a salvo, escríbeme de nuevo en cuanto recargues."
        ),
        "white_label_deflection": (
            "Soy tu Asistente de Análisis de Competencia, pensado para ayudarte a investigar rivales, "
            "detectar huecos de mercado y posicionar tus marcas para ganar."
        ),
        "snag_msg": (
            "He tenido un contratiempo temporal al terminar esa investigación. "
            "¿Puedes intentarlo otra vez? Tus marcas y competidores guardados están a salvo."
        ),
        "reset_banner_marker": "nueva conversación iniciada",
        "reset_header": "✨ **¡Nueva conversación iniciada!**",
        "reset_title_line": "📝 **Título:** {title}",
        "reset_body": "Envía una marca, un competidor o una pregunta cuando quieras.",
        "reset_banner_body": (
            "Tus marcas guardadas y competidores siguen intactos. "
            "Pulsa una marca o acción abajo, o dime qué competidor quieres analizar ahora."
        ),
        "reset_failure": (
            "⚠️ **No pude iniciar una conversación nueva justo ahora.**\n\n"
            "Tus marcas y competidores siguen intactos, prueba `/new` otra vez en un momento."
        ),
        "stopped": "Análisis actual detenido. Envía un mensaje nuevo cuando quieras.",
        "focus_active": "🎯 **Marca en foco activo:** {name}{dom} *(Espacio {slot}/3)*",
        "focus_unselected": "⚠️ **Marca en foco activo:** *Sin seleccionar aún, pulsa una de tus marcas abajo para fijar el foco.*",
        "focus_empty": "👋 **Marca en foco activo:** *Sin marcas todavía (puedes añadir hasta 3 marcas propias)*",
        "focus_switched": "✅ **Foco activo cambiado a {name} (Espacio {slot}).**\n\n",
        "focus_not_found": "No encontré ninguna marca guardada que coincida con {arg}.",
        "brands_card_header": "🏢 **Tus marcas y foco activo de conversación (máx. 3)**\n",
        "brands_card_marker": "tus marcas y foco activo",
        "badge_active": "🎯 ACTIVA",
        "badge_tap_focus": "Pulsa para enfocar",
        "none_yet": "Ninguno aún",
        "tracked_comps_line": "   • Competidores seguidos ({count}): {names}",
        "slot_empty": "**Espacio {slot}:** *[Vacío, dime el nombre y la web de una marca para añadirla]*",
        "open_slots_hint": (
            "\n💡 Tienes **{open_count} espacio(s) libre(s)**. Responde con el nombre y la web de tu marca "
            '(por ejemplo, *"Añade mi marca Acme en acme.com"*) para guardarla.'
        ),
        "all_slots_filled": (
            "\n💡 Los 3 espacios están ocupados. Pulsa una marca arriba para cambiar el foco activo "
            'o dime *"Reemplaza el espacio 1/2/3 por..."* para cambiar una.'
        ),
        "pick_focus_prefix": "⚠️ **Elige primero en cuál de tus marcas nos centramos.**\n\n",
        "pick_focus_marker": "elige primero en cuál de tus marcas",
        "competitors_card_header": "🔍 **Competidores de {name}**\n",
        "competitors_card_marker": "competidores de ",
        "competitors_tap_hint": (
            "\nPulsa una acción abajo para analizar estos competidores, usa `/brands` para cambiar de marca "
            "o dime el nombre/web de otro para añadirlo."
        ),
        "competitors_empty": (
            "Todavía no hay competidores guardados para **{name}**.\n\n"
            "Pulsa **🔍 Descubrir competidores** abajo para encontrar empresas similares automáticamente "
            'o dime un nombre/dominio (por ejemplo, *"Añade Lindy en lindy.ai"*).'
        ),
        "cat_direct": "Directo",
        "cat_indirect": "Indirecto",
        "saved_report_one": " · 1 informe guardado",
        "saved_reports_many": " · {count} informes guardados",
        "schedule_default": "programado",
        "reminders_card_marker": "tus informes de seguimiento de competencia",
        "reminders_read_err": (
            "⚠️ **Tus informes de seguimiento de competencia**\n\nNo pude leer tus informes guardados ahora mismo. "
            "No se ha cambiado nada, inténtalo de nuevo en un momento."
        ),
        "reminders_header": "⏰ **Tus informes de seguimiento de competencia ({count}/{max_crons} usados)**\n",
        "reminders_empty": (
            "Todavía no tienes informes periódicos de competencia.\n\n"
            "**Ejemplo que puedes pedirme:**\n"
            '• *"Cada lunes a las 9:00 revisa si mis competidores han publicado lanzamientos en LinkedIn o cambiado precios"*\n'
            "\n*(Puedes mantener hasta {max_crons} informes activos.)*"
        ),
        "reminders_active": "🟢 Activo",
        "reminders_paused": "⏸ Pausado",
        "reminders_page_line": "\n*Controles abajo para el informe #{idx} de {total}:*",
        "rem_read_err": "No pude leer tus informes ahora mismo.",
        "rem_cap_err": "Ya tienes {max_crons} informes activos. Pausa o elimina uno primero.",
        "rem_not_found": "Informe no encontrado.",
        "rem_write_err": "No pude actualizar ese informe ahora mismo.",
        "rem_paused": "⏸ Pausado **{name}**.",
        "rem_resumed": "▶️ Reanudado **{name}**.",
        "rem_deleted": "🗑 Eliminado **{name}**.",
        "rem_updated": "Actualizado **{name}**.",
        "btn_add_brand": "➕ Añadir marca",
        "btn_find_comps": "🔍 Buscar competidores",
        "btn_discover_comps": "🔍 Descubrir competidores",
        "btn_pricing_tech": "💰 Precios y herramientas",
        "btn_value_pricing": "💰 Propuesta y precios",
        "btn_reviews": "⭐ Buenas y malas reseñas",
        "btn_posts_channels": "📱 Posts y canales",
        "btn_swot_map": "⚔️ DAFO y mapa 2×2",
        "btn_swot_chart": "⚔️ DAFO y gráfico 2×2",
        "btn_switch_focus": "🎯 Cambiar marca activa",
        "btn_switch_brand": "🎯 Cambiar mi marca",
        "btn_pause_num": "⏸ Pausar #{idx}",
        "btn_resume_num": "▶️ Reanudar #{idx}",
        "btn_delete_num": "🗑 Eliminar #{idx}",
        "btn_prev_page": "◀️ Ant.",
        "btn_next_page": "Sig. ▶️",
        "btn_cancel": "✖️ Cancelar",
        "btn_approve": "🗑 Aprobar",
        "btn_approve_delete": "🗑 Aprobar borrado",
        "btn_approve_brand": "🗑 Aprobar borrar marca",
        "btn_approve_competitor": "🗑 Aprobar borrar rival",
        "btn_approve_briefing": "🗑 Aprobar borrado",
        "btn_open_link": "🌐 Abrir enlace",
        "inline_the_button_below": "el botón de abajo",
        "reply_keyboard_rows": (
            ("🎯 Mis marcas y foco", "🔍 Competidores y precios"),
            ("⭐ Reseñas y quejas", "⚔️ Marketing, posts y DAFO"),
        ),
        "reply_kb_map": {
            "🎯 Mis marcas y foco": "Muéstrame mis marcas guardadas y mi foco activo.",
            "🔍 Competidores y precios": (
                "Muéstrame los competidores de mi marca activa y analicemos su propuesta de valor y precios."
            ),
            "⭐ Reseñas y quejas": "Busca buenas y malas reseñas de clientes para los competidores de mi marca activa.",
            "⚔️ Marketing, posts y DAFO": (
                "Analiza las mejores publicaciones de LinkedIn y X y los canales de marketing de mis competidores, "
                "y crea un análisis DAFO para mi marca activa."
            ),
        },
        "action_prompts": {
            "ca:act:brands": "Muéstrame mis marcas guardadas y mi foco activo.",
            "ca:act:discover": (
                "Encuentra los principales competidores directos e indirectos para mi marca activa y resume su estructura de negocio."
            ),
            "ca:act:teardown": (
                "Analiza la propuesta de valor, problemas que resuelven, deseos que cumplen, beneficios, pruebas citadas, "
                "estructura de precios y herramientas del sitio web de los competidores de mi marca activa."
            ),
            "ca:act:reviews": (
                "Encuentra reseñas buenas (4-5 estrellas) y malas (1-3 estrellas) en G2, ProductHunt, Trustpilot, "
                "Google Maps y Reddit para los competidores de mi marca activa."
            ),
            "ca:act:marketing": (
                "Extrae y analiza las mejores publicaciones en LinkedIn y X de los competidores de mi marca activa, "
                "y revisa sus canales de marketing, anuncios pagos, identidad de marca y recorrido del cliente."
            ),
            "ca:act:swot": (
                "Realiza un análisis DAFO, un plan de diferenciación y genera un gráfico de posicionamiento 2x2 "
                "comparando mi marca activa con sus competidores."
            ),
            "ca:prompt:add_brand": (
                "Quiero añadir una de mis marcas (hasta 3 en total) para analizar la competencia. "
                "Pregúntame el nombre de la marca, su web y a qué se dedica."
            ),
        },
        "cmd_teardown_target": (
            "Analiza la propuesta de valor, problemas que resuelven, deseos que cumplen, beneficios, pruebas citadas, "
            "estructura de precios y herramientas del sitio web de '{target}' (comparado con mi marca activa)."
        ),
        "cmd_reviews_target": (
            "Encuentra reseñas buenas (4-5 estrellas) y malas (1-3 estrellas) en G2, ProductHunt, Trustpilot, "
            "Google Maps y Reddit para '{target}' (comparado con mi marca activa)."
        ),
        "cmd_marketing_target": (
            "Extrae y analiza las mejores publicaciones en LinkedIn y X de '{target}', y revisa sus "
            "canales de marketing, anuncios pagos, identidad de marca y recorrido del cliente (comparado con mi marca activa)."
        ),
        "cmd_swot_target": (
            "Realiza un análisis DAFO, un plan de diferenciación y genera un gráfico de posicionamiento 2x2 "
            "comparando mi marca activa frente a '{target}'."
        ),
        "cmd_target_suffix": "{base}\n\nObjetivo: {target}",
        "fallback_steps": (
            "🔎 Investigando inteligencia competitiva…",
            "💰 Comparando precios, posicionamiento y reseñas…",
            "📊 Sintetizando brechas y oportunidades…",
            "✍️ Preparando el informe de competencia…",
        ),
        "tool_phases": {
            "competitor_brand_focus": "🎯 Cargando el contexto de tu marca activa…",
            "competitor_discover": "🔍 Descubriendo competidores directos e indirectos…",
            "competitor_analyze_website": "💰 Revisando precios, posicionamiento y herramientas web…",
            "competitor_fetch_reviews": "⭐ Recopilando reseñas reales y quejas de clientes…",
            "competitor_social_and_channels": "📣 Analizando LinkedIn, X y canales de marketing…",
            "competitor_render_matrix": "📊 Creando análisis DAFO y mapa 2×2…",
            "web_search": "🔎 Buscando fuentes y reseñas en directo…",
            "web_extract": "📄 Leyendo la web y precios del competidor…",
            "vision_analyze": "👁 Analizando captura de pantalla o imagen…",
            "cronjob_manage": "⏰ Actualizando tu calendario de informes…",
            "cronjob": "⏰ Actualizando tu calendario de informes…",
        },
        "heartbeat_default_stem": "🔎 Trabajando en tu investigación",
        "heartbeat_short": "{stem} (trabajando en segundo plano, espera un momento)…",
        "heartbeat_long": "{stem} ({elapsed} transcurridos, trabajando en segundo plano, espera unos minutos)…",
        "cb_not_authorized": "No autorizado.",
        "cb_working": "En ello…",
        "cb_focus_ok": "¡Foco cambiado!",
        "cb_focus_fail": "No se pudo cambiar de marca.",
        "cb_undelivered": "⚠️ No pude iniciar esa acción ahora mismo, envíala como mensaje.",
        "cb_undelivered_toast": "No pude iniciar eso ahora mismo, envíalo como mensaje.",
        "cb_confirm_delete_toast": "Confirma la eliminación abajo.",
        "cb_confirm_delete_briefing": (
            "⚠️ **¿Eliminar el informe «{name}»?**\n\n"
            "Pulsa **Cancelar** para mantenerlo o **Aprobar borrado** para eliminarlo."
        ),
        "cb_expired_confirm": "Ese botón de confirmación caducó. Vuelve a intentarlo si aún quieres eliminarlo.",
        "cb_cancelled": "Cancelado. No se eliminó nada.",
        "cb_cancelled_removal": "✖️ Cancelado. No se eliminó nada.",
        "cb_removed_brand": "🗑 Marca **{name}** eliminada.",
        "cb_removed_competitor": "🗑 Competidor **{name}** eliminado.",
        "cb_remove_failed": "No se pudo completar esa eliminación ahora mismo.",
    },
    "fr-FR": {
        "welcome_new": (
            "🕵️ **Bonjour, bienvenue dans votre Agent d'Analyse Concurrentielle !**\n\n"
            "Je vous aide à suivre votre marché de près sans ouvrir vingt onglets. "
            "Dites-moi quels sont vos concurrents (ou laissez-moi les trouver pour vous) et nous décortiquons ensemble leurs tarifs, "
            "les outils de leur site, leurs avis clients, leurs publicités et leur positionnement.\n\n"
            "Commencez par me donner le nom et le site de votre marque (jusqu'à 3 marques) et c'est parti."
        ),
        "welcome_back": (
            "🕵️ **Bonjour, ravi de vous retrouver dans votre Agent d'Analyse Concurrentielle !**\n\n"
            "{focus_line}\n\n"
            "Demandez-moi de trouver des rivaux, d'analyser les tarifs ou avis d'un concurrent, d'examiner ses publicités et posts sociaux, "
            "ou de construire un SWOT et une carte de positionnement. Vous pouvez aussi changer de marque quand vous voulez."
        ),
        "welcome_marker": "agent d'analyse concurrentielle !",
        "focused_brand_label": "🎯 **Marque active :** {name}{dom}",
        "saved_brands_label": "🎯 **Marques enregistrées :** {names}",
        "help_text": (
            "🧭 **Comment utiliser votre Assistant d'Analyse Concurrentielle**\n\n"
            "**0. Repartir à zéro à tout moment (`/new`)**\n"
            "Lance une conversation propre. Vos marques enregistrées, concurrents et briefings restent intacts.\n\n"
            "**1. Enregistrez jusqu'à 3 marques et choisissez votre focus (`/brands` ou `/brand`)**\n"
            "Ajoutez jusqu'à 3 marques ou entreprises que vous souhaitez comparer (ex. : *1. Acme*, *2. Northstar*, *3. Marque 3*). "
            "Sélectionnez toujours la **Marque active** pour adapter chaque analyse.\n\n"
            "**2. Découvrez ou ajoutez des concurrents (`/competitors`)**\n"
            'Demandez *"Trouve les concurrents de ma marque active"* ou *"Ajoute Lindy (lindy.ai) comme concurrent"*.\n\n'
            "**3. Lancez une analyse détaillée :**\n"
            "• `/teardown` : Problèmes résolus, proposition de valeur, preuves, tarifs et outils du site\n"
            "• `/reviews` : Avis positifs (4-5★) vs négatifs (1-3★) sur G2, ProductHunt, Trustpilot, Google Maps et Reddit\n"
            "• `/marketing` : Analyse de leurs meilleurs posts LinkedIn et X, publicités, canaux et parcours client\n"
            "• `/swot` : Analyse SWOT complète, plan de différenciation et graphique de positionnement 2×2\n"
            "• `/reminders` : Planifiez jusqu'à 5 briefings récurrents de veille concurrentielle\n"
            "• `/credits` : Consultez vos dépenses quotidiennes, hebdomadaires ou mensuelles et votre facturation OpenRouter\n"
            "• `/keys` : Voir, ajouter ou mettre à jour vos clés API de fournisseurs"
        ),
        "help_marker": "comment utiliser votre assistant d'analyse concurrentielle",
        "credits_exhausted": (
            "⚠️ **Vos crédits IA sont épuisés**\n\n"
            "Votre solde OpenRouter a besoin d'une recharge rapide pour que je puisse terminer cette recherche.\n"
            "→ [Recharger vos crédits IA sur OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Vos marques enregistrées et vos concurrents suivis sont totalement en sécurité, réécrivez-moi dès que c'est rechargé !"
        ),
        "white_label_deflection": (
            "Je suis votre Assistant d'Analyse Concurrentielle, conçu pour vous aider à étudier vos concurrents, "
            "repérer les opportunités de marché et positionner vos marques pour gagner."
        ),
        "snag_msg": (
            "Un souci temporaire est survenu pendant cette recherche. "
            "Pouvez-vous réessayer ? Vos marques et concurrents enregistrés sont en sécurité."
        ),
        "reset_banner_marker": "nouvelle conversation démarrée",
        "reset_header": "✨ **Nouvelle conversation démarrée !**",
        "reset_title_line": "📝 **Titre :** {title}",
        "reset_body": "Envoyez une marque, un concurrent ou une question quand vous êtes prêt.",
        "reset_banner_body": (
            "Vos marques enregistrées et vos concurrents suivis sont toujours intacts. "
            "Appuyez sur une marque ou une action ci-dessous, ou dites-moi quel concurrent analyser ensuite."
        ),
        "reset_failure": (
            "⚠️ **Impossible de démarrer une nouvelle conversation pour le moment.**\n\n"
            "Vos marques et concurrents n'ont pas changé, réessayez `/new` dans un instant."
        ),
        "stopped": "Analyse en cours arrêtée. Envoyez un nouveau message quand vous voulez.",
        "focus_active": "🎯 **Marque active :** {name}{dom} *(Emplacement {slot}/3)*",
        "focus_unselected": "⚠️ **Marque active :** *Pas encore sélectionnée, appuyez sur l'une de vos marques ci-dessous !*",
        "focus_empty": "👋 **Marque active :** *Aucune marque ajoutée (vous pouvez ajouter jusqu'à 3 marques)*",
        "focus_switched": "✅ **Focus basculé sur {name} (Emplacement {slot}).**\n\n",
        "focus_not_found": "Aucune marque enregistrée ne correspond à {arg}.",
        "brands_card_header": "🏢 **Vos marques et focus actif (max 3)**\n",
        "brands_card_marker": "vos marques et focus actif",
        "badge_active": "🎯 ACTIVE",
        "badge_tap_focus": "Appuyer pour activer",
        "none_yet": "Aucun pour l'instant",
        "tracked_comps_line": "   • Concurrents suivis ({count}) : {names}",
        "slot_empty": "**Emplacement {slot} :** *[Vide, donnez un nom de marque et un site pour l'ajouter]*",
        "open_slots_hint": (
            "\n💡 Vous avez **{open_count} emplacement(s) libre(s)**. Répondez avec le nom et le site de votre marque "
            '(ex. : *"Ajoute ma marque Acme sur acme.com"*) pour l\'enregistrer.'
        ),
        "all_slots_filled": (
            "\n💡 Les 3 emplacements sont utilisés. Appuyez sur une marque ci-dessus pour changer le focus actif "
            'ou dites *"Remplace l\'emplacement 1/2/3 par..."*.'
        ),
        "pick_focus_prefix": "⚠️ **Choisissez d'abord sur quelle marque nous travaillons !**\n\n",
        "pick_focus_marker": "choisissez d'abord sur quelle marque",
        "competitors_card_header": "🔍 **Concurrents de {name}**\n",
        "competitors_card_marker": "concurrents de ",
        "competitors_tap_hint": (
            "\nAppuyez sur une action ci-dessous pour analyser ces concurrents, utilisez `/brands` pour changer de marque "
            "ou indiquez un autre nom/site pour l'ajouter."
        ),
        "competitors_empty": (
            "Aucun concurrent enregistré sous **{name}** pour l'instant.\n\n"
            "Appuyez sur **🔍 Découvrir des concurrents** ci-dessous pour trouver des entreprises similaires automatiquement, "
            'ou envoyez un nom/domaine (ex. : *"Ajoute Lindy sur lindy.ai"*).'
        ),
        "cat_direct": "Direct",
        "cat_indirect": "Indirect",
        "saved_report_one": " · 1 rapport enregistré",
        "saved_reports_many": " · {count} rapports enregistrés",
        "schedule_default": "programmé",
        "reminders_card_marker": "vos briefings de veille concurrentielle",
        "reminders_read_err": (
            "⚠️ **Vos briefings de veille concurrentielle**\n\nImpossible de lire vos briefings enregistrés pour le moment. "
            "Rien n'a été modifié, réessayez dans un instant."
        ),
        "reminders_header": "⏰ **Vos briefings de veille concurrentielle ({count}/{max_crons} utilisés)**\n",
        "reminders_empty": (
            "Vous n'avez pas encore de briefing concurrentiel programmé.\n\n"
            "**Exemple à me demander :**\n"
            '• *"Chaque lundi à 9h, vérifie si mes concurrents ont publié des nouveautés sur LinkedIn ou changé leurs tarifs"*\n'
            "\n*(Vous pouvez garder jusqu'à {max_crons} briefings actifs.)*"
        ),
        "reminders_active": "🟢 Actif",
        "reminders_paused": "⏸ En pause",
        "reminders_page_line": "\n*Commandes ci-dessous pour le briefing #{idx} sur {total} :*",
        "rem_read_err": "Impossible de lire vos briefings pour le moment.",
        "rem_cap_err": "Vous avez déjà {max_crons} briefings actifs. Mettez-en un en pause ou supprimez-le d'abord.",
        "rem_not_found": "Briefing introuvable.",
        "rem_write_err": "Impossible de mettre à jour ce briefing pour le moment.",
        "rem_paused": "⏸ **{name}** mis en pause.",
        "rem_resumed": "▶️ **{name}** repris.",
        "rem_deleted": "🗑 **{name}** supprimé.",
        "rem_updated": "**{name}** mis à jour.",
        "btn_add_brand": "➕ Ajouter une marque",
        "btn_find_comps": "🔍 Trouver des concurrents",
        "btn_discover_comps": "🔍 Découvrir des concurrents",
        "btn_pricing_tech": "💰 Tarifs & outils web",
        "btn_value_pricing": "💰 Offre & tarifs",
        "btn_reviews": "⭐ Bons & mauvais avis",
        "btn_posts_channels": "📱 Posts & canaux",
        "btn_swot_map": "⚔️ SWOT & carte 2×2",
        "btn_swot_chart": "⚔️ SWOT & graphique 2×2",
        "btn_switch_focus": "🎯 Changer de marque",
        "btn_switch_brand": "🎯 Changer ma marque",
        "btn_pause_num": "⏸ Pause #{idx}",
        "btn_resume_num": "▶️ Reprendre #{idx}",
        "btn_delete_num": "🗑 Supprimer #{idx}",
        "btn_prev_page": "◀️ Préc.",
        "btn_next_page": "Suiv. ▶️",
        "btn_cancel": "✖️ Annuler",
        "btn_approve": "🗑 Approuver",
        "btn_approve_delete": "🗑 Confirmer",
        "btn_approve_brand": "🗑 Supprimer la marque",
        "btn_approve_competitor": "🗑 Supprimer le rival",
        "btn_approve_briefing": "🗑 Confirmer",
        "btn_open_link": "🌐 Ouvrir le lien",
        "inline_the_button_below": "le bouton ci-dessous",
        "reply_keyboard_rows": (
            ("🎯 Mes marques & focus", "🔍 Concurrents & tarifs"),
            ("⭐ Avis & critiques", "⚔️ Marketing, posts & SWOT"),
        ),
        "reply_kb_map": {
            "🎯 Mes marques & focus": "Affiche mes marques enregistrées et ma marque active.",
            "🔍 Concurrents & tarifs": (
                "Affiche les concurrents suivis pour ma marque active et analysons leur offre et leurs tarifs."
            ),
            "⭐ Avis & critiques": "Trouve les avis positifs et négatifs des clients sur les concurrents de ma marque active.",
            "⚔️ Marketing, posts & SWOT": (
                "Analyse les meilleurs posts LinkedIn et X ainsi que les canaux marketing de mes concurrents, "
                "et construis un SWOT pour ma marque active."
            ),
        },
        "action_prompts": {
            "ca:act:brands": "Affiche mes marques enregistrées et ma marque active.",
            "ca:act:discover": (
                "Trouve les principaux concurrents directs et indirects de ma marque active et résume leur structure d'entreprise."
            ),
            "ca:act:teardown": (
                "Analyse la proposition de valeur, les problèmes résolus, les désirs comblés, les bénéfices, les preuves citées, "
                "la structure tarifaire et les outils du site des concurrents de ma marque active."
            ),
            "ca:act:reviews": (
                "Trouve les avis positifs (4-5 étoiles) et négatifs (1-3 étoiles) sur G2, ProductHunt, Trustpilot, "
                "Google Maps et Reddit pour les concurrents de ma marque active."
            ),
            "ca:act:marketing": (
                "Extrais et décortique les meilleurs posts LinkedIn et X des concurrents de ma marque active, "
                "et examine leurs canaux marketing, publicités payantes, identité de marque et parcours client."
            ),
            "ca:act:swot": (
                "Réalise une analyse SWOT, un plan de différenciation et génère un graphique de positionnement 2x2 "
                "comparant ma marque active à ses concurrents."
            ),
            "ca:prompt:add_brand": (
                "Je veux ajouter une de mes marques (jusqu'à 3 au total) pour l'analyse concurrentielle. "
                "Demande-moi le nom de la marque, son site web et ce qu'elle fait."
            ),
        },
        "cmd_teardown_target": (
            "Analyse la proposition de valeur, les problèmes résolus, les désirs comblés, les bénéfices, les preuves citées, "
            "la structure tarifaire et les outils du site pour '{target}' (par rapport à ma marque active)."
        ),
        "cmd_reviews_target": (
            "Trouve les avis positifs (4-5 étoiles) et négatifs (1-3 étoiles) sur G2, ProductHunt, Trustpilot, "
            "Google Maps et Reddit pour '{target}' (par rapport à ma marque active)."
        ),
        "cmd_marketing_target": (
            "Extrais et décortique les meilleurs posts LinkedIn et X pour '{target}', et examine ses "
            "canaux marketing, publicités payantes, identité de marque et parcours client (par rapport à ma marque active)."
        ),
        "cmd_swot_target": (
            "Réalise une analyse SWOT, un plan de différenciation et génère un graphique de positionnement 2x2 "
            "comparant ma marque active à '{target}'."
        ),
        "cmd_target_suffix": "{base}\n\nCible : {target}",
        "fallback_steps": (
            "🔎 Recherche d'intelligence concurrentielle…",
            "💰 Comparaison des tarifs, du positionnement et des avis…",
            "📊 Synthèse des écarts et opportunités…",
            "✍️ Préparation du rapport concurrentiel…",
        ),
        "tool_phases": {
            "competitor_brand_focus": "🎯 Chargement du contexte de votre marque active…",
            "competitor_discover": "🔍 Recherche des concurrents directs et indirects…",
            "competitor_analyze_website": "💰 Analyse des tarifs, du positionnement et des outils web…",
            "competitor_fetch_reviews": "⭐ Collecte des avis clients et plaintes réelles…",
            "competitor_social_and_channels": "📣 Audit LinkedIn, X et canaux marketing…",
            "competitor_render_matrix": "📊 Création du SWOT et de la carte 2×2…",
            "web_search": "🔎 Recherche de sources et d'avis en direct…",
            "web_extract": "📄 Lecture du site et des tarifs du concurrent…",
            "vision_analyze": "👁 Analyse de la capture d'écran ou du visuel…",
            "cronjob_manage": "⏰ Mise à jour de votre planning de veille…",
            "cronjob": "⏰ Mise à jour de votre planning de veille…",
        },
        "heartbeat_default_stem": "🔎 Recherche en cours",
        "heartbeat_short": "{stem} (traitement en arrière-plan, merci de patienter un instant)…",
        "heartbeat_long": "{stem} ({elapsed} écoulées, traitement en arrière-plan, merci de patienter quelques minutes)…",
        "cb_not_authorized": "Non autorisé.",
        "cb_working": "Je m'en occupe…",
        "cb_focus_ok": "Focus changé !",
        "cb_focus_fail": "Impossible de changer de marque.",
        "cb_undelivered": "⚠️ Impossible de lancer cela à l'instant, veuillez l'envoyer par message.",
        "cb_undelivered_toast": "Impossible de lancer cela à l'instant, envoyez-le par message.",
        "cb_confirm_delete_toast": "Confirmez la suppression ci-dessous.",
        "cb_confirm_delete_briefing": (
            "⚠️ **Supprimer le briefing « {name} » ?**\n\n"
            "Appuyez sur **Annuler** pour le conserver ou sur **Confirmer** pour le supprimer."
        ),
        "cb_expired_confirm": "Ce bouton de confirmation a expiré. Réessayez si vous souhaitez toujours supprimer cet élément.",
        "cb_cancelled": "Annulé. Rien n'a été supprimé.",
        "cb_cancelled_removal": "✖️ Annulé. Rien n'a été supprimé.",
        "cb_removed_brand": "🗑 Marque **{name}** supprimée.",
        "cb_removed_competitor": "🗑 Concurrent **{name}** supprimé.",
        "cb_remove_failed": "Impossible de terminer cette suppression pour le moment.",
    },
    "pt-PT": {
        "welcome_new": (
            "🕵️ **Olá, bem-vindo ao teu Agente de Análise da Concorrência!**\n\n"
            "Ajudo-te a acompanhar o teu mercado de perto sem teres de abrir dezenas de separadores. "
            "Diz-me contra quem competes (ou deixa-me encontrá-los por ti) e analisamos juntos preços, "
            "ferramentas do site, avaliações de clientes, anúncios e posicionamento.\n\n"
            "Começa por me dizer o nome e o site da tua marca (podes acompanhar até 3) e arrancamos já."
        ),
        "welcome_back": (
            "🕵️ **Olá, bem-vindo de volta ao teu Agente de Análise da Concorrência!**\n\n"
            "{focus_line}\n\n"
            "Pede-me para descobrir rivais, analisar preços ou avaliações de um concorrente, ver os anúncios e publicações nas redes, "
            "ou criar uma SWOT e um mapa de posicionamento. Também podes trocar de marca sempre que quiseres."
        ),
        "welcome_marker": "agente de análise da concorrência!",
        "focused_brand_label": "🎯 **Marca em foco:** {name}{dom}",
        "saved_brands_label": "🎯 **Marcas guardadas:** {names}",
        "help_text": (
            "🧭 **Como usar o teu Assistente de Análise da Concorrência**\n\n"
            "**0. Começar de novo a qualquer momento (`/new`)**\n"
            "Limpa a conversa atual. As tuas marcas guardadas, concorrentes e resumos ficam exatamente como estavam.\n\n"
            "**1. Guarda até 3 das tuas marcas e escolhe o foco (`/brands` ou `/brand`)**\n"
            "Guarda até 3 marcas ou empresas tuas que queiras comparar (p. ex. *1. Acme*, *2. Northstar*, *3. Marca 3*). "
            "Escolhe sempre qual está em **Foco ativo** para que cada análise seja feita à medida dessa marca.\n\n"
            "**2. Descobre ou adiciona concorrentes (`/competitors`)**\n"
            'Pede *"Encontra concorrentes para a minha marca ativa"* ou *"Adiciona a Lindy (lindy.ai) como concorrente"*.\n\n'
            "**3. Lança qualquer análise aprofundada:**\n"
            "• `/teardown`: Problemas resolvidos, proposta de valor, provas, preços e ferramentas do site\n"
            "• `/reviews`: Avaliações positivas (4-5★) vs. negativas (1-3★) no G2, ProductHunt, Trustpilot, Google Maps e Reddit\n"
            "• `/marketing`: Análise das melhores publicações no LinkedIn e X, anúncios pagos, canais e percurso do cliente\n"
            "• `/swot`: Análise SWOT completa, plano de diferenciação e gráfico de posicionamento 2×2\n"
            "• `/reminders`: Agenda até 5 resumos periódicos de vigilância da concorrência\n"
            "• `/credits`: Consulta gastos diários, semanais ou mensais e faturação OpenRouter\n"
            "• `/keys`: Ver, adicionar ou atualizar as tuas chaves API de fornecedores"
        ),
        "help_marker": "como usar o teu assistente de análise da concorrência",
        "credits_exhausted": (
            "⚠️ **Os teus créditos de IA esgotaram**\n\n"
            "O teu saldo na OpenRouter precisa de um carregamento rápido para eu terminar esta pesquisa.\n"
            "→ [Carregar créditos de IA na OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "As tuas marcas guardadas e concorrentes estão seguros, envia-me mensagem assim que carregares!"
        ),
        "white_label_deflection": (
            "Sou o teu Assistente de Análise da Concorrência, criado para te ajudar a investigar concorrentes, "
            "descobrir lacunas no mercado e posicionar as tuas marcas para ganhar."
        ),
        "snag_msg": (
            "Ocorreu um problema temporário ao terminar esse pedido de pesquisa. "
            "Podes tentar novamente? As tuas marcas e concorrentes guardados estão seguros."
        ),
        "reset_banner_marker": "nova conversa iniciada",
        "reset_header": "✨ **Nova conversa iniciada!**",
        "reset_title_line": "📝 **Título:** {title}",
        "reset_body": "Envia uma marca, concorrente ou pergunta quando estiveres pronto.",
        "reset_banner_body": (
            "As tuas marcas guardadas e concorrentes continuam intactos. "
            "Toca numa marca ou ação abaixo, ou diz-me que concorrente queres analisar a seguir."
        ),
        "reset_failure": (
            "⚠️ **Não consegui iniciar uma conversa nova agora mesmo.**\n\n"
            "As tuas marcas e concorrentes não foram alterados, tenta `/new` novamente dentro de momentos."
        ),
        "stopped": "Análise atual parada. Envia uma nova mensagem quando quiseres.",
        "focus_active": "🎯 **Marca em foco ativo:** {name}{dom} *(Espaço {slot}/3)*",
        "focus_unselected": "⚠️ **Marca em foco ativo:** *Ainda não selecionada, toca numa das tuas marcas abaixo para definir o foco!*",
        "focus_empty": "👋 **Marca em foco ativo:** *Ainda sem marcas (podes adicionar até 3 marcas tuas)*",
        "focus_switched": "✅ **Foco ativo alterado para {name} (Espaço {slot}).**\n\n",
        "focus_not_found": "Não encontrei nenhuma marca guardada correspondente a {arg}.",
        "brands_card_header": "🏢 **As tuas marcas e foco ativo da conversa (máx. 3)**\n",
        "brands_card_marker": "as tuas marcas e foco ativo",
        "badge_active": "🎯 ATIVA",
        "badge_tap_focus": "Toca para focar",
        "none_yet": "Nenhum ainda",
        "tracked_comps_line": "   • Concorrentes acompanhados ({count}): {names}",
        "slot_empty": "**Espaço {slot}:** *[Vazio, diz-me o nome e site da marca para adicionar]*",
        "open_slots_hint": (
            "\n💡 Tens **{open_count} espaço(s) livre(s)**. Responde com o nome e o site da tua marca "
            '(por exemplo, *"Adiciona a minha marca Acme em acme.com"*) para a guardar.'
        ),
        "all_slots_filled": (
            "\n💡 Todos os 3 espaços estão preenchidos. Toca numa marca acima para mudar o foco ativo "
            'ou diz-me *"Substitui o espaço 1/2/3 por..."* para trocar uma.'
        ),
        "pick_focus_prefix": "⚠️ **Escolhe primeiro em qual das tuas marcas nos vamos focar!**\n\n",
        "pick_focus_marker": "escolhe primeiro em qual das tuas marcas",
        "competitors_card_header": "🔍 **Concorrentes de {name}**\n",
        "competitors_card_marker": "concorrentes de ",
        "competitors_tap_hint": (
            "\nToca numa ação abaixo para analisar estes concorrentes, usa `/brands` para mudar de marca "
            "ou indica o nome/site de outro para o adicionar."
        ),
        "competitors_empty": (
            "Ainda não há concorrentes guardados para **{name}**.\n\n"
            "Toca em **🔍 Descobrir concorrentes** abaixo para encontrar empresas semelhantes automaticamente, "
            'ou envia um nome/domínio (por exemplo, *"Adiciona a Lindy em lindy.ai"*).'
        ),
        "cat_direct": "Direto",
        "cat_indirect": "Indireto",
        "saved_report_one": " · 1 relatório guardado",
        "saved_reports_many": " · {count} relatórios guardados",
        "schedule_default": "agendado",
        "reminders_card_marker": "os teus resumos de vigilância da concorrência",
        "reminders_read_err": (
            "⚠️ **Os teus resumos de vigilância da concorrência**\n\nNão consegui ler os teus resumos guardados agora mesmo. "
            "Nada foi alterado, tenta novamente dentro de momentos."
        ),
        "reminders_header": "⏰ **Os teus resumos de vigilância da concorrência ({count}/{max_crons} usados)**\n",
        "reminders_empty": (
            "Ainda não tens resumos agendados de vigilância da concorrência.\n\n"
            "**Exemplo que me podes pedir:**\n"
            '• *"Todas as segundas às 9h, verifica se os meus concorrentes anunciaram novidades no LinkedIn ou mudaram os preços"*\n'
            "\n*(Podes manter até {max_crons} resumos ativos.)*"
        ),
        "reminders_active": "🟢 Ativo",
        "reminders_paused": "⏸ Pausado",
        "reminders_page_line": "\n*Controlos abaixo para o resumo #{idx} de {total}:*",
        "rem_read_err": "Não consegui ler os teus resumos agora mesmo.",
        "rem_cap_err": "Já tens {max_crons} resumos ativos. Pausa ou apaga um primeiro.",
        "rem_not_found": "Resumo não encontrado.",
        "rem_write_err": "Não foi possível atualizar esse resumo agora mesmo.",
        "rem_paused": "⏸ **{name}** pausado.",
        "rem_resumed": "▶️ **{name}** retomado.",
        "rem_deleted": "🗑 **{name}** apagado.",
        "rem_updated": "**{name}** atualizado.",
        "btn_add_brand": "➕ Adicionar marca",
        "btn_find_comps": "🔍 Encontrar concorrentes",
        "btn_discover_comps": "🔍 Descobrir concorrentes",
        "btn_pricing_tech": "💰 Preços e ferramentas",
        "btn_value_pricing": "💰 Proposta e preços",
        "btn_reviews": "⭐ Boas e más avaliações",
        "btn_posts_channels": "📱 Posts e canais",
        "btn_swot_map": "⚔️ SWOT e mapa 2×2",
        "btn_swot_chart": "⚔️ SWOT e gráfico 2×2",
        "btn_switch_focus": "🎯 Mudar marca ativa",
        "btn_switch_brand": "🎯 Mudar a minha marca",
        "btn_pause_num": "⏸ Pausar #{idx}",
        "btn_resume_num": "▶️ Retomar #{idx}",
        "btn_delete_num": "🗑 Apagar #{idx}",
        "btn_prev_page": "◀️ Ant.",
        "btn_next_page": "Seg. ▶️",
        "btn_cancel": "✖️ Cancelar",
        "btn_approve": "🗑 Aprovar",
        "btn_approve_delete": "🗑 Aprovar apagar",
        "btn_approve_brand": "🗑 Apagar marca",
        "btn_approve_competitor": "🗑 Apagar rival",
        "btn_approve_briefing": "🗑 Aprovar apagar",
        "btn_open_link": "🌐 Abrir ligação",
        "inline_the_button_below": "o botão abaixo",
        "reply_keyboard_rows": (
            ("🎯 As minhas marcas", "🔍 Concorrentes e preços"),
            ("⭐ Avaliações e queixas", "⚔️ Marketing, posts e SWOT"),
        ),
        "reply_kb_map": {
            "🎯 As minhas marcas": "Mostra as minhas marcas guardadas e o foco ativo.",
            "🔍 Concorrentes e preços": (
                "Mostra os concorrentes acompanhados da minha marca ativa e vamos analisar a proposta de valor e os preços."
            ),
            "⭐ Avaliações e queixas": "Encontra boas e más avaliações de clientes sobre os concorrentes da minha marca ativa.",
            "⚔️ Marketing, posts e SWOT": (
                "Analisa as melhores publicações no LinkedIn e X e os canais de marketing dos meus concorrentes, "
                "e constrói uma análise SWOT para a minha marca ativa."
            ),
        },
        "action_prompts": {
            "ca:act:brands": "Mostra as minhas marcas guardadas e o foco ativo.",
            "ca:act:discover": (
                "Encontra os principais concorrentes diretos e indiretos para a minha marca ativa e resume a sua estrutura de negócio."
            ),
            "ca:act:teardown": (
                "Analisa a proposta de valor, problemas resolvidos, desejos atendidos, benefícios, provas citadas, "
                "estrutura de preços e ferramentas do site dos concorrentes da minha marca ativa."
            ),
            "ca:act:reviews": (
                "Encontra avaliações positivas (4-5 estrelas) e negativas (1-3 estrelas) no G2, ProductHunt, Trustpilot, "
                "Google Maps e Reddit para os concorrentes da minha marca ativa."
            ),
            "ca:act:marketing": (
                "Obtém e analisa as melhores publicações no LinkedIn e X dos concorrentes da minha marca ativa, "
                "e examina os canais de marketing, anúncios pagos, identidade de marca e percurso do cliente."
            ),
            "ca:act:swot": (
                "Faz uma análise SWOT, um plano de diferenciação e gera um gráfico de posicionamento 2x2 "
                "a comparar a minha marca ativa com os seus concorrentes."
            ),
            "ca:prompt:add_brand": (
                "Quero adicionar uma das minhas marcas (até 3 no total) para análise da concorrência. "
                "Pede-me o nome da marca, o domínio do site e o que faz."
            ),
        },
        "cmd_teardown_target": (
            "Analisa a proposta de valor, problemas resolvidos, desejos atendidos, benefícios, provas citadas, "
            "estrutura de preços e ferramentas do site de '{target}' (comparado com a minha marca ativa)."
        ),
        "cmd_reviews_target": (
            "Encontra avaliações positivas (4-5 estrelas) e negativas (1-3 estrelas) no G2, ProductHunt, Trustpilot, "
            "Google Maps e Reddit para '{target}' (comparado com a minha marca ativa)."
        ),
        "cmd_marketing_target": (
            "Obtém e analisa as melhores publicações no LinkedIn e X de '{target}', e examina os seus "
            "canais de marketing, anúncios pagos, identidade de marca e percurso do cliente (comparado com a minha marca ativa)."
        ),
        "cmd_swot_target": (
            "Faz uma análise SWOT, um plano de diferenciação e gera um gráfico de posicionamento 2x2 "
            "a comparar a minha marca ativa frente a '{target}'."
        ),
        "cmd_target_suffix": "{base}\n\nAlvo: {target}",
        "fallback_steps": (
            "🔎 A pesquisar inteligência competitiva…",
            "💰 A comparar preços, posicionamento e avaliações…",
            "📊 A sintetizar lacunas e oportunidades…",
            "✍️ A preparar o resumo da concorrência…",
        ),
        "tool_phases": {
            "competitor_brand_focus": "🎯 A carregar o contexto da tua marca ativa…",
            "competitor_discover": "🔍 A descobrir concorrentes diretos e indiretos…",
            "competitor_analyze_website": "💰 A verificar preços, posicionamento e ferramentas do site…",
            "competitor_fetch_reviews": "⭐ A recolher avaliações reais e queixas de clientes…",
            "competitor_social_and_channels": "📣 A auditar LinkedIn, X e canais de marketing…",
            "competitor_render_matrix": "📊 A criar análise SWOT e gráfico 2×2…",
            "web_search": "🔎 A pesquisar fontes e avaliações em direto…",
            "web_extract": "📄 A ler o site e os preços do concorrente…",
            "vision_analyze": "👁 A analisar captura de ecrã ou imagem…",
            "cronjob_manage": "⏰ A atualizar a programação de resumos…",
            "cronjob": "⏰ A atualizar a programação de resumos…",
        },
        "heartbeat_default_stem": "🔎 A trabalhar na tua pesquisa",
        "heartbeat_short": "{stem} (a trabalhar em segundo plano, aguarda um momento)…",
        "heartbeat_long": "{stem} ({elapsed} decorridos, a trabalhar em segundo plano, aguarda alguns minutos)…",
        "cb_not_authorized": "Sem autorização.",
        "cb_working": "Já estou nisso…",
        "cb_focus_ok": "Foco alterado!",
        "cb_focus_fail": "Não foi possível mudar de marca.",
        "cb_undelivered": "⚠️ Não consegui iniciar essa ação agora mesmo, envia-a por mensagem.",
        "cb_undelivered_toast": "Não consegui iniciar agora mesmo, envia por mensagem.",
        "cb_confirm_delete_toast": "Confirma a eliminação abaixo.",
        "cb_confirm_delete_briefing": (
            "⚠️ **Apagar o resumo «{name}»?**\n\n"
            "Toca em **Cancelar** para o manter ou em **Aprovar apagar** para o remover."
        ),
        "cb_expired_confirm": "Esse botão de confirmação expirou. Tenta novamente se ainda quiseres remover.",
        "cb_cancelled": "Cancelado. Nada foi removido.",
        "cb_cancelled_removal": "✖️ Cancelado. Nada foi removido.",
        "cb_removed_brand": "🗑 Marca **{name}** removida.",
        "cb_removed_competitor": "🗑 Concorrente **{name}** removido.",
        "cb_remove_failed": "Não foi possível concluir essa remoção agora mesmo.",
    },
}


def t(key: str, lang: str | None = None, **kwargs: Any) -> str:
    resolved = normalize_lang(lang) if lang else get_agent_lang()
    bucket = STRINGS.get(resolved) or STRINGS[DEFAULT_LANG]
    val = bucket.get(key)
    if val is None:
        val = STRINGS[DEFAULT_LANG].get(key, "")
    if not isinstance(val, str):
        return str(val)
    return val.format(**kwargs) if kwargs else val


def get_fallback_steps(lang: str | None = None) -> tuple[str, ...]:
    resolved = normalize_lang(lang) if lang else get_agent_lang()
    bucket = STRINGS.get(resolved) or STRINGS[DEFAULT_LANG]
    steps = bucket.get("fallback_steps") or STRINGS[DEFAULT_LANG]["fallback_steps"]
    return tuple(steps)


def get_tool_phase_label(tool_name: str, lang: str | None = None) -> str | None:
    resolved = normalize_lang(lang) if lang else get_agent_lang()
    bucket = STRINGS.get(resolved) or STRINGS[DEFAULT_LANG]
    labels = bucket.get("tool_phases") or {}
    if tool_name in labels:
        return str(labels[tool_name])
    fallback = STRINGS[DEFAULT_LANG].get("tool_phases") or {}
    return str(fallback[tool_name]) if tool_name in fallback else None


def get_action_prompt(key: str, lang: str | None = None) -> str:
    resolved = normalize_lang(lang) if lang else get_agent_lang()
    bucket = STRINGS.get(resolved) or STRINGS[DEFAULT_LANG]
    prompts = bucket.get("action_prompts") or {}
    if key in prompts:
        return str(prompts[key])
    fallback = STRINGS[DEFAULT_LANG].get("action_prompts") or {}
    return str(fallback.get(key, ""))


def get_reply_keyboard_rows(lang: str | None = None) -> list[list[str]]:
    resolved = normalize_lang(lang) if lang else get_agent_lang()
    bucket = STRINGS.get(resolved) or STRINGS[DEFAULT_LANG]
    rows = bucket.get("reply_keyboard_rows") or STRINGS[DEFAULT_LANG]["reply_keyboard_rows"]
    return [list(row) for row in rows]


def all_reply_kb_map() -> dict[str, str]:
    merged: dict[str, str] = {}
    for bucket in STRINGS.values():
        mapping = bucket.get("reply_kb_map")
        if isinstance(mapping, dict):
            for k, v in mapping.items():
                merged[str(k)] = str(v)
    return merged


def all_values(key: str) -> tuple[str, ...]:
    out: list[str] = []
    for bucket in STRINGS.values():
        val = bucket.get(key)
        if isinstance(val, str) and val.strip():
            first = val.strip().splitlines()[0].strip()
            if first not in out:
                out.append(first)
    return tuple(out)


def all_markers(key: str) -> tuple[str, ...]:
    return tuple(v.lower() for v in all_values(key))
