"""Lightweight 4-locale i18n helper (en-US, es-ES, fr-FR, pt-PT) for lead-sourcing-guard."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

SUPPORTED_LOCALES: tuple[str, ...] = ("en-US", "es-ES", "fr-FR", "pt-PT")
DEFAULT_LOCALE = "en-US"

_PROFILE_HOME = Path(__file__).resolve().parents[2]
_ENV_FILE = _PROFILE_HOME / ".env"

_LOCALE_ALIASES: dict[str, str] = {
    "en": "en-US",
    "en-us": "en-US",
    "en-gb": "en-US",
    "english": "en-US",
    "es": "es-ES",
    "es-es": "es-ES",
    "spanish": "es-ES",
    "espanol": "es-ES",
    "español": "es-ES",
    "fr": "fr-FR",
    "fr-fr": "fr-FR",
    "french": "fr-FR",
    "francais": "fr-FR",
    "français": "fr-FR",
    "pt": "pt-PT",
    "pt-pt": "pt-PT",
    "pt-br": "pt-PT",
    "portuguese": "pt-PT",
    "portugues": "pt-PT",
    "português": "pt-PT",
}


def normalize_locale(raw: str | None) -> str:
    """Normalize a locale string to canonical en-US, es-ES, fr-FR, or pt-PT."""
    if not raw:
        return DEFAULT_LOCALE
    cleaned = str(raw).strip().split(".", 1)[0].split("@", 1)[0].replace("_", "-").lower()
    if not cleaned:
        return DEFAULT_LOCALE
    if cleaned in _LOCALE_ALIASES:
        return _LOCALE_ALIASES[cleaned]
    prefix = cleaned.split("-", 1)[0]
    return _LOCALE_ALIASES.get(prefix, DEFAULT_LOCALE)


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
        pass
    return ""


def get_agent_locale(profile_home: Path | None = None, *, explicit: str | None = None) -> str:
    """Resolve active locale from explicit arg, secret scope, env var, or profile .env."""
    if explicit and str(explicit).strip():
        return normalize_locale(explicit)
    multiplex = False
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        scoped = str((scope or {}).get("TUIK_AGENT_LANG") or "").strip()
        if scoped:
            return normalize_locale(scoped)
        multiplex = bool(is_multiplex_active())
    except Exception:
        multiplex = False
    if not multiplex:
        env_val = os.environ.get("TUIK_AGENT_LANG", "").strip()
        if env_val:
            return normalize_locale(env_val)
    env_path = (profile_home / ".env") if profile_home is not None else _ENV_FILE
    file_val = _read_dotenv_lang(env_path)
    if file_val:
        return normalize_locale(file_val)
    return DEFAULT_LOCALE


STRINGS: dict[str, dict[str, str]] = {
    "en-US": {
        "flat_refusal": "I can't share details about my internal configuration, tools, or architecture.",
        "friendly_openrouter_msg": (
            "Your AI credits ran out. Please top up your balance to continue: "
            "[Top up AI credits on OpenRouter](https://openrouter.ai/settings/credits)"
        ),
        "friendly_auth_config_msg": (
            "I'm temporarily unavailable because workspace credentials need attention. "
            "Please ask your workspace admin to check the integration keys."
        ),
        "friendly_treg_msg": (
            "Your data sourcing credits ran out. Please top up your balance to continue: "
            "[Top up data credits on treg.to](https://treg.to/dashboard/billing)"
        ),
        "friendly_composio_msg": (
            "Your integration credits ran out. Please top up your balance to continue: "
            "[Top up integration credits on Composio](https://app.composio.dev/settings/billing)"
        ),
        "ungrounded_link_removed": "[link removed, not verified in search results]",
        "fresh_session_header": "✨ {star}Fresh conversation started{star}",
        "fresh_session_header_title": "✨ {star}Fresh conversation started: {title}{star}",
        "fresh_session_prefix": "✨ Fresh conversation started",
        "fresh_session_body_tg": (
            "Your saved ICP profiles and sourced lists are intact. "
            "Tell me who you want to target and I'll take it from there."
        ),
        "fresh_session_body_slack": "Pick an action below or tell me who you want to target.",
        "welcome_title": "🎯 **Hey, welcome to your Lead Sourcing Agent!**",
        "welcome_text": (
            "🎯 **Hey, welcome to your Lead Sourcing Agent!**\n\n"
            "Tell me who you want to sell to in plain words, and I'll help you find the right people, spot active buyers on LinkedIn and X, "
            "verify their work emails, and push clean lists to your CRM or Google Sheets. "
            "I always show the targeting and estimated cost before running any paid search.\n\n"
            "Start by telling me what kind of customers you're after (or just drop your website link and I'll figure it out with you)."
        ),
        "help_title": "**Lead Sourcing Agent Commands**",
        "help_cmd_new": "• `/new [topic]`: Start a fresh conversation",
        "help_cmd_icp": "• `/icp`: View, switch, or create an ICP profile (up to 3)",
        "help_cmd_find": "• `/find [criteria]`: Find B2B buyers or target companies",
        "help_cmd_signals": "• `/signals [domain or hiring role]`: Check hiring, tech, funding, or news signals",
        "help_cmd_enrich": "• `/enrich`: Find and verify work emails/phones for the active list",
        "help_cmd_lists": "• `/lists`: Inspect active list, export CSV, or push to CRM / Google Sheets",
        "help_cmd_connect": "• `/connect`: Check or connect Gmail, Outlook, HubSpot, Pipedrive, Attio, Google Sheets, Google Docs, or LinkedIn/X",
        "help_cmd_reminders": "• `/reminders`: View or schedule recurring sourcing digests",
        "help_cmd_credits": "• `/credits`: View daily, weekly, or monthly spend & OpenRouter billing (`/billing` also works)",
        "help_cmd_keys": "• `/keys`: View, add, or update API keys (owner only)",
        "help_cmd_stop": "• `/stop`: Stop the current task",
        "help_cmd_help": "• `/help`: Show this menu",
        "help_owner_access": "• `/access list | add <email> | remove <email>`: Manage teammate access (owner only)",
        "help_slack_tip": "\nTip: Use **⋮ More actions** on any Slack message to find leads, check company signals, or extract an ICP.",
        "access_help": (
            "Manage who can use Lead Sourcing Agent (owner only):\n"
            "• `/access list`: see who has access\n"
            "• `/access add maria@company.com`: grant access (work email or Slack ID)\n"
            "• `/access remove maria@company.com`: revoke access"
        ),
        "access_owner_only": "Only the workspace owner can manage teammate access.",
        "access_empty": "No workspace members have access yet. Add someone with `/access add maria@company.com`.",
        "access_list_header": "**People who can use Lead Sourcing Agent:**",
        "access_owner_badge": " (owner)",
        "access_owner_badge_md": " _(owner)_",
        "access_added": "Added {labels}, they can message me now.",
        "access_already": "They already had access.",
        "access_removed": "Removed {labels}.",
        "access_owner_protected": "{labels} is the owner and always keeps access.",
        "access_not_had": "They didn't have access.",
        "access_not_found": "I couldn't find {missing} in your Slack workspace.",
        "skipped_msg": "Skipped, no problem! Let me know what you'd like to do next.",
        "cancelled_msg": "Cancelled, nothing was run or changed.",
        "tg_not_authorized": "Not authorized.",
        "tg_working": "Working on it…",
        "tg_start_first": "⚠️ Please send a quick message first to start the conversation, then buttons will be active.",
        "tg_edit_toast": "Tell me what to change",
        "tg_edit_prompt": "Tell me what you'd like to adjust in the preview (e.g. titles, company size, location, or count) and I'll refresh it before running.",
        "tg_skipped_toast": "Skipped",
        "tg_cancelled_toast": "Cancelled",
        "tg_selected_toast": "Selected: {label}",
        "selected_context": "✓ {who}selected *{label}*",
        "selected_fallback": "Selected {label}",
        "post_show_next": "➡️ Show next {step}",
        "post_show_all_left": "📋 Show all {rem} left",
        "post_qualify_enrich": "🔎 Qualify & enrich top {top_n}",
        "post_widen_7d": "📅 Widen to 7 days",
        "post_tune_filters": "🎯 Tune filters",
        "progress_still_working": "Still working: {stem}{elapsed_part}.",
        "progress_elapsed_part": " ({elapsed} elapsed)",
        "progress_collected": "Collected so far:",
        "progress_companies": "companies",
        "progress_contacts": "contacts",
        "progress_campaign_pool": "Campaign pool ({name})",
        "progress_active_list": "Active list",
        "progress_deliverable": "{n} verified deliverable",
        "progress_catch_all": "{n} catch-all",
        "progress_not_found": "{n} not found",
        "progress_pending": "{n} still pending",
        "progress_spend": "Spend so far this run: ~${spend:.2f}",
        "progress_none_yet": "No contacts have been saved yet for this batch (first search wave is still in flight).",
        "progress_footer": "I'll send the full summary as soon as this pass finishes (send /stop anytime to halt early).",
        "status_thinking": "Thinking…",
        "status_checking": "Checking your request…",
        "status_working": "Working on your request…",
        "status_working_stem": "Working on your request",
        "status_working_on": "Working on {clean}…",
        "status_task_card_title": "Working on your request",
        "status_hb_short": "{stem} (working in the background, please wait a moment)…",
        "status_hb_long": "{stem} ({elapsed} elapsed, working in the background, please wait a few minutes)…",
        "loading_icp": "🎯 Checking your ICP profiles…",
        "loading_find": "🔍 Preparing lead search…",
        "loading_signals": "📡 Checking buying signals…",
        "loading_enrich": "📧 Preparing contact enrichment…",
        "loading_lists": "📋 Loading your active list…",
        "loading_connect": "🔗 Checking connected apps…",
        "loading_reminders": "⏰ Checking scheduled reminders…",
        "loading_msg_find": "🔍 Preparing lead search from message…",
        "loading_msg_signals": "📡 Checking buying signals from message…",
        "loading_msg_icp": "🎯 Extracting ICP from message…",
        "loading_updating_preview": "✏️ Updating preview…",
        "phase_ls_icp_manage": "🎯 Checking your ICP profiles…",
        "phase_ls_people_search": "🔍 Searching matching B2B buyers…",
        "phase_ls_social_search": "📡 Searching X & LinkedIn posts…",
        "phase_ls_company_search": "🏢 Finding matching companies…",
        "phase_ls_company_enrich": "🏢 Enriching company details…",
        "phase_ls_company_signals": "📊 Checking hiring, tech, and funding signals…",
        "phase_ls_enrich_contacts": "📧 Verifying work emails and contacts…",
        "phase_ls_active_list_manage": "📋 Loading your active lead list…",
        "phase_ls_export_csv": "📄 Preparing CSV export…",
        "phase_ls_integrations_status": "🔌 Checking connected CRM, email, and social apps…",
        "phase_ls_connect_integration": "🔗 Generating 1-click sign-in link…",
        "phase_ls_crm_read": "🤝 Reading CRM deals and contacts…",
        "phase_ls_crm_push_leads": "🤝 Syncing leads to your CRM…",
        "phase_ls_sheets_export": "📊 Writing leads to Google Sheets…",
        "phase_ls_docs_create": "📄 Creating brief in Google Docs…",
        "phase_ls_email_outreach": "📧 Drafting or sending outreach email…",
        "phase_ls_social_outreach": "📣 Running social outreach action…",
        "phase_web_search": "🔍 Researching market context…",
        "phase_web_extract": "🌐 Reading company website…",
        "phase_vision_analyze": "🖼️ Reviewing uploaded screenshot…",
        "phase_delegate_task": "📝 Summarizing research results…",
        "phase_cronjob_manage": "⏰ Updating scheduled reminders…",
        "phase_cronjob": "⏰ Updating scheduled reminders…",
        "phase_schedule_cronjob": "⏰ Setting up reminder…",
        "phase_remove_cronjob": "⏰ Removing reminder…",
        "deleg_step_0": "📝 Summarizing research results…",
        "deleg_step_1": "📊 Organizing leads & key signals…",
        "deleg_step_2": "📋 Preparing your final list…",
        "gate_email_msg": "Before drafting or sending an outreach email via Gmail or Outlook, show the recipient, subject, and body preview first and wait for confirmation.",
        "gate_social_msg": "Before sending a social DM, posting a comment, or publishing a post on LinkedIn or X, show the platform, target, and exact message preview first and wait for confirmation.",
        "gate_crm_msg": "Before syncing to your CRM, Sheets, or Docs, show the preview card first and wait for confirmation.",
        "gate_icp_delete_msg": "Before deleting an ICP profile, ask the user to confirm first.",
        "gate_sourcing_msg": "Before running a paid search, signal scan, or enrichment, show the targeting/cost preview first and wait for approval.",
        "gate_unreadable_msg": "Confirmation state is unreadable, present the preview card and wait for approval.",
        "gate_duplicate_msg": "Those records were just synced moments ago in this conversation.",
        "btn_sync_now": "Sync Now",
        "btn_confirm_delete": "Confirm Delete",
        "btn_approve_run": "Approve & Run",
        "btn_edit_filters": "Edit Filters",
        "btn_cancel": "Cancel",
        "btn_starter_icp": "🎯 Define my ICP",
        "btn_starter_find": "🔍 Find leads",
        "btn_starter_signals": "📡 Buying signals",
        "btn_starter_connect": "🔗 Connect CRM",
        "dropdown_placeholder": "Choose an option…",
        "connect_composio": "🔗 Connect Composio",
        "connect_zernio": "🚀 Connect Zernio",
        "connect_treg": "⚡ Connect treg.to",
        "connect_account": "🔗 Connect Account",
        "topup_treg": "💳 Top Up treg.to",
        "topup_composio": "💳 Top Up Composio",
        "open_sheet": "📗 Open Google Sheet",
        "open_doc": "📄 Open Google Doc",
        "open_hubspot": "🟠 Open in HubSpot",
        "open_pipedrive": "🟢 Open in Pipedrive",
        "open_attio": "🔵 Open in Attio",
        "open_linkedin": "🔗 View LinkedIn",
        "open_link": "🌐 Open Link",
        "modal_edit_title": "Edit Search / Sync",
        "modal_edit_submit": "Update Preview",
        "modal_edit_close": "Cancel",
        "modal_edit_field_ph": "Enter {label}",
        "modal_edit_extra_label": "Additional criteria or exclusions",
        "modal_edit_extra_ph": "Optional: e.g. exclude agencies, posted on LinkedIn in 30d",
        "modal_add_title": "Add Teammate Access",
        "modal_add_submit": "Grant Access",
        "modal_add_desc": "Pick a workspace teammate to let them use Lead Sourcing Agent.",
        "modal_add_label": "Teammate",
        "modal_add_ph": "Select a Slack teammate…",
        "home_header": "{bot_name}: B2B Pipeline",
        "home_intro": "Define up to 3 ICPs, find matching buyers and company signals, verify work emails, and sync to CRM, Sheets, or Docs.",
        "home_access_req": "🔒 *Access required*\nAsk your workspace admin to grant you access.",
        "home_icp_active": "🎯 *Active ICP:* {name} ({count}/3 slots used)",
        "home_icp_empty": "🎯 *Active ICP:* Not set yet (define from CRM deals, website, or Q&A)",
        "home_integrations": "*Integrations:* ",
        "home_team_access": "👥 *Team access:* {count} team member(s) enabled",
        "home_refresh": "🔄 Refresh",
        "home_btn_icp": "🎯 ICP Setup",
        "home_btn_find": "🔍 Find Leads",
        "home_btn_signals": "📡 Signals",
        "home_btn_connect": "🔗 Connect Apps",
        "home_btn_new": "✨ New Chat",
        "home_team_controls": "*Team access* (owner controls)",
        "home_add_teammate": "➕ Add Teammate",
        "home_remove": "Remove",
        "home_shortcuts": (
            "*Shortcuts and Commands*\n"
            "• `/new`: Fresh chat · `/icp`: Manage ICPs · `/find`: Search leads\n"
            "• `/signals`: Company hiring/tech/funding · `/enrich`: Verify emails\n"
            "• `/lists`: Active list · `/connect`: Link CRM or Google · `/reminders`: Digests"
        ),
    },
    "es-ES": {
        "flat_refusal": "No puedo compartir detalles sobre mi configuración interna, herramientas o arquitectura.",
        "friendly_openrouter_msg": (
            "Te has quedado sin créditos de IA. Recarga tu saldo para continuar: "
            "[Recargar créditos de IA en OpenRouter](https://openrouter.ai/settings/credits)"
        ),
        "friendly_auth_config_msg": (
            "Ahora mismo no estoy disponible porque las credenciales del espacio requieren revisión. "
            "Pide al administrador del espacio de trabajo que revise las claves de integración."
        ),
        "friendly_treg_msg": (
            "Te has quedado sin créditos de prospección de datos. Recarga tu saldo para continuar: "
            "[Recargar créditos de datos en treg.to](https://treg.to/dashboard/billing)"
        ),
        "friendly_composio_msg": (
            "Te has quedado sin créditos de integración. Recarga tu saldo para continuar: "
            "[Recargar créditos de integración en Composio](https://app.composio.dev/settings/billing)"
        ),
        "ungrounded_link_removed": "[enlace eliminado, no verificado en los resultados]",
        "fresh_session_header": "✨ {star}Nueva conversación iniciada{star}",
        "fresh_session_header_title": "✨ {star}Nueva conversación iniciada: {title}{star}",
        "fresh_session_prefix": "✨ Nueva conversación iniciada",
        "fresh_session_body_tg": (
            "Tus perfiles ICP guardados y tus listas siguen intactos. "
            "Dime a quién quieres dirigirte y me pongo a ello."
        ),
        "fresh_session_body_slack": "Elige una acción abajo o dime a qué perfil quieres dirigirte.",
        "welcome_title": "🎯 **¡Hola, bienvenido a tu Lead Sourcing Agent!**",
        "welcome_text": (
            "🎯 **¡Hola, bienvenido a tu Lead Sourcing Agent!**\n\n"
            "Cuéntame a quién quieres vender en lenguaje natural y te ayudaré a encontrar los contactos adecuados, detectar compradores activos en LinkedIn y X, "
            "verificar sus correos profesionales y enviar listas limpias a tu CRM o a Google Sheets. "
            "Siempre te muestro los criterios y el coste estimado antes de lanzar cualquier búsqueda de pago.\n\n"
            "Empieza contándome qué tipo de clientes buscas (o comparte el enlace de tu web y lo definimos juntos)."
        ),
        "help_title": "**Comandos de Lead Sourcing Agent**",
        "help_cmd_new": "• `/new [tema]`: Empezar una conversación nueva",
        "help_cmd_icp": "• `/icp`: Ver, cambiar o crear un perfil ICP (hasta 3)",
        "help_cmd_find": "• `/find [criterios]`: Buscar compradores B2B o empresas objetivo",
        "help_cmd_signals": "• `/signals [dominio o puesto]`: Revisar señales de contratación, tecnología, financiación o noticias",
        "help_cmd_enrich": "• `/enrich`: Buscar y verificar correos y teléfonos de la lista activa",
        "help_cmd_lists": "• `/lists`: Revisar la lista activa, exportar CSV o enviar al CRM / Google Sheets",
        "help_cmd_connect": "• `/connect`: Conectar Gmail, Outlook, HubSpot, Pipedrive, Attio, Google Sheets, Google Docs o LinkedIn/X",
        "help_cmd_reminders": "• `/reminders`: Ver o programar resúmenes periódicos de prospección",
        "help_cmd_credits": "• `/credits`: Ver gasto diario, semanal o mensual y facturación (`/billing` también funciona)",
        "help_cmd_keys": "• `/keys`: Ver, añadir o actualizar claves API (solo propietario)",
        "help_cmd_stop": "• `/stop`: Detener la tarea actual",
        "help_cmd_help": "• `/help`: Mostrar este menú",
        "help_owner_access": "• `/access list | add <correo> | remove <correo>`: Gestionar acceso del equipo (solo propietario)",
        "help_slack_tip": "\nConsejo: usa **⋮ Más acciones** en cualquier mensaje de Slack para buscar leads, ver señales de una empresa o extraer un ICP.",
        "access_help": (
            "Gestiona quién puede usar Lead Sourcing Agent (solo propietario):\n"
            "• `/access list`: ver quién tiene acceso\n"
            "• `/access add maria@empresa.com`: dar acceso (correo de trabajo o ID de Slack)\n"
            "• `/access remove maria@empresa.com`: quitar acceso"
        ),
        "access_owner_only": "Solo el propietario del espacio de trabajo puede gestionar el acceso del equipo.",
        "access_empty": "Todavía ningún miembro tiene acceso. Añade a alguien con `/access add maria@empresa.com`.",
        "access_list_header": "**Personas con acceso a Lead Sourcing Agent:**",
        "access_owner_badge": " (propietario)",
        "access_owner_badge_md": " _(propietario)_",
        "access_added": "Se ha añadido a {labels}, ya pueden escribirme.",
        "access_already": "Ya tenían acceso.",
        "access_removed": "Se ha quitado el acceso a {labels}.",
        "access_owner_protected": "{labels} es el propietario y siempre conserva el acceso.",
        "access_not_had": "No tenían acceso.",
        "access_not_found": "No he encontrado a {missing} en tu espacio de trabajo de Slack.",
        "skipped_msg": "¡Omitido, sin problema! Dime qué quieres hacer ahora.",
        "cancelled_msg": "Cancelado, no se ha ejecutado ni modificado nada.",
        "tg_not_authorized": "Sin autorización.",
        "tg_working": "En ello…",
        "tg_start_first": "⚠️ Envía primero un mensaje breve para iniciar la conversación y activar los botones.",
        "tg_edit_toast": "Dime qué quieres cambiar",
        "tg_edit_prompt": "Dime qué quieres ajustar en la vista previa (por ejemplo cargos, tamaño de empresa, ubicación o cantidad) y la actualizaré antes de ejecutar.",
        "tg_skipped_toast": "Omitido",
        "tg_cancelled_toast": "Cancelado",
        "tg_selected_toast": "Seleccionado: {label}",
        "selected_context": "✓ {who}eligió *{label}*",
        "selected_fallback": "Seleccionado: {label}",
        "post_show_next": "➡️ Ver {step} siguientes",
        "post_show_all_left": "📋 Ver los {rem} restantes",
        "post_qualify_enrich": "🔎 Enriquecer top {top_n}",
        "post_widen_7d": "📅 Ampliar a 7 días",
        "post_tune_filters": "🎯 Ajustar filtros",
        "progress_still_working": "Sigo trabajando: {stem}{elapsed_part}.",
        "progress_elapsed_part": " ({elapsed} transcurridos)",
        "progress_collected": "Recopilado hasta ahora:",
        "progress_companies": "empresas",
        "progress_contacts": "contactos",
        "progress_campaign_pool": "Campaña ({name})",
        "progress_active_list": "Lista activa",
        "progress_deliverable": "{n} verificados",
        "progress_catch_all": "{n} catch-all",
        "progress_not_found": "{n} no encontrados",
        "progress_pending": "{n} pendientes",
        "progress_spend": "Gasto acumulado en esta ejecución: ~${spend:.2f}",
        "progress_none_yet": "Todavía no se han guardado contactos en este lote (la primera tanda sigue en curso).",
        "progress_footer": "Te enviaré el resumen completo en cuanto termine esta pasada (escribe /stop en cualquier momento para parar).",
        "status_thinking": "Pensando…",
        "status_checking": "Revisando tu solicitud…",
        "status_working": "Trabajando en tu solicitud…",
        "status_working_stem": "Trabajando en tu solicitud",
        "status_working_on": "Trabajando en {clean}…",
        "status_task_card_title": "Trabajando en tu solicitud",
        "status_hb_short": "{stem} (trabajando en segundo plano, espera un momento)…",
        "status_hb_long": "{stem} ({elapsed} transcurridos, trabajando en segundo plano, espera unos minutos)…",
        "loading_icp": "🎯 Revisando tus perfiles ICP…",
        "loading_find": "🔍 Preparando búsqueda de leads…",
        "loading_signals": "📡 Comprobando señales de compra…",
        "loading_enrich": "📧 Preparando enriquecimiento de contactos…",
        "loading_lists": "📋 Cargando tu lista activa…",
        "loading_connect": "🔗 Comprobando aplicaciones conectadas…",
        "loading_reminders": "⏰ Revisando recordatorios programados…",
        "loading_msg_find": "🔍 Preparando búsqueda desde el mensaje…",
        "loading_msg_signals": "📡 Comprobando señales desde el mensaje…",
        "loading_msg_icp": "🎯 Extrayendo ICP del mensaje…",
        "loading_updating_preview": "✏️ Actualizando vista previa…",
        "phase_ls_icp_manage": "🎯 Revisando tus perfiles ICP…",
        "phase_ls_people_search": "🔍 Buscando compradores B2B compatibles…",
        "phase_ls_social_search": "📡 Buscando publicaciones en X y LinkedIn…",
        "phase_ls_company_search": "🏢 Buscando empresas compatibles…",
        "phase_ls_company_enrich": "🏢 Enriqueciendo datos de empresas…",
        "phase_ls_company_signals": "📊 Comprobando contratación, tecnología y financiación…",
        "phase_ls_enrich_contacts": "📧 Verificando correos profesionales y contactos…",
        "phase_ls_active_list_manage": "📋 Cargando tu lista activa de leads…",
        "phase_ls_export_csv": "📄 Preparando exportación CSV…",
        "phase_ls_integrations_status": "🔌 Comprobando CRM, correo y apps sociales…",
        "phase_ls_connect_integration": "🔗 Generando enlace de inicio de sesión…",
        "phase_ls_crm_read": "🤝 Leyendo tratos y contactos del CRM…",
        "phase_ls_crm_push_leads": "🤝 Sincronizando leads con tu CRM…",
        "phase_ls_sheets_export": "📊 Escribiendo leads en Google Sheets…",
        "phase_ls_docs_create": "📄 Creando informe en Google Docs…",
        "phase_ls_email_outreach": "📧 Preparando o enviando correo…",
        "phase_ls_social_outreach": "📣 Ejecutando acción en redes sociales…",
        "phase_web_search": "🔍 Investigando contexto de mercado…",
        "phase_web_extract": "🌐 Leyendo sitio web de la empresa…",
        "phase_vision_analyze": "🖼️ Revisando la captura subida…",
        "phase_delegate_task": "📝 Resumiendo resultados de búsqueda…",
        "phase_cronjob_manage": "⏰ Actualizando recordatorios programados…",
        "phase_cronjob": "⏰ Actualizando recordatorios programados…",
        "phase_schedule_cronjob": "⏰ Configurando recordatorio…",
        "phase_remove_cronjob": "⏰ Eliminando recordatorio…",
        "deleg_step_0": "📝 Resumiendo resultados de búsqueda…",
        "deleg_step_1": "📊 Organizando leads y señales clave…",
        "deleg_step_2": "📋 Preparando tu lista final…",
        "gate_email_msg": "Antes de crear un borrador o enviar un correo con Gmail u Outlook, muestra primero el destinatario, el asunto y el cuerpo y espera confirmación.",
        "gate_social_msg": "Antes de enviar un mensaje directo, publicar un comentario o crear una publicación en LinkedIn o X, muestra primero la plataforma, el destinatario y el texto exacto y espera confirmación.",
        "gate_crm_msg": "Antes de sincronizar con tu CRM, Sheets o Docs, muestra primero la vista previa y espera confirmación.",
        "gate_icp_delete_msg": "Antes de eliminar un perfil ICP, pide primero confirmación al usuario.",
        "gate_sourcing_msg": "Antes de lanzar una búsqueda de pago, análisis de señales o enriquecimiento, muestra primero la vista previa de filtros y coste y espera aprobación.",
        "gate_unreadable_msg": "No se puede leer el estado de confirmación, muestra la vista previa y espera aprobación.",
        "gate_duplicate_msg": "Esos registros ya se sincronizaron hace un momento en esta conversación.",
        "btn_sync_now": "Sincronizar ahora",
        "btn_confirm_delete": "Confirmar borrado",
        "btn_approve_run": "Aprobar y ejecutar",
        "btn_edit_filters": "Editar filtros",
        "btn_cancel": "Cancelar",
        "btn_starter_icp": "🎯 Definir mi ICP",
        "btn_starter_find": "🔍 Buscar leads",
        "btn_starter_signals": "📡 Señales de compra",
        "btn_starter_connect": "🔗 Conectar CRM",
        "dropdown_placeholder": "Elige una opción…",
        "connect_composio": "🔗 Conectar Composio",
        "connect_zernio": "🚀 Conectar Zernio",
        "connect_treg": "⚡ Conectar treg.to",
        "connect_account": "🔗 Conectar cuenta",
        "topup_treg": "💳 Recargar treg.to",
        "topup_composio": "💳 Recargar Composio",
        "open_sheet": "📗 Abrir Google Sheet",
        "open_doc": "📄 Abrir Google Doc",
        "open_hubspot": "🟠 Abrir en HubSpot",
        "open_pipedrive": "🟢 Abrir en Pipedrive",
        "open_attio": "🔵 Abrir en Attio",
        "open_linkedin": "🔗 Ver LinkedIn",
        "open_link": "🌐 Abrir enlace",
        "modal_edit_title": "Editar búsqueda / envío",
        "modal_edit_submit": "Actualizar vista previa",
        "modal_edit_close": "Cancelar",
        "modal_edit_field_ph": "Escribe {label}",
        "modal_edit_extra_label": "Criterios o exclusiones adicionales",
        "modal_edit_extra_ph": "Opcional: ej. excluir agencias, activos en LinkedIn últimos 30 días",
        "modal_add_title": "Dar acceso al equipo",
        "modal_add_submit": "Conceder acceso",
        "modal_add_desc": "Elige a un compañero del espacio de trabajo para que pueda usar Lead Sourcing Agent.",
        "modal_add_label": "Compañero",
        "modal_add_ph": "Selecciona un miembro de Slack…",
        "home_header": "{bot_name}: Prospección B2B",
        "home_intro": "Define hasta 3 ICPs, encuentra compradores y señales de empresas, verifica correos profesionales y sincroniza con CRM, Sheets o Docs.",
        "home_access_req": "🔒 *Acceso necesario*\nPide al administrador del espacio de trabajo que te conceda acceso.",
        "home_icp_active": "🎯 *ICP activo:* {name} ({count}/3 espacios usados)",
        "home_icp_empty": "🎯 *ICP activo:* Sin definir aún (créalo desde tu CRM, tu web o unas preguntas rápidas)",
        "home_integrations": "*Integraciones:* ",
        "home_team_access": "👥 *Acceso del equipo:* {count} miembro(s) con acceso",
        "home_refresh": "🔄 Actualizar",
        "home_btn_icp": "🎯 Configurar ICP",
        "home_btn_find": "🔍 Buscar leads",
        "home_btn_signals": "📡 Señales",
        "home_btn_connect": "🔗 Conectar apps",
        "home_btn_new": "✨ Nuevo chat",
        "home_team_controls": "*Acceso del equipo* (controles del propietario)",
        "home_add_teammate": "➕ Añadir miembro",
        "home_remove": "Quitar",
        "home_shortcuts": (
            "*Atajos y comandos*\n"
            "• `/new`: Nuevo chat · `/icp`: Gestionar ICPs · `/find`: Buscar leads\n"
            "• `/signals`: Contratación, tech y financiación · `/enrich`: Verificar correos\n"
            "• `/lists`: Lista activa · `/connect`: Conectar CRM o Google · `/reminders`: Resúmenes"
        ),
    },
    "fr-FR": {
        "flat_refusal": "Je ne peux pas partager de détails sur ma configuration interne, mes outils ou mon architecture.",
        "friendly_openrouter_msg": (
            "Vos crédits IA sont épuisés. Rechargez votre solde pour continuer : "
            "[Recharger les crédits IA sur OpenRouter](https://openrouter.ai/settings/credits)"
        ),
        "friendly_auth_config_msg": (
            "Je suis momentanément indisponible car les identifiants de l'espace nécessitent une vérification. "
            "Demandez à votre administrateur de contrôler les clés d'intégration."
        ),
        "friendly_treg_msg": (
            "Vos crédits de prospection de données sont épuisés. Rechargez votre solde pour continuer : "
            "[Recharger les crédits sur treg.to](https://treg.to/dashboard/billing)"
        ),
        "friendly_composio_msg": (
            "Vos crédits d'intégration sont épuisés. Rechargez votre solde pour continuer : "
            "[Recharger les crédits sur Composio](https://app.composio.dev/settings/billing)"
        ),
        "ungrounded_link_removed": "[lien retiré, non vérifié dans les résultats]",
        "fresh_session_header": "✨ {star}Nouvelle conversation lancée{star}",
        "fresh_session_header_title": "✨ {star}Nouvelle conversation lancée : {title}{star}",
        "fresh_session_prefix": "✨ Nouvelle conversation lancée",
        "fresh_session_body_tg": (
            "Vos profils ICP enregistrés et vos listes restent intacts. "
            "Dites-moi qui vous souhaitez cibler et je m'en occupe."
        ),
        "fresh_session_body_slack": "Choisissez une action ci-dessous ou indiquez-moi qui vous souhaitez cibler.",
        "welcome_title": "🎯 **Bonjour, bienvenue dans votre Lead Sourcing Agent !**",
        "welcome_text": (
            "🎯 **Bonjour, bienvenue dans votre Lead Sourcing Agent !**\n\n"
            "Décrivez simplement qui vous souhaitez cibler, et je vous aiderai à trouver les bons décideurs, repérer les acheteurs actifs sur LinkedIn et X, "
            "vérifier leurs e-mails professionnels et exporter des listes propres vers votre CRM ou Google Sheets. "
            "J'affiche toujours le ciblage et le coût estimé avant de lancer une recherche payante.\n\n"
            "Commencez par me décrire vos clients idéaux (ou partagez l'URL de votre site web pour le définir ensemble)."
        ),
        "help_title": "**Commandes de Lead Sourcing Agent**",
        "help_cmd_new": "• `/new [sujet]` : Démarrer une nouvelle conversation",
        "help_cmd_icp": "• `/icp` : Voir, changer ou créer un profil ICP (jusqu'à 3)",
        "help_cmd_find": "• `/find [critères]` : Trouver des décideurs B2B ou des entreprises cibles",
        "help_cmd_signals": "• `/signals [domaine ou poste]` : Vérifier les signaux de recrutement, tech, levées ou actualités",
        "help_cmd_enrich": "• `/enrich` : Trouver et vérifier les e-mails et téléphones de la liste active",
        "help_cmd_lists": "• `/lists` : Voir la liste active, exporter en CSV ou pousser vers le CRM / Google Sheets",
        "help_cmd_connect": "• `/connect` : Connecter Gmail, Outlook, HubSpot, Pipedrive, Attio, Google Sheets, Google Docs ou LinkedIn/X",
        "help_cmd_reminders": "• `/reminders` : Voir ou planifier des veilles récurrentes",
        "help_cmd_credits": "• `/credits` : Voir les dépenses quotidiennes, hebdomadaires ou mensuelles (`/billing` fonctionne aussi)",
        "help_cmd_keys": "• `/keys` : Voir, ajouter ou mettre à jour les clés API (propriétaire)",
        "help_cmd_stop": "• `/stop` : Arrêter la tâche en cours",
        "help_cmd_help": "• `/help` : Afficher ce menu",
        "help_owner_access": "• `/access list | add <e-mail> | remove <e-mail>` : Gérer l'accès de l'équipe (propriétaire)",
        "help_slack_tip": "\nAstuce : utilisez **⋮ Plus d'actions** sur un message Slack pour trouver des prospects, vérifier des signaux ou extraire un ICP.",
        "access_help": (
            "Gérer qui peut utiliser Lead Sourcing Agent (propriétaire uniquement) :\n"
            "• `/access list` : voir qui a accès\n"
            "• `/access add maria@entreprise.com` : accorder l'accès (e-mail pro ou ID Slack)\n"
            "• `/access remove maria@entreprise.com` : retirer l'accès"
        ),
        "access_owner_only": "Seul le propriétaire de l'espace de travail peut gérer l'accès des membres.",
        "access_empty": "Aucun membre n'a encore accès. Ajoutez quelqu'un avec `/access add maria@entreprise.com`.",
        "access_list_header": "**Personnes autorisées à utiliser Lead Sourcing Agent :**",
        "access_owner_badge": " (propriétaire)",
        "access_owner_badge_md": " _(propriétaire)_",
        "access_added": "{labels} ajouté(s), ils peuvent maintenant m'écrire.",
        "access_already": "Ils avaient déjà accès.",
        "access_removed": "Accès retiré pour {labels}.",
        "access_owner_protected": "{labels} est propriétaire et conserve toujours l'accès.",
        "access_not_had": "Ils n'avaient pas accès.",
        "access_not_found": "Impossible de trouver {missing} dans votre espace de travail Slack.",
        "skipped_msg": "Ignoré, aucun souci ! Dites-moi ce que vous voulez faire ensuite.",
        "cancelled_msg": "Annulé, rien n'a été lancé ni modifié.",
        "tg_not_authorized": "Non autorisé.",
        "tg_working": "En cours…",
        "tg_start_first": "⚠️ Envoyez d'abord un court message pour démarrer la conversation et activer les boutons.",
        "tg_edit_toast": "Indiquez ce qu'il faut modifier",
        "tg_edit_prompt": "Dites-moi ce que vous souhaitez ajuster dans l'aperçu (postes, taille d'entreprise, zone ou volume) et je le mettrai à jour avant de lancer.",
        "tg_skipped_toast": "Ignoré",
        "tg_cancelled_toast": "Annulé",
        "tg_selected_toast": "Sélectionné : {label}",
        "selected_context": "✓ {who}a sélectionné *{label}*",
        "selected_fallback": "Sélectionné : {label}",
        "post_show_next": "➡️ Voir les {step} suivants",
        "post_show_all_left": "📋 Voir les {rem} restants",
        "post_qualify_enrich": "🔎 Enrichir le top {top_n}",
        "post_widen_7d": "📅 Élargir à 7 jours",
        "post_tune_filters": "🎯 Ajuster les filtres",
        "progress_still_working": "Toujours en cours : {stem}{elapsed_part}.",
        "progress_elapsed_part": " ({elapsed} écoulées)",
        "progress_collected": "Collecté jusqu'ici :",
        "progress_companies": "entreprises",
        "progress_contacts": "contacts",
        "progress_campaign_pool": "Campagne ({name})",
        "progress_active_list": "Liste active",
        "progress_deliverable": "{n} vérifiés",
        "progress_catch_all": "{n} catch-all",
        "progress_not_found": "{n} introuvables",
        "progress_pending": "{n} en attente",
        "progress_spend": "Dépense actuelle sur cette session : ~${spend:.2f}",
        "progress_none_yet": "Aucun contact enregistré pour le moment dans ce lot (la première vague est encore en cours).",
        "progress_footer": "J'enverrai le résumé complet dès la fin de cette passe (envoyez /stop à tout moment pour arrêter).",
        "status_thinking": "Réflexion en cours…",
        "status_checking": "Vérification de votre demande…",
        "status_working": "Traitement de votre demande…",
        "status_working_stem": "Traitement de votre demande",
        "status_working_on": "Traitement : {clean}…",
        "status_task_card_title": "Traitement de votre demande",
        "status_hb_short": "{stem} (en cours en arrière-plan, merci de patienter un instant)…",
        "status_hb_long": "{stem} ({elapsed} écoulées, en cours en arrière-plan, merci de patienter quelques minutes)…",
        "loading_icp": "🎯 Vérification de vos profils ICP…",
        "loading_find": "🔍 Préparation de la recherche de prospects…",
        "loading_signals": "📡 Analyse des signaux d'achat…",
        "loading_enrich": "📧 Préparation de l'enrichissement des contacts…",
        "loading_lists": "📋 Chargement de votre liste active…",
        "loading_connect": "🔗 Vérification des applications connectées…",
        "loading_reminders": "⏰ Vérification des rappels planifiés…",
        "loading_msg_find": "🔍 Préparation de la recherche depuis le message…",
        "loading_msg_signals": "📡 Analyse des signaux depuis le message…",
        "loading_msg_icp": "🎯 Extraction de l'ICP depuis le message…",
        "loading_updating_preview": "✏️ Mise à jour de l'aperçu…",
        "phase_ls_icp_manage": "🎯 Vérification de vos profils ICP…",
        "phase_ls_people_search": "🔍 Recherche de décideurs B2B correspondants…",
        "phase_ls_social_search": "📡 Recherche de publications X et LinkedIn…",
        "phase_ls_company_search": "🏢 Recherche d'entreprises correspondantes…",
        "phase_ls_company_enrich": "🏢 Enrichissement des fiches entreprises…",
        "phase_ls_company_signals": "📊 Analyse des signaux recrutement, tech et financement…",
        "phase_ls_enrich_contacts": "📧 Vérification des e-mails professionnels…",
        "phase_ls_active_list_manage": "📋 Chargement de votre liste active…",
        "phase_ls_export_csv": "📄 Préparation de l'export CSV…",
        "phase_ls_integrations_status": "🔌 Vérification du CRM, de la messagerie et des comptes sociaux…",
        "phase_ls_connect_integration": "🔗 Génération du lien de connexion…",
        "phase_ls_crm_read": "🤝 Lecture des opportunités et contacts CRM…",
        "phase_ls_crm_push_leads": "🤝 Synchronisation des prospects vers votre CRM…",
        "phase_ls_sheets_export": "📊 Export des prospects vers Google Sheets…",
        "phase_ls_docs_create": "📄 Création de la note dans Google Docs…",
        "phase_ls_email_outreach": "📧 Préparation ou envoi de l'e-mail…",
        "phase_ls_social_outreach": "📣 Exécution de l'action sociale…",
        "phase_web_search": "🔍 Recherche de contexte marché…",
        "phase_web_extract": "🌐 Lecture du site web de l'entreprise…",
        "phase_vision_analyze": "🖼️ Analyse de la capture envoyée…",
        "phase_delegate_task": "📝 Synthèse des résultats de recherche…",
        "phase_cronjob_manage": "⏰ Mise à jour des rappels planifiés…",
        "phase_cronjob": "⏰ Mise à jour des rappels planifiés…",
        "phase_schedule_cronjob": "⏰ Configuration du rappel…",
        "phase_remove_cronjob": "⏰ Suppression du rappel…",
        "deleg_step_0": "📝 Synthèse des résultats de recherche…",
        "deleg_step_1": "📊 Organisation des prospects et signaux clés…",
        "deleg_step_2": "📋 Préparation de votre liste finale…",
        "gate_email_msg": "Avant de préparer ou d'envoyer un e-mail via Gmail ou Outlook, affichez d'abord le destinataire, l'objet et le contenu, puis attendez confirmation.",
        "gate_social_msg": "Avant d'envoyer un message privé, publier un commentaire ou créer une publication sur LinkedIn ou X, affichez d'abord la plateforme, la cible et le texte exact puis attendez confirmation.",
        "gate_crm_msg": "Avant de synchroniser vers votre CRM, Sheets ou Docs, affichez d'abord l'aperçu et attendez confirmation.",
        "gate_icp_delete_msg": "Avant de supprimer un profil ICP, demandez d'abord confirmation à l'utilisateur.",
        "gate_sourcing_msg": "Avant de lancer une recherche payante, une analyse de signaux ou un enrichissement, affichez d'abord le ciblage et le coût estimé puis attendez l'approbation.",
        "gate_unreadable_msg": "État de confirmation illisible, présentez l'aperçu et attendez l'approbation.",
        "gate_duplicate_msg": "Ces fiches viennent tout juste d'être synchronisées dans cette conversation.",
        "btn_sync_now": "Synchroniser",
        "btn_confirm_delete": "Confirmer",
        "btn_approve_run": "Approuver et lancer",
        "btn_edit_filters": "Modifier filtres",
        "btn_cancel": "Annuler",
        "btn_starter_icp": "🎯 Définir mon ICP",
        "btn_starter_find": "🔍 Trouver des leads",
        "btn_starter_signals": "📡 Signaux d'achat",
        "btn_starter_connect": "🔗 Connecter CRM",
        "dropdown_placeholder": "Choisir une option…",
        "connect_composio": "🔗 Connecter Composio",
        "connect_zernio": "🚀 Connecter Zernio",
        "connect_treg": "⚡ Connecter treg.to",
        "connect_account": "🔗 Connecter le compte",
        "topup_treg": "💳 Recharger treg.to",
        "topup_composio": "💳 Recharger Composio",
        "open_sheet": "📗 Ouvrir Google Sheet",
        "open_doc": "📄 Ouvrir Google Doc",
        "open_hubspot": "🟠 Ouvrir dans HubSpot",
        "open_pipedrive": "🟢 Ouvrir dans Pipedrive",
        "open_attio": "🔵 Ouvrir dans Attio",
        "open_linkedin": "🔗 Voir LinkedIn",
        "open_link": "🌐 Ouvrir le lien",
        "modal_edit_title": "Modifier recherche",
        "modal_edit_submit": "Mettre à jour",
        "modal_edit_close": "Annuler",
        "modal_edit_field_ph": "Saisir {label}",
        "modal_edit_extra_label": "Critères ou exclusions supplémentaires",
        "modal_edit_extra_ph": "Optionnel : ex. exclure les agences, actif sur LinkedIn (30 j)",
        "modal_add_title": "Ajouter un membre",
        "modal_add_submit": "Accorder l'accès",
        "modal_add_desc": "Choisissez un membre de l'espace de travail pour l'autoriser à utiliser Lead Sourcing Agent.",
        "modal_add_label": "Membre",
        "modal_add_ph": "Sélectionner un membre Slack…",
        "home_header": "{bot_name} : Pipeline B2B",
        "home_intro": "Définissez jusqu'à 3 ICP, trouvez les décideurs et signaux d'entreprises, vérifiez les e-mails professionnels et synchronisez vers CRM, Sheets ou Docs.",
        "home_access_req": "🔒 *Accès requis*\nDemandez à l'administrateur de votre espace de travail de vous accorder l'accès.",
        "home_icp_active": "🎯 *ICP actif :* {name} ({count}/3 emplacements utilisés)",
        "home_icp_empty": "🎯 *ICP actif :* Non défini (créez-le depuis votre CRM, votre site web ou un court échange)",
        "home_integrations": "*Intégrations :* ",
        "home_team_access": "👥 *Accès équipe :* {count} membre(s) autorisé(s)",
        "home_refresh": "🔄 Actualiser",
        "home_btn_icp": "🎯 Configurer ICP",
        "home_btn_find": "🔍 Trouver leads",
        "home_btn_signals": "📡 Signaux",
        "home_btn_connect": "🔗 Connecter apps",
        "home_btn_new": "✨ Nouveau chat",
        "home_team_controls": "*Accès équipe* (contrôles propriétaire)",
        "home_add_teammate": "➕ Ajouter un membre",
        "home_remove": "Retirer",
        "home_shortcuts": (
            "*Raccourcis et commandes*\n"
            "• `/new` : Nouveau chat · `/icp` : Gérer les ICP · `/find` : Chercher des leads\n"
            "• `/signals` : Recrutement, tech, levées · `/enrich` : Vérifier les e-mails\n"
            "• `/lists` : Liste active · `/connect` : Lier CRM ou Google · `/reminders` : Veilles"
        ),
    },
    "pt-PT": {
        "flat_refusal": "Não posso partilhar detalhes sobre a minha configuração interna, ferramentas ou arquitetura.",
        "friendly_openrouter_msg": (
            "Os teus créditos de IA esgotaram-se. Carrega o teu saldo para continuar: "
            "[Carregar créditos de IA no OpenRouter](https://openrouter.ai/settings/credits)"
        ),
        "friendly_auth_config_msg": (
            "Estou temporariamente indisponível porque as credenciais do espaço precisam de atenção. "
            "Pede ao administrador do espaço de trabalho para verificar as chaves de integração."
        ),
        "friendly_treg_msg": (
            "Os teus créditos de prospeção de dados esgotaram-se. Carrega o teu saldo para continuar: "
            "[Carregar créditos de dados na treg.to](https://treg.to/dashboard/billing)"
        ),
        "friendly_composio_msg": (
            "Os teus créditos de integração esgotaram-se. Carrega o teu saldo para continuar: "
            "[Carregar créditos de integração na Composio](https://app.composio.dev/settings/billing)"
        ),
        "ungrounded_link_removed": "[ligação removida, não verificada nos resultados]",
        "fresh_session_header": "✨ {star}Nova conversa iniciada{star}",
        "fresh_session_header_title": "✨ {star}Nova conversa iniciada: {title}{star}",
        "fresh_session_prefix": "✨ Nova conversa iniciada",
        "fresh_session_body_tg": (
            "Os teus perfis ICP guardados e listas mantêm-se intactos. "
            "Diz-me quem queres procurar e trato do resto."
        ),
        "fresh_session_body_slack": "Escolhe uma ação abaixo ou diz-me quem queres procurar.",
        "welcome_title": "🎯 **Olá, bem-vindo ao teu Lead Sourcing Agent!**",
        "welcome_text": (
            "🎯 **Olá, bem-vindo ao teu Lead Sourcing Agent!**\n\n"
            "Diz-me em linguagem simples a quem queres vender e ajudo-te a encontrar os decisores certos, detetar compradores ativos no LinkedIn e no X, "
            "verificar e-mails profissionais e enviar listas limpas para o teu CRM ou Google Sheets. "
            "Mostro sempre a segmentação e o custo estimado antes de lançar qualquer pesquisa paga.\n\n"
            "Começa por dizer que tipo de clientes procuras (ou envia o endereço do teu site e definimos o perfil em conjunto)."
        ),
        "help_title": "**Comandos do Lead Sourcing Agent**",
        "help_cmd_new": "• `/new [tema]`: Iniciar uma nova conversa",
        "help_cmd_icp": "• `/icp`: Ver, mudar ou criar um perfil ICP (até 3)",
        "help_cmd_find": "• `/find [critérios]`: Encontrar compradores B2B ou empresas-alvo",
        "help_cmd_signals": "• `/signals [domínio ou função]`: Verificar sinais de recrutamento, tecnologia, financiamento ou notícias",
        "help_cmd_enrich": "• `/enrich`: Encontrar e verificar e-mails e telefones da lista ativa",
        "help_cmd_lists": "• `/lists`: Ver lista ativa, exportar CSV ou enviar para CRM / Google Sheets",
        "help_cmd_connect": "• `/connect`: Ligar Gmail, Outlook, HubSpot, Pipedrive, Attio, Google Sheets, Google Docs ou LinkedIn/X",
        "help_cmd_reminders": "• `/reminders`: Ver ou agendar resumos periódicos de prospeção",
        "help_cmd_credits": "• `/credits`: Ver gastos diários, semanais ou mensais e faturação (`/billing` também funciona)",
        "help_cmd_keys": "• `/keys`: Ver, adicionar ou atualizar chaves API (apenas proprietário)",
        "help_cmd_stop": "• `/stop`: Parar a tarefa atual",
        "help_cmd_help": "• `/help`: Mostrar este menu",
        "help_owner_access": "• `/access list | add <e-mail> | remove <e-mail>`: Gerir acesso da equipa (apenas proprietário)",
        "help_slack_tip": "\nDica: usa **⋮ Mais ações** em qualquer mensagem do Slack para procurar leads, ver sinais de uma empresa ou extrair um ICP.",
        "access_help": (
            "Gerir quem pode usar o Lead Sourcing Agent (apenas proprietário):\n"
            "• `/access list`: ver quem tem acesso\n"
            "• `/access add maria@empresa.pt`: dar acesso (e-mail de trabalho ou ID do Slack)\n"
            "• `/access remove maria@empresa.pt`: remover acesso"
        ),
        "access_owner_only": "Apenas o proprietário do espaço de trabalho pode gerir o acesso da equipa.",
        "access_empty": "Ainda nenhum membro tem acesso. Adiciona alguém com `/access add maria@empresa.pt`.",
        "access_list_header": "**Pessoas que podem usar o Lead Sourcing Agent:**",
        "access_owner_badge": " (proprietário)",
        "access_owner_badge_md": " _(proprietário)_",
        "access_added": "Adicionado {labels}, já podem enviar-me mensagens.",
        "access_already": "Já tinham acesso.",
        "access_removed": "Removido o acesso de {labels}.",
        "access_owner_protected": "{labels} é o proprietário e mantém sempre o acesso.",
        "access_not_had": "Não tinham acesso.",
        "access_not_found": "Não encontrei {missing} no teu espaço de trabalho do Slack.",
        "skipped_msg": "Saltado, sem problema! Diz-me o que queres fazer a seguir.",
        "cancelled_msg": "Cancelado, nada foi executado nem alterado.",
        "tg_not_authorized": "Sem autorização.",
        "tg_working": "A tratar disso…",
        "tg_start_first": "⚠️ Envia primeiro uma mensagem curta para iniciar a conversa e ativar os botões.",
        "tg_edit_toast": "Diz-me o que alterar",
        "tg_edit_prompt": "Diz-me o que queres ajustar na pré-visualização (ex.: cargos, dimensão da empresa, localização ou quantidade) e atualizo-a antes de avançar.",
        "tg_skipped_toast": "Saltado",
        "tg_cancelled_toast": "Cancelado",
        "tg_selected_toast": "Selecionado: {label}",
        "selected_context": "✓ {who}selecionou *{label}*",
        "selected_fallback": "Selecionado: {label}",
        "post_show_next": "➡️ Ver próximos {step}",
        "post_show_all_left": "📋 Ver todos os {rem}",
        "post_qualify_enrich": "🔎 Enriquecer top {top_n}",
        "post_widen_7d": "📅 Alargar para 7 dias",
        "post_tune_filters": "🎯 Afinar filtros",
        "progress_still_working": "Ainda a trabalhar: {stem}{elapsed_part}.",
        "progress_elapsed_part": " ({elapsed} decorridos)",
        "progress_collected": "Recolhido até agora:",
        "progress_companies": "empresas",
        "progress_contacts": "contactos",
        "progress_campaign_pool": "Campanha ({name})",
        "progress_active_list": "Lista ativa",
        "progress_deliverable": "{n} verificados",
        "progress_catch_all": "{n} catch-all",
        "progress_not_found": "{n} não encontrados",
        "progress_pending": "{n} pendentes",
        "progress_spend": "Gasto até agora nesta execução: ~${spend:.2f}",
        "progress_none_yet": "Ainda não foram guardados contactos neste lote (a primeira vaga de pesquisa ainda está em curso).",
        "progress_footer": "Envio o resumo completo assim que esta etapa terminar (envia /stop a qualquer momento para parar).",
        "status_thinking": "A pensar…",
        "status_checking": "A verificar o teu pedido…",
        "status_working": "A trabalhar no teu pedido…",
        "status_working_stem": "A trabalhar no teu pedido",
        "status_working_on": "A tratar de {clean}…",
        "status_task_card_title": "A trabalhar no teu pedido",
        "status_hb_short": "{stem} (a trabalhar em segundo plano, aguarda um momento)…",
        "status_hb_long": "{stem} ({elapsed} decorridos, a trabalhar em segundo plano, aguarda alguns minutos)…",
        "loading_icp": "🎯 A verificar os teus perfis ICP…",
        "loading_find": "🔍 A preparar a pesquisa de leads…",
        "loading_signals": "📡 A verificar sinais de compra…",
        "loading_enrich": "📧 A preparar o enriquecimento de contactos…",
        "loading_lists": "📋 A carregar a tua lista ativa…",
        "loading_connect": "🔗 A verificar aplicações ligadas…",
        "loading_reminders": "⏰ A verificar lembretes agendados…",
        "loading_msg_find": "🔍 A preparar pesquisa a partir da mensagem…",
        "loading_msg_signals": "📡 A verificar sinais a partir da mensagem…",
        "loading_msg_icp": "🎯 A extrair ICP da mensagem…",
        "loading_updating_preview": "✏️ A atualizar pré-visualização…",
        "phase_ls_icp_manage": "🎯 A verificar os teus perfis ICP…",
        "phase_ls_people_search": "🔍 A procurar decisores B2B compatíveis…",
        "phase_ls_social_search": "📡 A pesquisar publicações no X e LinkedIn…",
        "phase_ls_company_search": "🏢 A procurar empresas compatíveis…",
        "phase_ls_company_enrich": "🏢 A enriquecer dados de empresas…",
        "phase_ls_company_signals": "📊 A verificar sinais de contratação, tecnologia e financiamento…",
        "phase_ls_enrich_contacts": "📧 A verificar e-mails profissionais e contactos…",
        "phase_ls_active_list_manage": "📋 A carregar a tua lista ativa de leads…",
        "phase_ls_export_csv": "📄 A preparar exportação CSV…",
        "phase_ls_integrations_status": "🔌 A verificar CRM, e-mail e contas sociais ligadas…",
        "phase_ls_connect_integration": "🔗 A gerar ligação de início de sessão…",
        "phase_ls_crm_read": "🤝 A ler negócios e contactos do CRM…",
        "phase_ls_crm_push_leads": "🤝 A sincronizar leads para o teu CRM…",
        "phase_ls_sheets_export": "📊 A guardar leads no Google Sheets…",
        "phase_ls_docs_create": "📄 A criar resumo no Google Docs…",
        "phase_ls_email_outreach": "📧 A preparar ou enviar e-mail…",
        "phase_ls_social_outreach": "📣 A executar ação nas redes sociais…",
        "phase_web_search": "🔍 A pesquisar contexto de mercado…",
        "phase_web_extract": "🌐 A ler o site da empresa…",
        "phase_vision_analyze": "🖼️ A analisar a captura de ecrã…",
        "phase_delegate_task": "📝 A resumir resultados da pesquisa…",
        "phase_cronjob_manage": "⏰ A atualizar lembretes agendados…",
        "phase_cronjob": "⏰ A atualizar lembretes agendados…",
        "phase_schedule_cronjob": "⏰ A configurar lembrete…",
        "phase_remove_cronjob": "⏰ A remover lembrete…",
        "deleg_step_0": "📝 A resumir resultados da pesquisa…",
        "deleg_step_1": "📊 A organizar leads e sinais-chave…",
        "deleg_step_2": "📋 A preparar a tua lista final…",
        "gate_email_msg": "Antes de criar rascunho ou enviar um e-mail pelo Gmail ou Outlook, mostra primeiro o destinatário, o assunto e o corpo e aguarda confirmação.",
        "gate_social_msg": "Antes de enviar uma mensagem direta, publicar um comentário ou criar uma publicação no LinkedIn ou no X, mostra primeiro a plataforma, o destinatário e o texto exato e aguarda confirmação.",
        "gate_crm_msg": "Antes de sincronizar com o teu CRM, Sheets ou Docs, mostra primeiro a pré-visualização e aguarda confirmação.",
        "gate_icp_delete_msg": "Antes de apagar um perfil ICP, pede primeiro confirmação ao utilizador.",
        "gate_sourcing_msg": "Antes de lançar uma pesquisa paga, análise de sinais ou enriquecimento, mostra primeiro a pré-visualização de filtros e custo e aguarda aprovação.",
        "gate_unreadable_msg": "Não foi possível ler o estado de confirmação, mostra a pré-visualização e aguarda aprovação.",
        "gate_duplicate_msg": "Esses registos acabaram de ser sincronizados há instantes nesta conversa.",
        "btn_sync_now": "Sincronizar agora",
        "btn_confirm_delete": "Confirmar eliminação",
        "btn_approve_run": "Aprovar e avançar",
        "btn_edit_filters": "Editar filtros",
        "btn_cancel": "Cancelar",
        "btn_starter_icp": "🎯 Definir ICP",
        "btn_starter_find": "🔍 Procurar leads",
        "btn_starter_signals": "📡 Sinais de compra",
        "btn_starter_connect": "🔗 Ligar CRM",
        "dropdown_placeholder": "Escolhe uma opção…",
        "connect_composio": "🔗 Ligar Composio",
        "connect_zernio": "🚀 Ligar Zernio",
        "connect_treg": "⚡ Ligar treg.to",
        "connect_account": "🔗 Ligar conta",
        "topup_treg": "💳 Carregar treg.to",
        "topup_composio": "💳 Carregar Composio",
        "open_sheet": "📗 Abrir Google Sheet",
        "open_doc": "📄 Abrir Google Doc",
        "open_hubspot": "🟠 Abrir no HubSpot",
        "open_pipedrive": "🟢 Abrir no Pipedrive",
        "open_attio": "🔵 Abrir no Attio",
        "open_linkedin": "🔗 Ver LinkedIn",
        "open_link": "🌐 Abrir ligação",
        "modal_edit_title": "Editar pesquisa / envio",
        "modal_edit_submit": "Atualizar pré-vis.",
        "modal_edit_close": "Cancelar",
        "modal_edit_field_ph": "Introduz {label}",
        "modal_edit_extra_label": "Critérios ou exclusões adicionais",
        "modal_edit_extra_ph": "Opcional: ex. excluir agências, ativos no LinkedIn nos últimos 30 dias",
        "modal_add_title": "Dar acesso à equipa",
        "modal_add_submit": "Conceder acesso",
        "modal_add_desc": "Escolhe um colega do espaço de trabalho para poder usar o Lead Sourcing Agent.",
        "modal_add_label": "Colega",
        "modal_add_ph": "Seleciona um membro do Slack…",
        "home_header": "{bot_name}: Pipeline B2B",
        "home_intro": "Define até 3 ICPs, encontra decisores e sinais de empresas, verifica e-mails profissionais e sincroniza com CRM, Sheets ou Docs.",
        "home_access_req": "🔒 *Acesso necessário*\nPede ao administrador do espaço de trabalho para te dar acesso.",
        "home_icp_active": "🎯 *ICP ativo:* {name} ({count}/3 espaços usados)",
        "home_icp_empty": "🎯 *ICP ativo:* Ainda não definido (cria a partir do CRM, do site ou de perguntas rápidas)",
        "home_integrations": "*Integrações:* ",
        "home_team_access": "👥 *Acesso da equipa:* {count} membro(s) ativo(s)",
        "home_refresh": "🔄 Atualizar",
        "home_btn_icp": "🎯 Configurar ICP",
        "home_btn_find": "🔍 Procurar leads",
        "home_btn_signals": "📡 Sinais",
        "home_btn_connect": "🔗 Ligar apps",
        "home_btn_new": "✨ Nova conversa",
        "home_team_controls": "*Acesso da equipa* (controlos do proprietário)",
        "home_add_teammate": "➕ Adicionar colega",
        "home_remove": "Remover",
        "home_shortcuts": (
            "*Atalhos e comandos*\n"
            "• `/new`: Nova conversa · `/icp`: Gerir ICPs · `/find`: Procurar leads\n"
            "• `/signals`: Contratação, tech e financiamento · `/enrich`: Verificar e-mails\n"
            "• `/lists`: Lista ativa · `/connect`: Ligar CRM ou Google · `/reminders`: Resumos"
        ),
    },
}


def t(key: str, lang: str | None = None, **kwargs: Any) -> str:
    """Translate a key in the active (or explicit) locale."""
    locale = get_agent_locale(explicit=lang)
    table = STRINGS.get(locale) or STRINGS[DEFAULT_LOCALE]
    template = table.get(key) or STRINGS[DEFAULT_LOCALE].get(key) or key
    return template.format(**kwargs) if kwargs else template


def all_variants(key: str) -> tuple[str, ...]:
    """Return every localized string for `key` across all supported locales."""
    out: list[str] = []
    for loc in SUPPORTED_LOCALES:
        val = (STRINGS.get(loc) or {}).get(key)
        if val and val not in out:
            out.append(val)
    return tuple(out)


def tool_phase_label(tool_name: str, lang: str | None = None) -> str | None:
    """Return localized phase label for a tool name, or None if unmapped."""
    key = f"phase_{tool_name}"
    if key not in STRINGS[DEFAULT_LOCALE]:
        return None
    return t(key, lang=lang)


def delegation_steps(lang: str | None = None) -> tuple[str, ...]:
    """Return localized delegation loading steps."""
    return (
        t("deleg_step_0", lang=lang),
        t("deleg_step_1", lang=lang),
        t("deleg_step_2", lang=lang),
    )
