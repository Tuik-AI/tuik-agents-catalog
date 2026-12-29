"""Lightweight 4-locale i18n helper (en-US, es-ES, fr-FR, pt-PT) for recruiter-guard."""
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
            "Your sourcing credits ran out. Please top up your balance to continue: "
            "[Top up data credits on treg.to](https://treg.to/dashboard/billing)"
        ),
        "friendly_composio_msg": (
            "Your integration credits ran out. Please top up your balance to continue: "
            "[Top up integration credits on Composio](https://app.composio.dev/settings/billing)"
        ),
        "ungrounded_link_removed": "[link removed: not verified in CV or search results]",
        "fresh_session_header": "✨ {star}Fresh conversation started{star}",
        "fresh_session_header_title": "✨ {star}Fresh conversation started: {title}{star}",
        "fresh_session_body_tg": (
            "Your saved open roles and Talent Pool are intact. "
            "Drop a Job Description or CV, or tell me who you're hiring for."
        ),
        "fresh_session_body_slack": "Pick an action below or drop a Job Description / CV to get started.",
        "welcome_title": "🎯 **Hey, welcome to your Recruiter Agent!**",
        "welcome_text": (
            "🎯 **Hey, welcome to your Recruiter Agent!**\n\n"
            "Hiring takes enough time without fighting spreadsheets and search filters. "
            "Drop any job description or pile of CVs right here (PDF, Word, CSV, or Google Docs), "
            "or connect Gmail and Outlook so I can pull incoming resumes for you. "
            "I'll match the strongest candidates to the right open roles, source profiles on LinkedIn, "
            "and help you put together clean shortlists.\n\n"
            "Just send over a job description or a CV to get going, or tell me who you're hiring for."
        ),
        "help_title": "**Recruiter Agent Commands**",
        "help_cmd_new": "• `/new [topic]`: Start a fresh conversation",
        "help_cmd_roles": "• `/roles`: View, switch, or add Open Roles (Job Descriptions)",
        "help_cmd_inbox": "• `/inbox`: Pull & match new candidate CVs from Gmail or Outlook",
        "help_cmd_source": "• `/source [role]`: Search LinkedIn profiles matching a Job Description",
        "help_cmd_match": "• `/match`: Match CVs against open roles (in either direction)",
        "help_cmd_pool": "• `/pool`: View your saved Talent Pool & active shortlist",
        "help_cmd_enrich": "• `/enrich`: Find and verify candidate emails or phone numbers",
        "help_cmd_connect": "• `/connect`: 1-click sign-in for Gmail, Outlook, Google Sheets, Docs & Drive",
        "help_cmd_reminders": "• `/reminders`: Schedule daily inbox CV scans or passive talent digests",
        "help_cmd_credits": "• `/credits`: Check daily, weekly, or monthly AI usage (`/billing` also works)",
        "help_cmd_keys": "• `/keys`: View, add, or update your provider API keys",
        "help_cmd_stop": "• `/stop`: Stop the current task",
        "help_cmd_help": "• `/help`: Show this menu",
        "help_owner_access": "• `/access list | add <email> | remove <email>`: Manage teammate access (owner only)",
        "help_slack_tip": "\nTip: Use **⋮ More actions** on any Slack message to extract a Job Description, match a CV, or source on LinkedIn.",
        "access_help": (
            "Manage who can use Recruiter Agent (owner only):\n"
            "• `/access list`: see who has access\n"
            "• `/access add maria@company.com`: grant access (work email or Slack ID)\n"
            "• `/access remove maria@company.com`: revoke access"
        ),
        "access_owner_only": "Only the workspace owner can manage teammate access.",
        "access_empty": "No workspace members have access yet. Add someone with `/access add maria@company.com`.",
        "access_list_header": "**People who can use Recruiter Agent:**",
        "access_owner_badge": " (owner)",
        "access_owner_badge_md": " _(owner)_",
        "access_added": "Added {labels}, they can message me now.",
        "access_already": "They already had access.",
        "access_removed": "Removed {labels}.",
        "access_owner_protected": "{labels} is the owner and always keeps access.",
        "access_not_had": "They didn't have access.",
        "access_not_found": "I couldn't find {missing} in your Slack workspace.",
        "skipped_msg": "Skipped, no problem! Let me know what you'd like to do next.",
        "cancelled_msg": "Cancelled, nothing was run or sent.",
        "tg_not_authorized": "Not authorized.",
        "tg_working": "Working on it…",
        "tg_start_first": "⚠️ Please send a quick message first to start the conversation, then buttons will be active.",
        "tg_edit_toast": "Tell me what to change",
        "tg_edit_prompt": "Tell me what you'd like to adjust (role, location, skills, email text, or count) and I'll refresh the preview.",
        "tg_skipped_toast": "Skipped",
        "tg_cancelled_toast": "Cancelled",
        "tg_selected_toast": "Selected: {label}",
        "selected_context": "✓ {who}selected *{label}*",
        "selected_fallback": "Selected {label}",
        "post_search_linkedin": "🔍 Search LinkedIn",
        "post_pull_inbox_cvs": "📥 Pull Inbox CVs",
        "post_match_pool": "🎯 Match Talent Pool",
        "post_show_next": "➡️ Show next {step}",
        "post_enrich_top": "🔎 Enrich top {top_n} emails",
        "post_hm_brief": "📄 Hiring Manager Brief",
        "post_draft_outreach": "✉️ Draft Outreach",
        "status_checking": "⏳ Checking your request…",
        "status_working": "⏳ Working on your request…",
        "status_working_stem": "⏳ Working on your request",
        "status_working_on": "⚙️ Working on {clean}…",
        "status_task_card_title": "Working on your request",
        "status_hb_short": "{stem} (working in the background, please wait a moment)…",
        "status_hb_long": "{stem} ({elapsed} elapsed, working in the background, please wait a few minutes)…",
        "progress_still_working": "Still working: {stem}{elapsed_part}.",
        "progress_elapsed_part": " ({elapsed} elapsed)",
        "progress_collected": "Progress so far:",
        "progress_candidates": "candidates",
        "progress_active_shortlist": "Active shortlist",
        "progress_deliverable": "{n} verified deliverable",
        "progress_catch_all": "{n} catch-all",
        "progress_not_found": "{n} not found",
        "progress_pending": "{n} still pending",
        "progress_spend": "Spend so far this run: ~${spend:.2f}",
        "progress_none_yet": "No candidates have been saved yet for this batch (first search or parsing pass is still in flight).",
        "progress_footer": "I'll send the full summary as soon as this pass finishes (send /stop anytime to halt early).",
        "loading_roles": "📋 Checking your open roles…",
        "loading_source": "🔍 Preparing LinkedIn search…",
        "loading_inbox": "📧 Scanning inbox for CVs…",
        "loading_match": "🎯 Matching candidates to roles…",
        "loading_pool": "👥 Loading Talent Pool…",
        "loading_enrich": "🔎 Preparing contact enrichment…",
        "loading_connect": "🔗 Checking connected apps…",
        "loading_reminders": "⏰ Checking reminders…",
        "loading_msg_jd": "📄 Extracting Job Description from message…",
        "loading_msg_cv": "🎯 Matching candidate from message…",
        "loading_msg_source": "🔍 Preparing LinkedIn search from message…",
        "loading_updating_preview": "📝 Updating preview…",
        "phase_rc_role_manage": "📋 Checking your open roles…",
        "phase_rc_ingest_document": "📄 Reading and parsing document…",
        "phase_rc_email_pull_cvs": "📧 Scanning inbox for candidate CVs…",
        "phase_rc_match_candidates": "🎯 Scoring candidates against role scorecard…",
        "phase_rc_linkedin_search": "🔍 Searching LinkedIn profiles…",
        "phase_rc_enrich_candidates": "🔎 Verifying candidate emails and contacts…",
        "phase_rc_shortlist_manage": "👥 Loading your candidate shortlist…",
        "phase_rc_export_shortlist": "📊 Preparing shortlist export…",
        "phase_rc_email_outreach": "✉️ Preparing candidate email…",
        "phase_rc_integrations_status": "🔗 Checking connected Email & Google apps…",
        "phase_rc_connect_integration": "🔗 Generating 1-click sign-in link…",
        "phase_web_search": "🌐 Researching role market context…",
        "phase_web_extract": "📄 Reading job posting page…",
        "phase_vision_analyze": "🖼️ Reading uploaded CV/JD image…",
        "phase_delegate_task": "🤝 Reviewing candidate profiles…",
        "phase_cronjob_manage": "⏰ Updating scheduled alerts…",
        "phase_cronjob": "⏰ Updating scheduled alerts…",
        "phase_schedule_cronjob": "⏰ Setting up recruiting digest…",
        "phase_remove_cronjob": "⚙️ Removing reminder…",
        "deleg_step_0": "🤝 Reviewing candidate profiles…",
        "deleg_step_1": "📊 Comparing strengths and gaps…",
        "deleg_step_2": "📝 Preparing your ranked shortlist…",
        "gate_email_send_msg": "Before sending this email, show the recipient, subject, and message preview first and wait for confirmation.",
        "gate_email_draft_msg": "Before creating this email draft, show the recipient, subject, and message preview first and wait for confirmation.",
        "gate_export_msg": "Before writing to Google Sheets or Google Docs, show the destination and candidate count preview first and wait for confirmation.",
        "gate_role_delete_msg": "Before deleting an open role, ask the recruiter to confirm first.",
        "gate_sourcing_msg": "Before running a paid LinkedIn search or contact enrichment, show the role, filters, count, and estimated cost preview first and wait for approval.",
        "gate_unreadable_msg": "Confirmation state is unreadable, present the preview card and wait for approval.",
        "gate_duplicate_msg": "That exact email or export was just completed moments ago in this conversation.",
        "btn_approve_send": "Approve & Send",
        "btn_confirm_delete": "Confirm Delete",
        "btn_approve_run": "Approve & Run",
        "btn_edit_details": "Edit Details",
        "btn_cancel": "Cancel",
        "btn_starter_jd": "📄 Add Job Description",
        "btn_starter_inbox": "📥 Pull CVs from Email",
        "btn_starter_linkedin": "🔍 Search LinkedIn",
        "btn_starter_connect": "🔗 Connect Apps",
        "dropdown_placeholder_role": "Pick an open role…",
        "dropdown_placeholder_opt": "Pick an option…",
        "connect_composio": "🔗 Connect Composio",
        "connect_account": "🔗 Connect Account",
        "topup_composio": "💳 Top Up Composio",
        "open_link": "🌐 Open Link",
        "modal_edit_title": "Edit Preview",
        "modal_edit_submit": "Update Preview",
        "modal_edit_close": "Cancel",
        "modal_edit_field_ph": "Enter {label}",
        "modal_edit_extra_label": "Additional tweaks or exclusions",
        "modal_edit_extra_ph": "e.g. must speak French, remote Europe only, exclude agencies",
        "modal_add_title": "Add Teammate Access",
        "modal_add_submit": "Grant Access",
        "modal_add_desc": "Pick a workspace recruiter or hiring manager to grant access to Recruiter Agent.",
        "modal_add_label": "Teammate",
        "modal_add_ph": "Select a Slack teammate…",
        "home_header": "{bot_name} · Recruiting Hub",
        "home_intro": (
            "Hey! Drop any job description or pile of CVs right here (PDF, Word, CSV, or Google Docs), "
            "pull resumes from Gmail or Outlook, or ask me to find matching candidates on LinkedIn."
        ),
        "home_access_req": "🔒 *Access required*\nAsk your workspace admin to grant you access.",
        "home_role_active": "📋 *Active Role:* {title} ({count} open role(s))",
        "home_role_empty": "📋 *Active Role:* None yet (upload or paste a Job Description to begin)",
        "home_pool": "👥 *Talent Pool:* {count} candidate(s) saved",
        "home_connected_apps": "*Connected Apps:* ",
        "home_team_access": "🔑 *Team Access:* {count} member(s)",
        "home_refresh": "🔄 Refresh",
        "home_btn_roles": "📋 Open Roles",
        "home_btn_inbox": "📥 Pull Inbox CVs",
        "home_btn_source": "🔍 Source LinkedIn",
        "home_btn_connect": "🔗 Connect Apps",
        "home_btn_new": "✨ New Chat",
        "home_team_controls": "*Team access* (owner controls){detail}",
        "home_add_teammate": "➕ Add Teammate",
        "home_remove": "Remove",
        "home_shortcuts": (
            "*Recruiter Shortcuts*\n"
            "• `/roles`: Open roles & JDs · `/inbox`: Pull CVs from Gmail/Outlook · `/source`: Search LinkedIn\n"
            "• `/match`: Score CVs against jobs · `/pool`: Saved Talent Pool · `/enrich`: Verify emails\n"
            "• `/connect`: Link Email/Google · `/reminders`: Auto CV scans · `/credits`: Usage · `/keys`: API keys"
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
            "Te has quedado sin créditos de búsqueda de candidatos. Recarga tu saldo para continuar: "
            "[Recargar créditos de datos en treg.to](https://treg.to/dashboard/billing)"
        ),
        "friendly_composio_msg": (
            "Te has quedado sin créditos de integración. Recarga tu saldo para continuar: "
            "[Recargar créditos de integración en Composio](https://app.composio.dev/settings/billing)"
        ),
        "ungrounded_link_removed": "[enlace eliminado: no verificado en el CV ni en los resultados]",
        "fresh_session_header": "✨ {star}Nueva conversación iniciada{star}",
        "fresh_session_header_title": "✨ {star}Nueva conversación iniciada: {title}{star}",
        "fresh_session_body_tg": (
            "Tus vacantes abiertas y tu bolsa de talento siguen intactas. "
            "Envíame una descripción de puesto o un CV, o dime qué perfil buscas."
        ),
        "fresh_session_body_slack": "Elige una acción abajo o envía una descripción de puesto o un CV para empezar.",
        "welcome_title": "🎯 **¡Hola, bienvenido a tu Recruiter Agent!**",
        "welcome_text": (
            "🎯 **¡Hola, bienvenido a tu Recruiter Agent!**\n\n"
            "Seleccionar talento ya lleva bastante tiempo sin tener que pelear con hojas de cálculo y filtros. "
            "Sube aquí cualquier descripción de puesto o carpeta de CVs (PDF, Word, CSV o Google Docs), "
            "o conecta Gmail y Outlook para que recopile los currículums entrantes por ti. "
            "Evaluaré qué candidatos encajan mejor con cada vacante, buscaré perfiles en LinkedIn "
            "y te ayudaré a preparar listas cortas claras.\n\n"
            "Envíame una descripción de puesto o un CV para empezar, o cuéntame qué perfil buscas."
        ),
        "help_title": "**Comandos de Recruiter Agent**",
        "help_cmd_new": "• `/new [tema]`: Empezar una conversación nueva",
        "help_cmd_roles": "• `/roles`: Ver, cambiar o añadir vacantes abiertas (descripciones de puesto)",
        "help_cmd_inbox": "• `/inbox`: Importar y evaluar nuevos CVs desde Gmail u Outlook",
        "help_cmd_source": "• `/source [puesto]`: Buscar perfiles de LinkedIn para una vacante",
        "help_cmd_match": "• `/match`: Evaluar CVs frente a vacantes abiertas (en ambos sentidos)",
        "help_cmd_pool": "• `/pool`: Ver tu bolsa de talento guardada y tu lista corta activa",
        "help_cmd_enrich": "• `/enrich`: Buscar y verificar correos o teléfonos de candidatos",
        "help_cmd_connect": "• `/connect`: Conexión en 1 clic con Gmail, Outlook, Google Sheets, Docs y Drive",
        "help_cmd_reminders": "• `/reminders`: Programar revisiones diarias del correo o resúmenes de candidatos",
        "help_cmd_credits": "• `/credits`: Ver consumo diario, semanal o mensual de IA (`/billing` también funciona)",
        "help_cmd_keys": "• `/keys`: Ver, añadir o actualizar tus claves API",
        "help_cmd_stop": "• `/stop`: Detener la tarea actual",
        "help_cmd_help": "• `/help`: Mostrar este menú",
        "help_owner_access": "• `/access list | add <correo> | remove <correo>`: Gestionar acceso del equipo (solo propietario)",
        "help_slack_tip": "\nConsejo: usa **⋮ Más acciones** en cualquier mensaje de Slack para extraer una vacante, evaluar un CV o buscar en LinkedIn.",
        "access_help": (
            "Gestiona quién puede usar Recruiter Agent (solo propietario):\n"
            "• `/access list`: ver quién tiene acceso\n"
            "• `/access add maria@empresa.com`: dar acceso (correo de trabajo o ID de Slack)\n"
            "• `/access remove maria@empresa.com`: quitar acceso"
        ),
        "access_owner_only": "Solo el propietario del espacio de trabajo puede gestionar el acceso del equipo.",
        "access_empty": "Todavía ningún miembro tiene acceso. Añade a alguien con `/access add maria@empresa.com`.",
        "access_list_header": "**Personas con acceso a Recruiter Agent:**",
        "access_owner_badge": " (propietario)",
        "access_owner_badge_md": " _(propietario)_",
        "access_added": "Se ha añadido a {labels}, ya pueden escribirme.",
        "access_already": "Ya tenían acceso.",
        "access_removed": "Se ha quitado el acceso a {labels}.",
        "access_owner_protected": "{labels} es el propietario y siempre conserva el acceso.",
        "access_not_had": "No tenían acceso.",
        "access_not_found": "No he encontrado a {missing} en tu espacio de trabajo de Slack.",
        "skipped_msg": "¡Omitido, sin problema! Dime qué quieres hacer ahora.",
        "cancelled_msg": "Cancelado, no se ha ejecutado ni enviado nada.",
        "tg_not_authorized": "Sin autorización.",
        "tg_working": "En ello…",
        "tg_start_first": "⚠️ Envía primero un mensaje breve para iniciar la conversación y activar los botones.",
        "tg_edit_toast": "Dime qué quieres cambiar",
        "tg_edit_prompt": "Dime qué quieres ajustar (puesto, ubicación, competencias, texto del correo o cantidad) y actualizaré la vista previa.",
        "tg_skipped_toast": "Omitido",
        "tg_cancelled_toast": "Cancelado",
        "tg_selected_toast": "Seleccionado: {label}",
        "selected_context": "✓ {who}eligió *{label}*",
        "selected_fallback": "Seleccionado: {label}",
        "post_search_linkedin": "🔍 Buscar en LinkedIn",
        "post_pull_inbox_cvs": "📥 Traer CVs del correo",
        "post_match_pool": "🎯 Cruzar con bolsa",
        "post_show_next": "➡️ Ver {step} siguientes",
        "post_enrich_top": "🔎 Enriquecer top {top_n}",
        "post_hm_brief": "📄 Informe de selección",
        "post_draft_outreach": "✉️ Redactar mensaje",
        "status_checking": "⏳ Revisando tu solicitud…",
        "status_working": "⏳ Trabajando en tu solicitud…",
        "status_working_stem": "⏳ Trabajando en tu solicitud",
        "status_working_on": "⚙️ Trabajando en {clean}…",
        "status_task_card_title": "Trabajando en tu solicitud",
        "status_hb_short": "{stem} (trabajando en segundo plano, espera un momento)…",
        "status_hb_long": "{stem} ({elapsed} transcurridos, trabajando en segundo plano, espera unos minutos)…",
        "progress_still_working": "Sigo trabajando: {stem}{elapsed_part}.",
        "progress_elapsed_part": " ({elapsed} transcurridos)",
        "progress_collected": "Progreso hasta ahora:",
        "progress_candidates": "candidatos",
        "progress_active_shortlist": "Lista corta activa",
        "progress_deliverable": "{n} verificados",
        "progress_catch_all": "{n} catch-all",
        "progress_not_found": "{n} no encontrados",
        "progress_pending": "{n} pendientes",
        "progress_spend": "Gasto acumulado en esta ejecución: ~${spend:.2f}",
        "progress_none_yet": "Todavía no se han guardado candidatos en este lote (la primera búsqueda o lectura sigue en curso).",
        "progress_footer": "Te enviaré el resumen completo en cuanto termine esta pasada (escribe /stop en cualquier momento para parar).",
        "loading_roles": "📋 Revisando tus vacantes abiertas…",
        "loading_source": "🔍 Preparando búsqueda en LinkedIn…",
        "loading_inbox": "📧 Revisando el correo en busca de CVs…",
        "loading_match": "🎯 Evaluando candidatos frente a vacantes…",
        "loading_pool": "👥 Cargando tu bolsa de talento…",
        "loading_enrich": "🔎 Preparando verificación de contactos…",
        "loading_connect": "🔗 Comprobando aplicaciones conectadas…",
        "loading_reminders": "⏰ Revisando recordatorios…",
        "loading_msg_jd": "📄 Extrayendo descripción del puesto…",
        "loading_msg_cv": "🎯 Evaluando candidato del mensaje…",
        "loading_msg_source": "🔍 Preparando búsqueda en LinkedIn…",
        "loading_updating_preview": "📝 Actualizando vista previa…",
        "phase_rc_role_manage": "📋 Revisando tus vacantes abiertas…",
        "phase_rc_ingest_document": "📄 Leyendo y analizando el documento…",
        "phase_rc_email_pull_cvs": "📧 Revisando el correo en busca de CVs…",
        "phase_rc_match_candidates": "🎯 Puntuando candidatos frente a los requisitos…",
        "phase_rc_linkedin_search": "🔍 Buscando perfiles en LinkedIn…",
        "phase_rc_enrich_candidates": "🔎 Verificando correos y contactos de candidatos…",
        "phase_rc_shortlist_manage": "👥 Cargando tu lista corta de candidatos…",
        "phase_rc_export_shortlist": "📊 Preparando exportación de la lista corta…",
        "phase_rc_email_outreach": "✉️ Preparando correo para el candidato…",
        "phase_rc_integrations_status": "🔗 Comprobando correo y apps de Google conectadas…",
        "phase_rc_connect_integration": "🔗 Generando enlace de inicio de sesión…",
        "phase_web_search": "🌐 Investigando contexto de mercado del puesto…",
        "phase_web_extract": "📄 Leyendo oferta publicada…",
        "phase_vision_analyze": "🖼️ Leyendo imagen de CV o vacante…",
        "phase_delegate_task": "🤝 Revisando perfiles de candidatos…",
        "phase_cronjob_manage": "⏰ Actualizando alertas programadas…",
        "phase_cronjob": "⏰ Actualizando alertas programadas…",
        "phase_schedule_cronjob": "⏰ Configurando resumen de selección…",
        "phase_remove_cronjob": "⚙️ Eliminando recordatorio…",
        "deleg_step_0": "🤝 Revisando perfiles de candidatos…",
        "deleg_step_1": "📊 Comparando puntos fuertes y carencias…",
        "deleg_step_2": "📝 Preparando tu lista corta ordenada…",
        "gate_email_send_msg": "Antes de enviar este correo, muestra primero el destinatario, el asunto y la vista previa del mensaje y espera confirmación.",
        "gate_email_draft_msg": "Antes de crear este borrador de correo, muestra primero el destinatario, el asunto y la vista previa del mensaje y espera confirmación.",
        "gate_export_msg": "Antes de escribir en Google Sheets o Google Docs, muestra primero el destino y el número de candidatos y espera confirmación.",
        "gate_role_delete_msg": "Antes de eliminar una vacante abierta, pide primero confirmación.",
        "gate_sourcing_msg": "Antes de lanzar una búsqueda de pago en LinkedIn o verificar contactos, muestra primero el puesto, filtros, cantidad y coste estimado y espera aprobación.",
        "gate_unreadable_msg": "No se puede leer el estado de confirmación, muestra la vista previa y espera aprobación.",
        "gate_duplicate_msg": "Ese mismo correo o exportación ya se completó hace un momento en esta conversación.",
        "btn_approve_send": "Aprobar y enviar",
        "btn_confirm_delete": "Confirmar borrado",
        "btn_approve_run": "Aprobar y ejecutar",
        "btn_edit_details": "Editar detalles",
        "btn_cancel": "Cancelar",
        "btn_starter_jd": "📄 Añadir vacante",
        "btn_starter_inbox": "📥 Traer CVs del correo",
        "btn_starter_linkedin": "🔍 Buscar en LinkedIn",
        "btn_starter_connect": "🔗 Conectar apps",
        "dropdown_placeholder_role": "Elige una vacante abierta…",
        "dropdown_placeholder_opt": "Elige una opción…",
        "connect_composio": "🔗 Conectar Composio",
        "connect_account": "🔗 Conectar cuenta",
        "topup_composio": "💳 Recargar Composio",
        "open_link": "🌐 Abrir enlace",
        "modal_edit_title": "Editar vista previa",
        "modal_edit_submit": "Actualizar vista previa",
        "modal_edit_close": "Cancelar",
        "modal_edit_field_ph": "Escribe {label}",
        "modal_edit_extra_label": "Ajustes o exclusiones adicionales",
        "modal_edit_extra_ph": "ej. nivel alto de francés, solo remoto Europa, excluir consultoras",
        "modal_add_title": "Dar acceso al equipo",
        "modal_add_submit": "Conceder acceso",
        "modal_add_desc": "Elige a un recruiter o responsable de selección del espacio de trabajo para darle acceso a Recruiter Agent.",
        "modal_add_label": "Compañero",
        "modal_add_ph": "Selecciona un miembro de Slack…",
        "home_header": "{bot_name} · Centro de selección",
        "home_intro": (
            "¡Hola! Sube aquí cualquier descripción de puesto o lote de CVs (PDF, Word, CSV o Google Docs), "
            "importa currículums desde Gmail u Outlook o pídeme buscar candidatos en LinkedIn."
        ),
        "home_access_req": "🔒 *Acceso necesario*\nPide al administrador del espacio de trabajo que te conceda acceso.",
        "home_role_active": "📋 *Vacante activa:* {title} ({count} vacante(s) abierta(s))",
        "home_role_empty": "📋 *Vacante activa:* Ninguna todavía (sube o pega una descripción de puesto para empezar)",
        "home_pool": "👥 *Bolsa de talento:* {count} candidato(s) guardado(s)",
        "home_connected_apps": "*Apps conectadas:* ",
        "home_team_access": "🔑 *Acceso del equipo:* {count} miembro(s)",
        "home_refresh": "🔄 Actualizar",
        "home_btn_roles": "📋 Vacantes abiertas",
        "home_btn_inbox": "📥 Traer CVs",
        "home_btn_source": "🔍 Buscar LinkedIn",
        "home_btn_connect": "🔗 Conectar apps",
        "home_btn_new": "✨ Nuevo chat",
        "home_team_controls": "*Acceso del equipo* (controles del propietario){detail}",
        "home_add_teammate": "➕ Añadir miembro",
        "home_remove": "Quitar",
        "home_shortcuts": (
            "*Atajos de selección*\n"
            "• `/roles`: Vacantes y descripciones · `/inbox`: CVs de Gmail/Outlook · `/source`: Buscar LinkedIn\n"
            "• `/match`: Evaluar CVs · `/pool`: Bolsa de talento · `/enrich`: Verificar correos\n"
            "• `/connect`: Correo/Google · `/reminders`: Revisiones automáticas · `/credits`: Consumo · `/keys`: Claves API"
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
            "Vos crédits de sourcing candidats sont épuisés. Rechargez votre solde pour continuer : "
            "[Recharger les crédits sur treg.to](https://treg.to/dashboard/billing)"
        ),
        "friendly_composio_msg": (
            "Vos crédits d'intégration sont épuisés. Rechargez votre solde pour continuer : "
            "[Recharger les crédits sur Composio](https://app.composio.dev/settings/billing)"
        ),
        "ungrounded_link_removed": "[lien retiré : non vérifié dans le CV ou les résultats]",
        "fresh_session_header": "✨ {star}Nouvelle conversation lancée{star}",
        "fresh_session_header_title": "✨ {star}Nouvelle conversation lancée : {title}{star}",
        "fresh_session_body_tg": (
            "Vos postes ouverts et votre vivier de talents restent intacts. "
            "Déposez une fiche de poste ou un CV, ou dites-moi quel profil vous recrutez."
        ),
        "fresh_session_body_slack": "Choisissez une action ci-dessous ou déposez une fiche de poste / un CV pour commencer.",
        "welcome_title": "🎯 **Bonjour, bienvenue dans votre Recruiter Agent !**",
        "welcome_text": (
            "🎯 **Bonjour, bienvenue dans votre Recruiter Agent !**\n\n"
            "Recruter prend déjà assez de temps sans jongler entre tableurs et filtres complexes. "
            "Déposez ici n'importe quelle fiche de poste ou pile de CV (PDF, Word, CSV ou Google Docs), "
            "ou connectez Gmail et Outlook pour importer automatiquement les candidatures reçues. "
            "J'évalue les meilleurs profils pour chaque poste, je source sur LinkedIn "
            "et je vous aide à préparer des shortlists prêtes à partager.\n\n"
            "Envoyez simplement une fiche de poste ou un CV pour commencer, ou dites-moi quel profil vous recrutez."
        ),
        "help_title": "**Commandes de Recruiter Agent**",
        "help_cmd_new": "• `/new [sujet]` : Démarrer une nouvelle conversation",
        "help_cmd_roles": "• `/roles` : Voir, changer ou ajouter des postes ouverts (fiches de poste)",
        "help_cmd_inbox": "• `/inbox` : Importer et évaluer les nouveaux CV reçus dans Gmail ou Outlook",
        "help_cmd_source": "• `/source [poste]` : Rechercher des profils LinkedIn correspondant à un poste",
        "help_cmd_match": "• `/match` : Évaluer les CV face aux postes ouverts (dans les deux sens)",
        "help_cmd_pool": "• `/pool` : Consulter votre vivier de talents et votre shortlist active",
        "help_cmd_enrich": "• `/enrich` : Trouver et vérifier les e-mails ou téléphones des candidats",
        "help_cmd_connect": "• `/connect` : Connexion en 1 clic à Gmail, Outlook, Google Sheets, Docs et Drive",
        "help_cmd_reminders": "• `/reminders` : Planifier des analyses quotidiennes de boîte mail ou des veilles",
        "help_cmd_credits": "• `/credits` : Consulter la consommation IA quotidienne, hebdo ou mensuelle (`/billing` aussi)",
        "help_cmd_keys": "• `/keys` : Voir, ajouter ou mettre à jour vos clés API",
        "help_cmd_stop": "• `/stop` : Arrêter la tâche en cours",
        "help_cmd_help": "• `/help` : Afficher ce menu",
        "help_owner_access": "• `/access list | add <e-mail> | remove <e-mail>` : Gérer l'accès de l'équipe (propriétaire)",
        "help_slack_tip": "\nAstuce : utilisez **⋮ Plus d'actions** sur un message Slack pour extraire une fiche de poste, évaluer un CV ou sourcer sur LinkedIn.",
        "access_help": (
            "Gérer qui peut utiliser Recruiter Agent (propriétaire uniquement) :\n"
            "• `/access list` : voir qui a accès\n"
            "• `/access add maria@entreprise.com` : accorder l'accès (e-mail pro ou ID Slack)\n"
            "• `/access remove maria@entreprise.com` : retirer l'accès"
        ),
        "access_owner_only": "Seul le propriétaire de l'espace de travail peut gérer l'accès des membres.",
        "access_empty": "Aucun membre n'a encore accès. Ajoutez quelqu'un avec `/access add maria@entreprise.com`.",
        "access_list_header": "**Personnes autorisées à utiliser Recruiter Agent :**",
        "access_owner_badge": " (propriétaire)",
        "access_owner_badge_md": " _(propriétaire)_",
        "access_added": "{labels} ajouté(s), ils peuvent maintenant m'écrire.",
        "access_already": "Ils avaient déjà accès.",
        "access_removed": "Accès retiré pour {labels}.",
        "access_owner_protected": "{labels} est propriétaire et conserve toujours l'accès.",
        "access_not_had": "Ils n'avaient pas accès.",
        "access_not_found": "Impossible de trouver {missing} dans votre espace de travail Slack.",
        "skipped_msg": "Ignoré, aucun souci ! Dites-moi ce que vous voulez faire ensuite.",
        "cancelled_msg": "Annulé, rien n'a été lancé ni envoyé.",
        "tg_not_authorized": "Non autorisé.",
        "tg_working": "En cours…",
        "tg_start_first": "⚠️ Envoyez d'abord un court message pour démarrer la conversation et activer les boutons.",
        "tg_edit_toast": "Indiquez ce qu'il faut modifier",
        "tg_edit_prompt": "Dites-moi ce que vous souhaitez ajuster (poste, zone, compétences, texte de l'e-mail ou volume) et je mettrai l'aperçu à jour.",
        "tg_skipped_toast": "Ignoré",
        "tg_cancelled_toast": "Annulé",
        "tg_selected_toast": "Sélectionné : {label}",
        "selected_context": "✓ {who}a sélectionné *{label}*",
        "selected_fallback": "Sélectionné : {label}",
        "post_search_linkedin": "🔍 Sourcer sur LinkedIn",
        "post_pull_inbox_cvs": "📥 Importer CV reçus",
        "post_match_pool": "🎯 Matcher le vivier",
        "post_show_next": "➡️ Voir les {step} suivants",
        "post_enrich_top": "🔎 Enrichir top {top_n}",
        "post_hm_brief": "📄 Synthèse manager",
        "post_draft_outreach": "✉️ Rédiger approche",
        "status_checking": "⏳ Vérification de votre demande…",
        "status_working": "⏳ Traitement de votre demande…",
        "status_working_stem": "⏳ Traitement de votre demande",
        "status_working_on": "⚙️ Traitement : {clean}…",
        "status_task_card_title": "Traitement de votre demande",
        "status_hb_short": "{stem} (en cours en arrière-plan, merci de patienter un instant)…",
        "status_hb_long": "{stem} ({elapsed} écoulées, en cours en arrière-plan, merci de patienter quelques minutes)…",
        "progress_still_working": "Toujours en cours : {stem}{elapsed_part}.",
        "progress_elapsed_part": " ({elapsed} écoulées)",
        "progress_collected": "Avancement jusqu'ici :",
        "progress_candidates": "candidats",
        "progress_active_shortlist": "Shortlist active",
        "progress_deliverable": "{n} vérifiés",
        "progress_catch_all": "{n} catch-all",
        "progress_not_found": "{n} introuvables",
        "progress_pending": "{n} en attente",
        "progress_spend": "Dépense actuelle sur cette session : ~${spend:.2f}",
        "progress_none_yet": "Aucun candidat enregistré pour le moment dans ce lot (la première recherche ou analyse est encore en cours).",
        "progress_footer": "J'enverrai le résumé complet dès la fin de cette étape (envoyez /stop à tout moment pour arrêter).",
        "loading_roles": "📋 Vérification de vos postes ouverts…",
        "loading_source": "🔍 Préparation de la recherche LinkedIn…",
        "loading_inbox": "📧 Analyse de la boîte mail pour les CV…",
        "loading_match": "🎯 Évaluation des candidats face aux postes…",
        "loading_pool": "👥 Chargement du vivier de talents…",
        "loading_enrich": "🔎 Préparation de l'enrichissement des contacts…",
        "loading_connect": "🔗 Vérification des applications connectées…",
        "loading_reminders": "⏰ Vérification des rappels…",
        "loading_msg_jd": "📄 Extraction de la fiche de poste…",
        "loading_msg_cv": "🎯 Évaluation du candidat depuis le message…",
        "loading_msg_source": "🔍 Préparation de la recherche LinkedIn…",
        "loading_updating_preview": "📝 Mise à jour de l'aperçu…",
        "phase_rc_role_manage": "📋 Vérification de vos postes ouverts…",
        "phase_rc_ingest_document": "📄 Lecture et analyse du document…",
        "phase_rc_email_pull_cvs": "📧 Recherche de CV dans votre boîte mail…",
        "phase_rc_match_candidates": "🎯 Évaluation des candidats selon la grille du poste…",
        "phase_rc_linkedin_search": "🔍 Recherche de profils LinkedIn…",
        "phase_rc_enrich_candidates": "🔎 Vérification des e-mails et contacts candidats…",
        "phase_rc_shortlist_manage": "👥 Chargement de votre shortlist…",
        "phase_rc_export_shortlist": "📊 Préparation de l'export de la shortlist…",
        "phase_rc_email_outreach": "✉️ Préparation de l'e-mail candidat…",
        "phase_rc_integrations_status": "🔗 Vérification des apps e-mail et Google…",
        "phase_rc_connect_integration": "🔗 Génération du lien de connexion…",
        "phase_web_search": "🌐 Recherche de contexte marché du poste…",
        "phase_web_extract": "📄 Lecture de l'offre d'emploi…",
        "phase_vision_analyze": "🖼️ Lecture de l'image du CV ou de l'offre…",
        "phase_delegate_task": "🤝 Examen des profils candidats…",
        "phase_cronjob_manage": "⏰ Mise à jour des alertes planifiées…",
        "phase_cronjob": "⏰ Mise à jour des alertes planifiées…",
        "phase_schedule_cronjob": "⏰ Configuration de la veille recrutement…",
        "phase_remove_cronjob": "⚙️ Suppression du rappel…",
        "deleg_step_0": "🤝 Examen des profils candidats…",
        "deleg_step_1": "📊 Comparaison des points forts et écarts…",
        "deleg_step_2": "📝 Préparation de votre shortlist classée…",
        "gate_email_send_msg": "Avant d'envoyer cet e-mail, affichez d'abord le destinataire, l'objet et l'aperçu du message, puis attendez confirmation.",
        "gate_email_draft_msg": "Avant de créer ce brouillon d'e-mail, affichez d'abord le destinataire, l'objet et l'aperçu du message, puis attendez confirmation.",
        "gate_export_msg": "Avant d'écrire dans Google Sheets ou Google Docs, affichez d'abord la destination et le nombre de candidats, puis attendez confirmation.",
        "gate_role_delete_msg": "Avant de supprimer un poste ouvert, demandez d'abord confirmation au recruteur.",
        "gate_sourcing_msg": "Avant de lancer une recherche LinkedIn payante ou un enrichissement de contacts, affichez d'abord le poste, les filtres, le volume et le coût estimé puis attendez l'approbation.",
        "gate_unreadable_msg": "État de confirmation illisible, présentez l'aperçu et attendez l'approbation.",
        "gate_duplicate_msg": "Cet e-mail ou cet export vient tout juste d'être effectué dans cette conversation.",
        "btn_approve_send": "Approuver et envoyer",
        "btn_confirm_delete": "Confirmer",
        "btn_approve_run": "Approuver et lancer",
        "btn_edit_details": "Modifier",
        "btn_cancel": "Annuler",
        "btn_starter_jd": "📄 Ajouter une offre",
        "btn_starter_inbox": "📥 Importer CV mail",
        "btn_starter_linkedin": "🔍 Sourcer LinkedIn",
        "btn_starter_connect": "🔗 Connecter apps",
        "dropdown_placeholder_role": "Choisir un poste ouvert…",
        "dropdown_placeholder_opt": "Choisir une option…",
        "connect_composio": "🔗 Connecter Composio",
        "connect_account": "🔗 Connecter le compte",
        "topup_composio": "💳 Recharger Composio",
        "open_link": "🌐 Ouvrir le lien",
        "modal_edit_title": "Modifier l'aperçu",
        "modal_edit_submit": "Mettre à jour",
        "modal_edit_close": "Annuler",
        "modal_edit_field_ph": "Saisir {label}",
        "modal_edit_extra_label": "Ajustements ou exclusions supplémentaires",
        "modal_edit_extra_ph": "ex. français courant requis, télétravail Europe, exclure cabinets",
        "modal_add_title": "Ajouter un membre",
        "modal_add_submit": "Accorder l'accès",
        "modal_add_desc": "Choisissez un recruteur ou manager de l'espace de travail pour lui donner accès à Recruiter Agent.",
        "modal_add_label": "Membre",
        "modal_add_ph": "Sélectionner un membre Slack…",
        "home_header": "{bot_name} · Espace Recrutement",
        "home_intro": (
            "Bonjour ! Déposez ici n'importe quelle fiche de poste ou pile de CV (PDF, Word, CSV ou Google Docs), "
            "importez les candidatures depuis Gmail ou Outlook ou demandez-moi de sourcer sur LinkedIn."
        ),
        "home_access_req": "🔒 *Accès requis*\nDemandez à l'administrateur de votre espace de travail de vous accorder l'accès.",
        "home_role_active": "📋 *Poste actif :* {title} ({count} poste(s) ouvert(s))",
        "home_role_empty": "📋 *Poste actif :* Aucun pour le moment (importez ou collez une fiche de poste pour commencer)",
        "home_pool": "👥 *Vivier de talents :* {count} candidat(s) enregistré(s)",
        "home_connected_apps": "*Apps connectées :* ",
        "home_team_access": "🔑 *Accès équipe :* {count} membre(s)",
        "home_refresh": "🔄 Actualiser",
        "home_btn_roles": "📋 Postes ouverts",
        "home_btn_inbox": "📥 CV boîte mail",
        "home_btn_source": "🔍 Sourcer LinkedIn",
        "home_btn_connect": "🔗 Connecter apps",
        "home_btn_new": "✨ Nouveau chat",
        "home_team_controls": "*Accès équipe* (contrôles propriétaire){detail}",
        "home_add_teammate": "➕ Ajouter un membre",
        "home_remove": "Retirer",
        "home_shortcuts": (
            "*Raccourcis Recrutement*\n"
            "• `/roles` : Postes et offres · `/inbox` : CV Gmail/Outlook · `/source` : Sourcer LinkedIn\n"
            "• `/match` : Évaluer les CV · `/pool` : Vivier de talents · `/enrich` : Vérifier les e-mails\n"
            "• `/connect` : Lier E-mail/Google · `/reminders` : Scans auto · `/credits` : Consommation · `/keys` : Clés API"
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
            "Os teus créditos de pesquisa de candidatos esgotaram-se. Carrega o teu saldo para continuar: "
            "[Carregar créditos de dados na treg.to](https://treg.to/dashboard/billing)"
        ),
        "friendly_composio_msg": (
            "Os teus créditos de integração esgotaram-se. Carrega o teu saldo para continuar: "
            "[Carregar créditos de integração na Composio](https://app.composio.dev/settings/billing)"
        ),
        "ungrounded_link_removed": "[ligação removida: não verificada no CV nem nos resultados]",
        "fresh_session_header": "✨ {star}Nova conversa iniciada{star}",
        "fresh_session_header_title": "✨ {star}Nova conversa iniciada: {title}{star}",
        "fresh_session_body_tg": (
            "As tuas vagas abertas e a tua base de talento mantêm-se intactas. "
            "Envia uma descrição de função ou um CV, ou diz-me que perfil estás a recrutar."
        ),
        "fresh_session_body_slack": "Escolhe uma ação abaixo ou envia uma descrição de função ou CV para começar.",
        "welcome_title": "🎯 **Olá, bem-vindo ao teu Recruiter Agent!**",
        "welcome_text": (
            "🎯 **Olá, bem-vindo ao teu Recruiter Agent!**\n\n"
            "Recrutar já consome tempo suficiente sem teres de lutar com folhas de cálculo e filtros. "
            "Envia aqui qualquer descrição de função ou conjunto de CVs (PDF, Word, CSV ou Google Docs), "
            "ou liga o Gmail e o Outlook para eu recolher automaticamente os currículos recebidos. "
            "Faço o cruzamento dos melhores candidatos com as vagas certas, pesquiso perfis no LinkedIn "
            "e ajudo-te a preparar shortlists limpas.\n\n"
            "Envia uma descrição de função ou um CV para começar, ou diz-me que perfil estás a recrutar."
        ),
        "help_title": "**Comandos do Recruiter Agent**",
        "help_cmd_new": "• `/new [tema]`: Iniciar uma nova conversa",
        "help_cmd_roles": "• `/roles`: Ver, mudar ou adicionar vagas abertas (descrições de função)",
        "help_cmd_inbox": "• `/inbox`: Recolher e avaliar novos CVs do Gmail ou Outlook",
        "help_cmd_source": "• `/source [vaga]`: Pesquisar perfis no LinkedIn para uma vaga",
        "help_cmd_match": "• `/match`: Cruzar CVs com vagas abertas (nos dois sentidos)",
        "help_cmd_pool": "• `/pool`: Ver a tua base de talento guardada e shortlist ativa",
        "help_cmd_enrich": "• `/enrich`: Encontrar e verificar e-mails ou telefones de candidatos",
        "help_cmd_connect": "• `/connect`: Ligação em 1 clique ao Gmail, Outlook, Google Sheets, Docs e Drive",
        "help_cmd_reminders": "• `/reminders`: Agendar verificações diárias de CVs ou resumos de talento",
        "help_cmd_credits": "• `/credits`: Ver utilização diária, semanal ou mensal de IA (`/billing` também funciona)",
        "help_cmd_keys": "• `/keys`: Ver, adicionar ou atualizar as tuas chaves API",
        "help_cmd_stop": "• `/stop`: Parar a tarefa atual",
        "help_cmd_help": "• `/help`: Mostrar este menu",
        "help_owner_access": "• `/access list | add <e-mail> | remove <e-mail>`: Gerir acesso da equipa (apenas proprietário)",
        "help_slack_tip": "\nDica: usa **⋮ Mais ações** em qualquer mensagem do Slack para extrair uma vaga, avaliar um CV ou pesquisar no LinkedIn.",
        "access_help": (
            "Gerir quem pode usar o Recruiter Agent (apenas proprietário):\n"
            "• `/access list`: ver quem tem acesso\n"
            "• `/access add maria@empresa.pt`: dar acesso (e-mail de trabalho ou ID do Slack)\n"
            "• `/access remove maria@empresa.pt`: remover acesso"
        ),
        "access_owner_only": "Apenas o proprietário do espaço de trabalho pode gerir o acesso da equipa.",
        "access_empty": "Ainda nenhum membro tem acesso. Adiciona alguém com `/access add maria@empresa.pt`.",
        "access_list_header": "**Pessoas que podem usar o Recruiter Agent:**",
        "access_owner_badge": " (proprietário)",
        "access_owner_badge_md": " _(proprietário)_",
        "access_added": "Adicionado {labels}, já podem enviar-me mensagens.",
        "access_already": "Já tinham acesso.",
        "access_removed": "Removido o acesso de {labels}.",
        "access_owner_protected": "{labels} é o proprietário e mantém sempre o acesso.",
        "access_not_had": "Não tinham acesso.",
        "access_not_found": "Não encontrei {missing} no teu espaço de trabalho do Slack.",
        "skipped_msg": "Saltado, sem problema! Diz-me o que queres fazer a seguir.",
        "cancelled_msg": "Cancelado, nada foi executado nem enviado.",
        "tg_not_authorized": "Sem autorização.",
        "tg_working": "A tratar disso…",
        "tg_start_first": "⚠️ Envia primeiro uma mensagem curta para iniciar a conversa e ativar os botões.",
        "tg_edit_toast": "Diz-me o que alterar",
        "tg_edit_prompt": "Diz-me o que queres ajustar (vaga, localização, competências, texto do e-mail ou quantidade) e atualizo a pré-visualização.",
        "tg_skipped_toast": "Saltado",
        "tg_cancelled_toast": "Cancelado",
        "tg_selected_toast": "Selecionado: {label}",
        "selected_context": "✓ {who}selecionou *{label}*",
        "selected_fallback": "Selecionado: {label}",
        "post_search_linkedin": "🔍 Pesquisar LinkedIn",
        "post_pull_inbox_cvs": "📥 Recolher CVs e-mail",
        "post_match_pool": "🎯 Cruzar base talento",
        "post_show_next": "➡️ Ver próximos {step}",
        "post_enrich_top": "🔎 Enriquecer top {top_n}",
        "post_hm_brief": "📄 Resumo p/ gestor",
        "post_draft_outreach": "✉️ Redigir contacto",
        "status_checking": "⏳ A verificar o teu pedido…",
        "status_working": "⏳ A trabalhar no teu pedido…",
        "status_working_stem": "⏳ A trabalhar no teu pedido",
        "status_working_on": "⚙️ A tratar de {clean}…",
        "status_task_card_title": "A trabalhar no teu pedido",
        "status_hb_short": "{stem} (a trabalhar em segundo plano, aguarda um momento)…",
        "status_hb_long": "{stem} ({elapsed} decorridos, a trabalhar em segundo plano, aguarda alguns minutos)…",
        "progress_still_working": "Ainda a trabalhar: {stem}{elapsed_part}.",
        "progress_elapsed_part": " ({elapsed} decorridos)",
        "progress_collected": "Progresso até agora:",
        "progress_candidates": "candidatos",
        "progress_active_shortlist": "Shortlist ativa",
        "progress_deliverable": "{n} verificados",
        "progress_catch_all": "{n} catch-all",
        "progress_not_found": "{n} não encontrados",
        "progress_pending": "{n} pendentes",
        "progress_spend": "Gasto até agora nesta execução: ~${spend:.2f}",
        "progress_none_yet": "Ainda não foram guardados candidatos neste lote (a primeira pesquisa ou análise ainda está em curso).",
        "progress_footer": "Envio o resumo completo assim que esta etapa terminar (envia /stop a qualquer momento para parar).",
        "loading_roles": "📋 A verificar as tuas vagas abertas…",
        "loading_source": "🔍 A preparar a pesquisa no LinkedIn…",
        "loading_inbox": "📧 A verificar CVs na caixa de entrada…",
        "loading_match": "🎯 A cruzar candidatos com vagas…",
        "loading_pool": "👥 A carregar a base de talento…",
        "loading_enrich": "🔎 A preparar verificação de contactos…",
        "loading_connect": "🔗 A verificar aplicações ligadas…",
        "loading_reminders": "⏰ A verificar lembretes…",
        "loading_msg_jd": "📄 A extrair descrição de função da mensagem…",
        "loading_msg_cv": "🎯 A avaliar candidato da mensagem…",
        "loading_msg_source": "🔍 A preparar pesquisa no LinkedIn…",
        "loading_updating_preview": "📝 A atualizar pré-visualização…",
        "phase_rc_role_manage": "📋 A verificar as tuas vagas abertas…",
        "phase_rc_ingest_document": "📄 A ler e analisar o documento…",
        "phase_rc_email_pull_cvs": "📧 A procurar CVs de candidatos na caixa de entrada…",
        "phase_rc_match_candidates": "🎯 A pontuar candidatos face aos requisitos da vaga…",
        "phase_rc_linkedin_search": "🔍 A pesquisar perfis no LinkedIn…",
        "phase_rc_enrich_candidates": "🔎 A verificar e-mails e contactos de candidatos…",
        "phase_rc_shortlist_manage": "👥 A carregar a tua shortlist de candidatos…",
        "phase_rc_export_shortlist": "📊 A preparar exportação da shortlist…",
        "phase_rc_email_outreach": "✉️ A preparar e-mail para o candidato…",
        "phase_rc_integrations_status": "🔗 A verificar aplicações de e-mail e Google ligadas…",
        "phase_rc_connect_integration": "🔗 A gerar ligação de início de sessão…",
        "phase_web_search": "🌐 A pesquisar contexto de mercado da vaga…",
        "phase_web_extract": "📄 A ler página da oferta de emprego…",
        "phase_vision_analyze": "🖼️ A ler imagem do CV ou vaga…",
        "phase_delegate_task": "🤝 A rever perfis de candidatos…",
        "phase_cronjob_manage": "⏰ A atualizar alertas agendados…",
        "phase_cronjob": "⏰ A atualizar alertas agendados…",
        "phase_schedule_cronjob": "⏰ A configurar resumo de recrutamento…",
        "phase_remove_cronjob": "⚙️ A remover lembrete…",
        "deleg_step_0": "🤝 A rever perfis de candidatos…",
        "deleg_step_1": "📊 A comparar pontos fortes e lacunas…",
        "deleg_step_2": "📝 A preparar a tua shortlist ordenada…",
        "gate_email_send_msg": "Antes de enviar este e-mail, mostra primeiro o destinatário, o assunto e a pré-visualização da mensagem e aguarda confirmação.",
        "gate_email_draft_msg": "Antes de criar este rascunho de e-mail, mostra primeiro o destinatário, o assunto e a pré-visualização da mensagem e aguarda confirmação.",
        "gate_export_msg": "Antes de guardar no Google Sheets ou Google Docs, mostra primeiro o destino e o número de candidatos e aguarda confirmação.",
        "gate_role_delete_msg": "Antes de apagar uma vaga aberta, pede primeiro confirmação ao recrutador.",
        "gate_sourcing_msg": "Antes de lançar uma pesquisa paga no LinkedIn ou verificar contactos, mostra primeiro a vaga, filtros, quantidade e custo estimado e aguarda aprovação.",
        "gate_unreadable_msg": "Não foi possível ler o estado de confirmação, mostra a pré-visualização e aguarda aprovação.",
        "gate_duplicate_msg": "Esse mesmo e-mail ou exportação acabou de ser concluído há instantes nesta conversa.",
        "btn_approve_send": "Aprovar e enviar",
        "btn_confirm_delete": "Confirmar eliminação",
        "btn_approve_run": "Aprovar e avançar",
        "btn_edit_details": "Editar detalhes",
        "btn_cancel": "Cancelar",
        "btn_starter_jd": "📄 Adicionar vaga",
        "btn_starter_inbox": "📥 Recolher CVs e-mail",
        "btn_starter_linkedin": "🔍 Pesquisar LinkedIn",
        "btn_starter_connect": "🔗 Ligar apps",
        "dropdown_placeholder_role": "Escolhe uma vaga aberta…",
        "dropdown_placeholder_opt": "Escolhe uma opção…",
        "connect_composio": "🔗 Ligar Composio",
        "connect_account": "🔗 Ligar conta",
        "topup_composio": "💳 Carregar Composio",
        "open_link": "🌐 Abrir ligação",
        "modal_edit_title": "Editar pré-visualização",
        "modal_edit_submit": "Atualizar pré-vis.",
        "modal_edit_close": "Cancelar",
        "modal_edit_field_ph": "Introduz {label}",
        "modal_edit_extra_label": "Ajustes ou exclusões adicionais",
        "modal_edit_extra_ph": "ex.: fluente em francês, remoto na Europa, excluir consultoras",
        "modal_add_title": "Dar acesso à equipa",
        "modal_add_submit": "Conceder acesso",
        "modal_add_desc": "Escolhe um recrutador ou gestor de contratação do espaço de trabalho para aceder ao Recruiter Agent.",
        "modal_add_label": "Colega",
        "modal_add_ph": "Seleciona um membro do Slack…",
        "home_header": "{bot_name} · Centro de Recrutamento",
        "home_intro": (
            "Olá! Envia aqui qualquer descrição de função ou conjunto de CVs (PDF, Word, CSV ou Google Docs), "
            "recolhe currículos do Gmail ou Outlook ou pede-me para procurar candidatos no LinkedIn."
        ),
        "home_access_req": "🔒 *Acesso necessário*\nPede ao administrador do espaço de trabalho para te dar acesso.",
        "home_role_active": "📋 *Vaga ativa:* {title} ({count} vaga(s) aberta(s))",
        "home_role_empty": "📋 *Vaga ativa:* Nenhuma ainda (carrega ou cola uma descrição de função para começar)",
        "home_pool": "👥 *Base de talento:* {count} candidato(s) guardado(s)",
        "home_connected_apps": "*Apps ligadas:* ",
        "home_team_access": "🔑 *Acesso da equipa:* {count} membro(s)",
        "home_refresh": "🔄 Atualizar",
        "home_btn_roles": "📋 Vagas abertas",
        "home_btn_inbox": "📥 Recolher CVs",
        "home_btn_source": "🔍 Pesquisar LinkedIn",
        "home_btn_connect": "🔗 Ligar apps",
        "home_btn_new": "✨ Nova conversa",
        "home_team_controls": "*Acesso da equipa* (controlos do proprietário){detail}",
        "home_add_teammate": "➕ Adicionar colega",
        "home_remove": "Remover",
        "home_shortcuts": (
            "*Atalhos de Recrutamento*\n"
            "• `/roles`: Vagas abertas · `/inbox`: CVs do Gmail/Outlook · `/source`: Pesquisar LinkedIn\n"
            "• `/match`: Pontuar CVs · `/pool`: Base de talento · `/enrich`: Verificar e-mails\n"
            "• `/connect`: Ligar E-mail/Google · `/reminders`: Verificações auto · `/credits`: Utilização · `/keys`: Chaves API"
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
