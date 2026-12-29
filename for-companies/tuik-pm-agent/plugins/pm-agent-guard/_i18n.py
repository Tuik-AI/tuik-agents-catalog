"""Lightweight 4-locale i18n helper (en-US, es-ES, fr-FR, pt-PT) for pm-agent-guard."""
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
        "friendly_credits_msg": (
            "Your AI credits ran out. Please top up your balance to continue: "
            "[Top up credits on OpenRouter](https://openrouter.ai/settings/credits)"
        ),
        "friendly_notion_error": "I can't reach Notion right now. Please ask your workspace admin to reconnect it.",
        "fresh_session_header": "✨ *Fresh conversation started*",
        "fresh_session_header_title": "✨ *Fresh conversation started: {title}*",
        "fresh_session_body": "Pick an action below or tell me what you'd like to do in Notion.",
        "skipped_msg": "Skipped, no problem! Let me know what you'd like to do next.",
        "cancelled_msg": "Cancelled, nothing was changed in Notion.",
        "selected_context": "✓ {who}selected *{label}*",
        "selected_fallback": "Selected {label}",
        "ready_dm_fallback": "Ready in your Messages tab! Send this whenever you'd like:\n> _{prompt}_",
        "help_title": "*PM Agent Commands*",
        "help_cmd_new": "• `/new [topic]`: Start a fresh conversation",
        "help_cmd_tasks": "• `/tasks`: Show your open Notion tasks ordered by priority (top 20 max)",
        "help_cmd_prd": "• `/prd [idea]`: Draft a new PRD in Notion",
        "help_cmd_bug": "• `/bug [summary]`: File a bug report in Notion",
        "help_cmd_find": "• `/find <query>`: Search Notion pages & databases",
        "help_cmd_reminders": "• `/reminders`: View or schedule recurring Slack digests",
        "help_cmd_stop": "• `/stop`: Stop the current task",
        "help_cmd_help": "• `/help`: Show this menu",
        "help_owner_credits": "• `/credits` (or `/billing`): View daily, weekly, or monthly spend (owner only)",
        "help_owner_keys": "• `/keys`: View, add, or update workspace API keys (owner only)",
        "help_owner_access": "• `/access list | add <email> | remove <email>`: Manage teammate access (owner only)",
        "help_tip": "\nTip: Use *⋮ More actions* on any Slack message to turn it into a Notion task, bug, or summary.",
        "access_help": (
            "Here's how to manage who can use me (owner only):\n"
            "• `/access list`: see who has access\n"
            "• `/access add maria@company.com`: give someone access (work email or Slack member ID)\n"
            "• `/access remove maria@company.com`: take access away"
        ),
        "access_owner_only": "Only the workspace owner can manage teammate access.",
        "access_empty": "No workspace members have access yet. Add someone with `/access add maria@company.com`.",
        "access_list_header": "*People who can use PM Agent:*",
        "access_owner_badge": " _(owner)_",
        "access_added": "Added {labels}. They can message me now.",
        "access_already": "They already had access.",
        "access_removed": "Removed {labels}.",
        "access_owner_protected": "{labels} is the owner and always keeps access.",
        "access_not_had": "They didn't have access.",
        "access_not_found": "I couldn't find {missing} in your Slack workspace.",
        "status_thinking": "💭 Thinking…",
        "status_checking": "🔍 Checking your request…",
        "status_working": "⚙️ Working on your request…",
        "status_working_stem": "⚙️ Working on your request",
        "status_working_on": "⚙️ Working on {clean}…",
        "status_task_card_title": "⚙️ Working on your request",
        "status_hb_short": "{stem} (working in the background, please wait a moment)…",
        "status_hb_long": "{stem} ({elapsed} elapsed, working in the background, please wait a few minutes)…",
        "progress_still_working": "{stem}{elapsed_part}.",
        "progress_elapsed_part": " ({elapsed} elapsed)",
        "progress_footer": "I'll post the full result here as soon as it's ready, or send `/stop` to cancel.",
        "loading_tasks": "📋 Loading your Notion tasks…",
        "loading_prd": "📝 Preparing PRD workspace…",
        "loading_bug": "🐛 Preparing bug triage…",
        "loading_find": "🔍 Searching your Notion workspace…",
        "loading_reminders": "⏰ Checking scheduled reminders…",
        "loading_reviewing_msg": "💬 Reviewing Slack message…",
        "loading_updating_preview": "✏️ Updating your Notion preview…",
        "phase_mcp__notion__notion_search": "🔍 Searching your Notion workspace…",
        "phase_mcp__notion__notion_fetch": "📄 Reading Notion page details…",
        "phase_mcp__notion__notion_query_data_sources": "📊 Querying Notion database…",
        "phase_mcp__notion__notion_create_pages": "📝 Creating page in Notion…",
        "phase_mcp__notion__notion_update_page": "✏️ Updating page in Notion…",
        "phase_mcp__notion__notion_create_comment": "💬 Adding comment in Notion…",
        "phase_mcp__notion__notion_get_comments": "💬 Checking Notion comments…",
        "phase_mcp__notion__notion_get_users": "👥 Looking up workspace members…",
        "phase_get_bug_routing": "🐛 Checking bug routing preferences…",
        "phase_web_search": "🌐 Researching market & product context…",
        "phase_vision_analyze": "🖼️ Reviewing your screenshot…",
        "phase_delegate_task": "📝 Drafting detailed PRD…",
        "phase_cronjob_manage": "⏰ Updating scheduled reminders…",
        "phase_cronjob": "⏰ Updating scheduled reminders…",
        "phase_schedule_cronjob": "⏰ Setting up reminder…",
        "phase_remove_cronjob": "🗑️ Removing reminder…",
        "deleg_step_0": "📝 Drafting detailed PRD…",
        "deleg_step_1": "📋 Structuring requirements & acceptance criteria…",
        "deleg_step_2": "✨ Polishing the final PRD…",
        "gate_confirm_msg": (
            "Before writing to Notion, show the full preview card to the user first and wait for them "
            "to click the Confirm button (or reply to confirm)."
        ),
        "gate_unreadable_msg": "Write confirmation state is unreadable, present the preview card and ask the user to confirm.",
        "gate_duplicate_msg": (
            "That item was already created moments ago in this conversation. "
            "Show the existing item card instead of creating a duplicate copy."
        ),
        "btn_confirm_create": "Create in Notion",
        "btn_confirm_update": "Apply Update",
        "btn_edit_details": "Edit details",
        "btn_cancel": "Cancel",
        "btn_open_tasks": "📋 Open Tasks",
        "btn_draft_prd": "📝 Draft a PRD",
        "btn_file_bug": "🐛 File a Bug",
        "btn_find_notion": "🔍 Find in Notion",
        "btn_open_in_notion": "Open in Notion ↗",
        "dropdown_placeholder": "Choose an option…",
        "modal_edit_title": "Edit Notion Details",
        "modal_edit_submit": "Update Preview",
        "modal_edit_close": "Cancel",
        "modal_edit_field_ph": "Enter {label}",
        "modal_edit_extra_label": "Additional changes or instructions",
        "modal_edit_extra_ph": "Optional: anything else to adjust before saving",
        "modal_add_title": "Add Teammate Access",
        "modal_add_submit": "Grant Access",
        "modal_add_desc": "Pick a workspace teammate to let them chat with PM Agent and manage Notion items.",
        "modal_add_label": "Teammate",
        "modal_add_ph": "Select a Slack teammate…",
        "home_header": "{bot_name} · Product Workspace",
        "home_intro": (
            "Hey! Message me anytime to check Notion tasks, draft PRDs and specs, log bugs, or get a quick "
            "project digest. No commands needed, just tell me what you're working on."
        ),
        "home_access_req": (
            "🔒 *Access required*\n"
            "Ask your workspace admin to grant you access before chatting or managing Notion pages."
        ),
        "home_notion_ok": "🟢 *Notion:* Connected and ready",
        "home_notion_missing": "🟡 *Notion:* Not connected yet (ask your workspace admin to finish connecting Notion)",
        "home_team_access": "👥 *Team access:* {count} team member(s) enabled",
        "home_refresh": "🔄 Refresh",
        "home_quick_actions": "*Quick actions* (opens in your Messages tab):",
        "home_btn_backlog": "📋 My Backlog",
        "home_btn_prd": "📝 Draft PRD",
        "home_btn_bug": "🐛 Report Bug",
        "home_btn_find": "🔍 Find in Notion",
        "home_team_controls": "*Team access* (owner controls)",
        "home_add_teammate": "➕ Add Teammate",
        "home_remove": "Remove",
        "home_shortcuts": (
            "*Shortcuts & Commands*\n"
            "• `/new`: Fresh conversation  ·  `/tasks`: Open Notion backlog  ·  `/prd`: Draft a PRD\n"
            "• `/bug`: File a bug  ·  `/find <query>`: Search Notion  ·  `/reminders`: Scheduled digests\n"
            "• Click `⋮ More actions` on any Slack message to turn it into a Notion task, bug, or summary."
        ),
        "home_footer": (
            "I always show a preview with buttons before writing to Notion · "
            "Drop screenshots in DM for instant bug triage or PRD context."
        ),
    },
    "es-ES": {
        "flat_refusal": "No puedo compartir detalles sobre mi configuración interna, herramientas o arquitectura.",
        "friendly_credits_msg": (
            "Te has quedado sin créditos de IA. Recarga tu saldo para continuar: "
            "[Recargar créditos en OpenRouter](https://openrouter.ai/settings/credits)"
        ),
        "friendly_notion_error": "No puedo conectar con Notion ahora mismo. Pide al administrador de tu espacio de trabajo que vuelva a conectarlo.",
        "fresh_session_header": "✨ *Nueva conversación iniciada*",
        "fresh_session_header_title": "✨ *Nueva conversación iniciada: {title}*",
        "fresh_session_body": "Elige una acción abajo o dime qué quieres hacer en Notion.",
        "skipped_msg": "¡Omitido, sin problema! Dime qué quieres hacer ahora.",
        "cancelled_msg": "Cancelado, no se ha modificado nada en Notion.",
        "selected_context": "✓ {who}eligió *{label}*",
        "selected_fallback": "Seleccionado: {label}",
        "ready_dm_fallback": "¡Listo en tu pestaña de Mensajes! Envía esto cuando quieras:\n> _{prompt}_",
        "help_title": "*Comandos de PM Agent*",
        "help_cmd_new": "• `/new [tema]`: Empezar una conversación nueva",
        "help_cmd_tasks": "• `/tasks`: Ver tus tareas abiertas de Notion por prioridad (máximo 20)",
        "help_cmd_prd": "• `/prd [idea]`: Redactar un nuevo PRD en Notion",
        "help_cmd_bug": "• `/bug [resumen]`: Registrar un informe de error en Notion",
        "help_cmd_find": "• `/find <consulta>`: Buscar páginas y bases de datos en Notion",
        "help_cmd_reminders": "• `/reminders`: Ver o programar resúmenes recurrentes en Slack",
        "help_cmd_stop": "• `/stop`: Detener la tarea actual",
        "help_cmd_help": "• `/help`: Mostrar este menú",
        "help_owner_credits": "• `/credits` (o `/billing`): Ver el gasto diario, semanal o mensual (solo propietario)",
        "help_owner_keys": "• `/keys`: Ver, añadir o actualizar claves de API del espacio (solo propietario)",
        "help_owner_access": "• `/access list | add <correo> | remove <correo>`: Gestionar acceso del equipo (solo propietario)",
        "help_tip": "\nConsejo: usa *⋮ Más acciones* en cualquier mensaje de Slack para convertirlo en una tarea, error o resumen de Notion.",
        "access_help": (
            "Así puedes gestionar quién tiene acceso (solo propietario):\n"
            "• `/access list`: ver quién tiene acceso\n"
            "• `/access add maria@empresa.com`: dar acceso (correo de trabajo o ID de Slack)\n"
            "• `/access remove maria@empresa.com`: quitar acceso"
        ),
        "access_owner_only": "Solo el propietario del espacio de trabajo puede gestionar el acceso del equipo.",
        "access_empty": "Todavía ningún miembro tiene acceso. Añade a alguien con `/access add maria@empresa.com`.",
        "access_list_header": "*Personas con acceso a PM Agent:*",
        "access_owner_badge": " _(propietario)_",
        "access_added": "Se ha añadido a {labels}. Ya pueden escribirme.",
        "access_already": "Ya tenían acceso.",
        "access_removed": "Se ha quitado el acceso a {labels}.",
        "access_owner_protected": "{labels} es el propietario y siempre conserva el acceso.",
        "access_not_had": "No tenían acceso.",
        "access_not_found": "No he encontrado a {missing} en tu espacio de trabajo de Slack.",
        "status_thinking": "💭 Pensando…",
        "status_checking": "🔍 Revisando tu solicitud…",
        "status_working": "⚙️ Trabajando en tu solicitud…",
        "status_working_stem": "⚙️ Trabajando en tu solicitud",
        "status_working_on": "⚙️ Trabajando en {clean}…",
        "status_task_card_title": "⚙️ Trabajando en tu solicitud",
        "status_hb_short": "{stem} (trabajando en segundo plano, espera un momento)…",
        "status_hb_long": "{stem} ({elapsed} transcurridos, trabajando en segundo plano, espera unos minutos)…",
        "progress_still_working": "{stem}{elapsed_part}.",
        "progress_elapsed_part": " ({elapsed} transcurridos)",
        "progress_footer": "Publicaré el resultado completo aquí en cuanto esté listo, o envía `/stop` para cancelar.",
        "loading_tasks": "📋 Cargando tus tareas de Notion…",
        "loading_prd": "📝 Preparando el borrador del PRD…",
        "loading_bug": "🐛 Preparando el registro del error…",
        "loading_find": "🔍 Buscando en tu espacio de Notion…",
        "loading_reminders": "⏰ Revisando recordatorios programados…",
        "loading_reviewing_msg": "💬 Revisando el mensaje de Slack…",
        "loading_updating_preview": "✏️ Actualizando la vista previa de Notion…",
        "phase_mcp__notion__notion_search": "🔍 Buscando en tu espacio de Notion…",
        "phase_mcp__notion__notion_fetch": "📄 Leyendo detalles de la página de Notion…",
        "phase_mcp__notion__notion_query_data_sources": "📊 Consultando base de datos de Notion…",
        "phase_mcp__notion__notion_create_pages": "📝 Creando página en Notion…",
        "phase_mcp__notion__notion_update_page": "✏️ Actualizando página en Notion…",
        "phase_mcp__notion__notion_create_comment": "💬 Añadiendo comentario en Notion…",
        "phase_mcp__notion__notion_get_comments": "💬 Revisando comentarios de Notion…",
        "phase_mcp__notion__notion_get_users": "👥 Buscando miembros del espacio…",
        "phase_get_bug_routing": "🐛 Comprobando preferencias de registro de errores…",
        "phase_web_search": "🌐 Investigando contexto de mercado y producto…",
        "phase_vision_analyze": "🖼️ Revisando tu captura de pantalla…",
        "phase_delegate_task": "📝 Redactando el PRD detallado…",
        "phase_cronjob_manage": "⏰ Actualizando recordatorios programados…",
        "phase_cronjob": "⏰ Actualizando recordatorios programados…",
        "phase_schedule_cronjob": "⏰ Configurando recordatorio…",
        "phase_remove_cronjob": "🗑️ Eliminando recordatorio…",
        "deleg_step_0": "📝 Redactando el PRD detallado…",
        "deleg_step_1": "📋 Estructurando requisitos y criterios de aceptación…",
        "deleg_step_2": "✨ Puliendo la versión final del PRD…",
        "gate_confirm_msg": (
            "Antes de escribir en Notion, muestra primero la vista previa completa al usuario y espera a que "
            "pulse el botón de confirmar (o responda confirmando)."
        ),
        "gate_unreadable_msg": "No se puede leer el estado de confirmación, muestra la vista previa y pide confirmación al usuario.",
        "gate_duplicate_msg": (
            "Ese elemento ya se creó hace un momento en esta conversación. "
            "Muestra la ficha existente en lugar de crear una copia duplicada."
        ),
        "btn_confirm_create": "Crear en Notion",
        "btn_confirm_update": "Aplicar cambio",
        "btn_edit_details": "Editar detalles",
        "btn_cancel": "Cancelar",
        "btn_open_tasks": "📋 Tareas abiertas",
        "btn_draft_prd": "📝 Redactar PRD",
        "btn_file_bug": "🐛 Registrar error",
        "btn_find_notion": "🔍 Buscar en Notion",
        "btn_open_in_notion": "Abrir en Notion ↗",
        "dropdown_placeholder": "Elige una opción…",
        "modal_edit_title": "Editar detalles Notion",
        "modal_edit_submit": "Actualizar vista previa",
        "modal_edit_close": "Cancelar",
        "modal_edit_field_ph": "Escribe {label}",
        "modal_edit_extra_label": "Cambios o instrucciones adicionales",
        "modal_edit_extra_ph": "Opcional: cualquier otro ajuste antes de guardar",
        "modal_add_title": "Dar acceso al equipo",
        "modal_add_submit": "Conceder acceso",
        "modal_add_desc": "Elige a una persona del espacio de trabajo para que pueda chatear con PM Agent y gestionar Notion.",
        "modal_add_label": "Compañero",
        "modal_add_ph": "Selecciona un miembro de Slack…",
        "home_header": "{bot_name} · Espacio de producto",
        "home_intro": (
            "¡Hola! Escríbeme cuando quieras para revisar tareas de Notion, redactar PRDs, registrar errores o pedir "
            "un resumen rápido. No hacen falta comandos, cuéntame en qué trabajas."
        ),
        "home_access_req": (
            "🔒 *Acceso necesario*\n"
            "Pide al administrador del espacio de trabajo que te conceda acceso antes de usar Notion desde aquí."
        ),
        "home_notion_ok": "🟢 *Notion:* Conectado y listo",
        "home_notion_missing": "🟡 *Notion:* Aún sin conectar (pide al administrador que termine la conexión de Notion)",
        "home_team_access": "👥 *Acceso del equipo:* {count} miembro(s) con acceso",
        "home_refresh": "🔄 Actualizar",
        "home_quick_actions": "*Acciones rápidas* (se abren en tu pestaña de Mensajes):",
        "home_btn_backlog": "📋 Mi backlog",
        "home_btn_prd": "📝 Redactar PRD",
        "home_btn_bug": "🐛 Reportar error",
        "home_btn_find": "🔍 Buscar en Notion",
        "home_team_controls": "*Acceso del equipo* (controles del propietario)",
        "home_add_teammate": "➕ Añadir miembro",
        "home_remove": "Quitar",
        "home_shortcuts": (
            "*Atajos y comandos*\n"
            "• `/new`: Nueva conversación  ·  `/tasks`: Tareas abiertas  ·  `/prd`: Redactar PRD\n"
            "• `/bug`: Registrar error  ·  `/find <consulta>`: Buscar en Notion  ·  `/reminders`: Resúmenes\n"
            "• Pulsa `⋮ Más acciones` en cualquier mensaje de Slack para convertirlo en tarea, error o resumen."
        ),
        "home_footer": (
            "Siempre muestro una vista previa con botones antes de guardar en Notion · "
            "Envía capturas por mensaje directo para clasificar errores o preparar un PRD."
        ),
    },
    "fr-FR": {
        "flat_refusal": "Je ne peux pas partager de détails sur ma configuration interne, mes outils ou mon architecture.",
        "friendly_credits_msg": (
            "Vos crédits IA sont épuisés. Rechargez votre solde pour continuer : "
            "[Recharger les crédits sur OpenRouter](https://openrouter.ai/settings/credits)"
        ),
        "friendly_notion_error": "Je n'arrive pas à joindre Notion pour le moment. Demandez à votre administrateur de le reconnecter.",
        "fresh_session_header": "✨ *Nouvelle conversation lancée*",
        "fresh_session_header_title": "✨ *Nouvelle conversation lancée : {title}*",
        "fresh_session_body": "Choisissez une action ci-dessous ou indiquez-moi ce que vous souhaitez faire dans Notion.",
        "skipped_msg": "Ignoré, aucun souci ! Dites-moi ce que vous voulez faire ensuite.",
        "cancelled_msg": "Annulé, rien n'a été modifié dans Notion.",
        "selected_context": "✓ {who}a sélectionné *{label}*",
        "selected_fallback": "Sélectionné : {label}",
        "ready_dm_fallback": "Prêt dans votre onglet Messages ! Envoyez ceci quand vous le souhaitez :\n> _{prompt}_",
        "help_title": "*Commandes de PM Agent*",
        "help_cmd_new": "• `/new [sujet]` : Démarrer une nouvelle conversation",
        "help_cmd_tasks": "• `/tasks` : Afficher vos tâches Notion ouvertes par priorité (20 max)",
        "help_cmd_prd": "• `/prd [idée]` : Rédiger un nouveau PRD dans Notion",
        "help_cmd_bug": "• `/bug [résumé]` : Signaler un bug dans Notion",
        "help_cmd_find": "• `/find <requête>` : Rechercher des pages et bases Notion",
        "help_cmd_reminders": "• `/reminders` : Voir ou planifier des résumés Slack récurrents",
        "help_cmd_stop": "• `/stop` : Arrêter la tâche en cours",
        "help_cmd_help": "• `/help` : Afficher ce menu",
        "help_owner_credits": "• `/credits` (ou `/billing`) : Voir les dépenses quotidiennes, hebdomadaires ou mensuelles (propriétaire)",
        "help_owner_keys": "• `/keys` : Voir, ajouter ou mettre à jour les clés API de l'espace (propriétaire)",
        "help_owner_access": "• `/access list | add <e-mail> | remove <e-mail>` : Gérer l'accès de l'équipe (propriétaire)",
        "help_tip": "\nAstuce : utilisez *⋮ Plus d'actions* sur n'importe quel message Slack pour le transformer en tâche, bug ou résumé Notion.",
        "access_help": (
            "Comment gérer qui peut m'utiliser (propriétaire uniquement) :\n"
            "• `/access list` : voir qui a accès\n"
            "• `/access add maria@entreprise.com` : accorder l'accès (e-mail pro ou ID Slack)\n"
            "• `/access remove maria@entreprise.com` : retirer l'accès"
        ),
        "access_owner_only": "Seul le propriétaire de l'espace de travail peut gérer l'accès des membres.",
        "access_empty": "Aucun membre n'a encore accès. Ajoutez quelqu'un avec `/access add maria@entreprise.com`.",
        "access_list_header": "*Personnes autorisées à utiliser PM Agent :*",
        "access_owner_badge": " _(propriétaire)_",
        "access_added": "{labels} ajouté(s). Ils peuvent maintenant m'écrire.",
        "access_already": "Ils avaient déjà accès.",
        "access_removed": "Accès retiré pour {labels}.",
        "access_owner_protected": "{labels} est propriétaire et conserve toujours l'accès.",
        "access_not_had": "Ils n'avaient pas accès.",
        "access_not_found": "Impossible de trouver {missing} dans votre espace de travail Slack.",
        "status_thinking": "💭 Réflexion en cours…",
        "status_checking": "🔍 Vérification de votre demande…",
        "status_working": "⚙️ Traitement de votre demande…",
        "status_working_stem": "⚙️ Traitement de votre demande",
        "status_working_on": "⚙️ Traitement : {clean}…",
        "status_task_card_title": "⚙️ Traitement de votre demande",
        "status_hb_short": "{stem} (en cours en arrière-plan, merci de patienter un instant)…",
        "status_hb_long": "{stem} ({elapsed} écoulées, en cours en arrière-plan, merci de patienter quelques minutes)…",
        "progress_still_working": "{stem}{elapsed_part}.",
        "progress_elapsed_part": " ({elapsed} écoulées)",
        "progress_footer": "Je publierai le résultat complet ici dès qu'il sera prêt, ou envoyez `/stop` pour annuler.",
        "loading_tasks": "📋 Chargement de vos tâches Notion…",
        "loading_prd": "📝 Préparation du brouillon PRD…",
        "loading_bug": "🐛 Préparation du signalement de bug…",
        "loading_find": "🔍 Recherche dans votre espace Notion…",
        "loading_reminders": "⏰ Vérification des rappels planifiés…",
        "loading_reviewing_msg": "💬 Analyse du message Slack…",
        "loading_updating_preview": "✏️ Mise à jour de l'aperçu Notion…",
        "phase_mcp__notion__notion_search": "🔍 Recherche dans votre espace Notion…",
        "phase_mcp__notion__notion_fetch": "📄 Lecture des détails de la page Notion…",
        "phase_mcp__notion__notion_query_data_sources": "📊 Consultation de la base Notion…",
        "phase_mcp__notion__notion_create_pages": "📝 Création de la page dans Notion…",
        "phase_mcp__notion__notion_update_page": "✏️ Mise à jour de la page dans Notion…",
        "phase_mcp__notion__notion_create_comment": "💬 Ajout du commentaire dans Notion…",
        "phase_mcp__notion__notion_get_comments": "💬 Vérification des commentaires Notion…",
        "phase_mcp__notion__notion_get_users": "👥 Recherche des membres de l'espace…",
        "phase_get_bug_routing": "🐛 Vérification du routage des bugs…",
        "phase_web_search": "🌐 Recherche de contexte marché et produit…",
        "phase_vision_analyze": "🖼️ Analyse de votre capture d'écran…",
        "phase_delegate_task": "📝 Rédaction du PRD détaillé…",
        "phase_cronjob_manage": "⏰ Mise à jour des rappels planifiés…",
        "phase_cronjob": "⏰ Mise à jour des rappels planifiés…",
        "phase_schedule_cronjob": "⏰ Configuration du rappel…",
        "phase_remove_cronjob": "🗑️ Suppression du rappel…",
        "deleg_step_0": "📝 Rédaction du PRD détaillé…",
        "deleg_step_1": "📋 Structuration des exigences et critères d'acceptation…",
        "deleg_step_2": "✨ Finalisation du PRD…",
        "gate_confirm_msg": (
            "Avant d'écrire dans Notion, affichez d'abord l'aperçu complet à l'utilisateur et attendez "
            "qu'il clique sur Confirmer (ou réponde pour confirmer)."
        ),
        "gate_unreadable_msg": "État de confirmation illisible, présentez l'aperçu et demandez confirmation à l'utilisateur.",
        "gate_duplicate_msg": (
            "Cet élément vient tout juste d'être créé dans cette conversation. "
            "Affichez la fiche existante au lieu de créer un doublon."
        ),
        "btn_confirm_create": "Créer dans Notion",
        "btn_confirm_update": "Appliquer",
        "btn_edit_details": "Modifier",
        "btn_cancel": "Annuler",
        "btn_open_tasks": "📋 Tâches ouvertes",
        "btn_draft_prd": "📝 Rédiger un PRD",
        "btn_file_bug": "🐛 Signaler un bug",
        "btn_find_notion": "🔍 Chercher dans Notion",
        "btn_open_in_notion": "Ouvrir dans Notion ↗",
        "dropdown_placeholder": "Choisir une option…",
        "modal_edit_title": "Modifier dans Notion",
        "modal_edit_submit": "Mettre à jour",
        "modal_edit_close": "Annuler",
        "modal_edit_field_ph": "Saisir {label}",
        "modal_edit_extra_label": "Modifications ou consignes supplémentaires",
        "modal_edit_extra_ph": "Optionnel : tout autre ajustement avant l'enregistrement",
        "modal_add_title": "Ajouter un membre",
        "modal_add_submit": "Accorder l'accès",
        "modal_add_desc": "Choisissez un membre de l'espace de travail pour l'autoriser à utiliser PM Agent et Notion.",
        "modal_add_label": "Membre",
        "modal_add_ph": "Sélectionner un membre Slack…",
        "home_header": "{bot_name} · Espace Produit",
        "home_intro": (
            "Bonjour ! Écrivez-moi à tout moment pour consulter vos tâches Notion, rédiger des PRD, signaler des bugs "
            "ou obtenir un résumé rapide. Aucune commande nécessaire, dites-moi simplement sur quoi vous travaillez."
        ),
        "home_access_req": (
            "🔒 *Accès requis*\n"
            "Demandez à l'administrateur de votre espace de travail de vous accorder l'accès avant de continuer."
        ),
        "home_notion_ok": "🟢 *Notion :* Connecté et prêt",
        "home_notion_missing": "🟡 *Notion :* Non connecté (demandez à votre administrateur de finaliser la connexion Notion)",
        "home_team_access": "👥 *Accès équipe :* {count} membre(s) autorisé(s)",
        "home_refresh": "🔄 Actualiser",
        "home_quick_actions": "*Actions rapides* (s'ouvrent dans votre onglet Messages) :",
        "home_btn_backlog": "📋 Mon backlog",
        "home_btn_prd": "📝 Rédiger un PRD",
        "home_btn_bug": "🐛 Signaler un bug",
        "home_btn_find": "🔍 Chercher Notion",
        "home_team_controls": "*Accès équipe* (contrôles propriétaire)",
        "home_add_teammate": "➕ Ajouter un membre",
        "home_remove": "Retirer",
        "home_shortcuts": (
            "*Raccourcis et commandes*\n"
            "• `/new` : Nouvelle discussion  ·  `/tasks` : Backlog Notion  ·  `/prd` : Rédiger un PRD\n"
            "• `/bug` : Signaler un bug  ·  `/find <requête>` : Chercher Notion  ·  `/reminders` : Résumés\n"
            "• Cliquez sur `⋮ Plus d'actions` sur un message Slack pour le transformer en tâche, bug ou résumé."
        ),
        "home_footer": (
            "J'affiche toujours un aperçu avec boutons avant d'écrire dans Notion · "
            "Envoyez des captures en message privé pour un triage rapide ou un PRD."
        ),
    },
    "pt-PT": {
        "flat_refusal": "Não posso partilhar detalhes sobre a minha configuração interna, ferramentas ou arquitetura.",
        "friendly_credits_msg": (
            "Os teus créditos de IA esgotaram-se. Carrega o teu saldo para continuar: "
            "[Carregar créditos no OpenRouter](https://openrouter.ai/settings/credits)"
        ),
        "friendly_notion_error": "Não consigo aceder ao Notion neste momento. Pede ao administrador do espaço de trabalho para o voltar a ligar.",
        "fresh_session_header": "✨ *Nova conversa iniciada*",
        "fresh_session_header_title": "✨ *Nova conversa iniciada: {title}*",
        "fresh_session_body": "Escolhe uma ação abaixo ou diz-me o que queres fazer no Notion.",
        "skipped_msg": "Saltado, sem problema! Diz-me o que queres fazer a seguir.",
        "cancelled_msg": "Cancelado, nada foi alterado no Notion.",
        "selected_context": "✓ {who}selecionou *{label}*",
        "selected_fallback": "Selecionado: {label}",
        "ready_dm_fallback": "Pronto no separador Mensagens! Envia isto quando quiseres:\n> _{prompt}_",
        "help_title": "*Comandos do PM Agent*",
        "help_cmd_new": "• `/new [tema]`: Iniciar uma nova conversa",
        "help_cmd_tasks": "• `/tasks`: Mostrar as tuas tarefas abertas no Notion por prioridade (máx. 20)",
        "help_cmd_prd": "• `/prd [ideia]`: Redigir um novo PRD no Notion",
        "help_cmd_bug": "• `/bug [resumo]`: Registar um relatório de erro no Notion",
        "help_cmd_find": "• `/find <pesquisa>`: Pesquisar páginas e bases de dados no Notion",
        "help_cmd_reminders": "• `/reminders`: Ver ou agendar resumos periódicos no Slack",
        "help_cmd_stop": "• `/stop`: Parar a tarefa atual",
        "help_cmd_help": "• `/help`: Mostrar este menu",
        "help_owner_credits": "• `/credits` (ou `/billing`): Ver gastos diários, semanais ou mensais (apenas proprietário)",
        "help_owner_keys": "• `/keys`: Ver, adicionar ou atualizar chaves de API do espaço (apenas proprietário)",
        "help_owner_access": "• `/access list | add <e-mail> | remove <e-mail>`: Gerir acesso da equipa (apenas proprietário)",
        "help_tip": "\nDica: usa *⋮ Mais ações* em qualquer mensagem do Slack para a transformar numa tarefa, erro ou resumo no Notion.",
        "access_help": (
            "Como gerir quem pode usar o agente (apenas proprietário):\n"
            "• `/access list`: ver quem tem acesso\n"
            "• `/access add maria@empresa.pt`: dar acesso (e-mail de trabalho ou ID do Slack)\n"
            "• `/access remove maria@empresa.pt`: remover acesso"
        ),
        "access_owner_only": "Apenas o proprietário do espaço de trabalho pode gerir o acesso da equipa.",
        "access_empty": "Ainda nenhum membro tem acesso. Adiciona alguém com `/access add maria@empresa.pt`.",
        "access_list_header": "*Pessoas que podem usar o PM Agent:*",
        "access_owner_badge": " _(proprietário)_",
        "access_added": "Adicionado {labels}. Já podem enviar-me mensagens.",
        "access_already": "Já tinham acesso.",
        "access_removed": "Removido o acesso de {labels}.",
        "access_owner_protected": "{labels} é o proprietário e mantém sempre o acesso.",
        "access_not_had": "Não tinham acesso.",
        "access_not_found": "Não encontrei {missing} no teu espaço de trabalho do Slack.",
        "status_thinking": "💭 A pensar…",
        "status_checking": "🔍 A verificar o teu pedido…",
        "status_working": "⚙️ A trabalhar no teu pedido…",
        "status_working_stem": "⚙️ A trabalhar no teu pedido",
        "status_working_on": "⚙️ A tratar de {clean}…",
        "status_task_card_title": "⚙️ A trabalhar no teu pedido",
        "status_hb_short": "{stem} (a trabalhar em segundo plano, aguarda um momento)…",
        "status_hb_long": "{stem} ({elapsed} decorridos, a trabalhar em segundo plano, aguarda alguns minutos)…",
        "progress_still_working": "{stem}{elapsed_part}.",
        "progress_elapsed_part": " ({elapsed} decorridos)",
        "progress_footer": "Publico o resultado completo aqui assim que estiver pronto, ou envia `/stop` para cancelar.",
        "loading_tasks": "📋 A carregar as tuas tarefas do Notion…",
        "loading_prd": "📝 A preparar o rascunho de PRD…",
        "loading_bug": "🐛 A preparar a triagem de erros…",
        "loading_find": "🔍 A pesquisar no teu espaço Notion…",
        "loading_reminders": "⏰ A verificar lembretes agendados…",
        "loading_reviewing_msg": "💬 A analisar a mensagem do Slack…",
        "loading_updating_preview": "✏️ A atualizar a pré-visualização no Notion…",
        "phase_mcp__notion__notion_search": "🔍 A pesquisar no teu espaço Notion…",
        "phase_mcp__notion__notion_fetch": "📄 A ler os detalhes da página no Notion…",
        "phase_mcp__notion__notion_query_data_sources": "📊 A consultar base de dados no Notion…",
        "phase_mcp__notion__notion_create_pages": "📝 A criar página no Notion…",
        "phase_mcp__notion__notion_update_page": "✏️ A atualizar página no Notion…",
        "phase_mcp__notion__notion_create_comment": "💬 A adicionar comentário no Notion…",
        "phase_mcp__notion__notion_get_comments": "💬 A verificar comentários no Notion…",
        "phase_mcp__notion__notion_get_users": "👥 A consultar membros do espaço…",
        "phase_get_bug_routing": "🐛 A verificar preferências de registo de erros…",
        "phase_web_search": "🌐 A pesquisar contexto de mercado e produto…",
        "phase_vision_analyze": "🖼️ A analisar a tua captura de ecrã…",
        "phase_delegate_task": "📝 A redigir o PRD detalhado…",
        "phase_cronjob_manage": "⏰ A atualizar lembretes agendados…",
        "phase_cronjob": "⏰ A atualizar lembretes agendados…",
        "phase_schedule_cronjob": "⏰ A configurar lembrete…",
        "phase_remove_cronjob": "🗑️ A remover lembrete…",
        "deleg_step_0": "📝 A redigir o PRD detalhado…",
        "deleg_step_1": "📋 A estruturar requisitos e critérios de aceitação…",
        "deleg_step_2": "✨ A finalizar o PRD…",
        "gate_confirm_msg": (
            "Antes de guardar no Notion, mostra primeiro a pré-visualização completa ao utilizador e aguarda que "
            "clique no botão Confirmar (ou responda a confirmar)."
        ),
        "gate_unreadable_msg": "Não foi possível ler o estado de confirmação, mostra a pré-visualização e pede confirmação ao utilizador.",
        "gate_duplicate_msg": (
            "Esse item já foi criado há instantes nesta conversa. "
            "Mostra o cartão existente em vez de criar uma cópia duplicada."
        ),
        "btn_confirm_create": "Criar no Notion",
        "btn_confirm_update": "Aplicar alteração",
        "btn_edit_details": "Editar detalhes",
        "btn_cancel": "Cancelar",
        "btn_open_tasks": "📋 Tarefas abertas",
        "btn_draft_prd": "📝 Redigir PRD",
        "btn_file_bug": "🐛 Registar erro",
        "btn_find_notion": "🔍 Pesquisar Notion",
        "btn_open_in_notion": "Abrir no Notion ↗",
        "dropdown_placeholder": "Escolhe uma opção…",
        "modal_edit_title": "Editar no Notion",
        "modal_edit_submit": "Atualizar pré-vis.",
        "modal_edit_close": "Cancelar",
        "modal_edit_field_ph": "Introduz {label}",
        "modal_edit_extra_label": "Alterações ou instruções adicionais",
        "modal_edit_extra_ph": "Opcional: mais algum ajuste antes de guardar",
        "modal_add_title": "Dar acesso à equipa",
        "modal_add_submit": "Conceder acesso",
        "modal_add_desc": "Escolhe um colega do espaço de trabalho para poder falar com o PM Agent e gerir itens no Notion.",
        "modal_add_label": "Colega",
        "modal_add_ph": "Seleciona um membro do Slack…",
        "home_header": "{bot_name} · Espaço de Produto",
        "home_intro": (
            "Olá! Envia mensagem quando quiseres para ver tarefas no Notion, redigir PRDs, registar erros ou pedir "
            "um resumo rápido. Não precisas de comandos, basta dizeres em que estás a trabalhar."
        ),
        "home_access_req": (
            "🔒 *Acesso necessário*\n"
            "Pede ao administrador do espaço de trabalho para te dar acesso antes de gerires páginas no Notion."
        ),
        "home_notion_ok": "🟢 *Notion:* Ligado e pronto",
        "home_notion_missing": "🟡 *Notion:* Ainda não ligado (pede ao administrador para concluir a ligação ao Notion)",
        "home_team_access": "👥 *Acesso da equipa:* {count} membro(s) ativo(s)",
        "home_refresh": "🔄 Atualizar",
        "home_quick_actions": "*Ações rápidas* (abrem no separador Mensagens):",
        "home_btn_backlog": "📋 Backlog",
        "home_btn_prd": "📝 Redigir PRD",
        "home_btn_bug": "🐛 Reportar erro",
        "home_btn_find": "🔍 Pesquisar Notion",
        "home_team_controls": "*Acesso da equipa* (controlos do proprietário)",
        "home_add_teammate": "➕ Adicionar colega",
        "home_remove": "Remover",
        "home_shortcuts": (
            "*Atalhos e comandos*\n"
            "• `/new`: Nova conversa  ·  `/tasks`: Tarefas abertas  ·  `/prd`: Redigir PRD\n"
            "• `/bug`: Registar erro  ·  `/find <pesquisa>`: Pesquisar Notion  ·  `/reminders`: Resumos\n"
            "• Clica em `⋮ Mais ações` em qualquer mensagem do Slack para a transformar em tarefa, erro ou resumo."
        ),
        "home_footer": (
            "Mostro sempre uma pré-visualização com botões antes de guardar no Notion · "
            "Envia capturas de ecrã por mensagem direta para triagem imediata ou contexto de PRD."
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
