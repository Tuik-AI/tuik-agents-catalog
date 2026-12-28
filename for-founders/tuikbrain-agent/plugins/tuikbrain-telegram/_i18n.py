"""4-language i18n helper for tuikbrain-telegram (en-US, es-ES, fr-FR, pt-PT)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

SUPPORTED_LANGS: tuple[str, ...] = ("en-US", "es-ES", "fr-FR", "pt-PT")
DEFAULT_LANG = "en-US"
PROFILE_DIR = Path(__file__).resolve().parents[2]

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
        "welcome_back": (
            "🧠 **Hey, welcome back to your Second Brain!**\n\n"
            "Drop a note, hold the mic for a voice memo, forward a screenshot, or ask about anything you've saved before. "
            "I'll organize it and keep track of your follow-ups automatically.\n\n"
            "Want to connect Gmail, Calendar, Notion, or Slack, or get a quick brief? Just ask in plain words anytime (or type /help for shortcuts)."
        ),
        "welcome_starter": (
            "🧠 **Hey, welcome to your Second Brain!**\n\n"
            "I'm here to remember the things you don't want to keep in your head, from quick voice notes and meeting notes to screenshots, contacts, and open follow-ups.\n\n"
            "Just message me like you'd text yourself, or tap one of the quick starts below."
        ),
        "help_text": (
            "🧠 **Tuik Brain Shortcuts**\n\n"
            "You can always just talk to me in plain words. If you like quick commands, here are the ones available:\n"
            "• /new: Start a fresh conversation\n"
            "• /summary: Daily summary of synced notes, meetings & follow-ups\n"
            "• /search: Search notes, meetings, contacts & images\n"
            "• /loops: View your open follow-ups and commitments\n"
            "• /reminders: View, pause, or remove your personal scheduled reminders (up to 5)\n"
            "• /revert: Undo your last save, edit, archive, or follow-up update (alias: /undo)\n"
            "• /sync: Sync your connected apps and notes right now\n"
            "• /customize: View or customize your brain categories\n"
            "• /connect: Connect Granola, Notion, Fireflies, Google, Outlook, Slack & more\n"
            "• /labels: View or rename labels on your connected apps & accounts\n"
            "• /credits: View daily, weekly, or monthly spend & OpenRouter billing (alias: /billing)"
        ),
        "voice_starter_prompt": (
            "🎙️ Hold the mic button right now and tell me one thing on your mind. "
            "I'll transcribe it, pull out any follow-ups, and save it for you."
        ),
        "new_session_prefix": "✨ **Fresh conversation started",
        "new_session_header": "✨ **Fresh conversation started**",
        "new_session_header_titled": "✨ **Fresh conversation started: {title}**",
        "new_session_body": (
            "Your saved notes, meetings, contacts, and reminders are right where you left them.\n\n"
            "Send a note, voice memo, photo, or question anytime."
        ),
        "stopped": "⏹️ Stopped.",
        "white_label_deflection": (
            "I'm your Tuik Brain assistant, designed to help you capture, organize, connect, and recall "
            "your notes, meetings, follow-ups, contacts, and media."
        ),
        "credits_openrouter": (
            "💳 **AI Credits Needed**\n\n"
            "Your AI model credits on OpenRouter ran out or hit a spending limit. Add credits or raise the limit, then try again:\n"
            "• [Top Up OpenRouter]({or_topup})\n"
            "• [OpenRouter Keys]({or_keys})"
        ),
        "credits_composio": (
            "💳 **App Integration Credits Needed**\n\n"
            "Your app-integration credits are currently exhausted. Top up your Composio plan and try again:\n"
            "• [Manage Composio Billing]({composio_topup})"
        ),
        "credits_treg": (
            "💳 **Web Research Credits Needed**\n\n"
            "Your web-research credits (treg.to) are currently exhausted. Top up and try again:\n"
            "• [Top Up treg.to]({treg_topup})"
        ),
        "key_issue_openrouter": (
            "🔑 **AI Model Key Issue**\n\n"
            "My AI model API key appears invalid, expired, or revoked. Check your OpenRouter key settings and try again:\n"
            "• [OpenRouter Keys]({or_keys})"
        ),
        "rate_limited": "⏳ My AI service is briefly rate-limited right now. Give it a few seconds and send that again!",
        "snag_temp": (
            "Something hit a temporary snag on my side just now, and nothing was lost. "
            "Please try again in a moment, or tell me what you need and I'll check right away."
        ),
        "snag_cli": "That didn't go through cleanly just now, and nothing was lost. Please try again in a moment.",
        "network_busy": "The service is temporarily unreachable or busy right now. Please try again in a moment.",
        "generic_error": "Something went wrong just now. Please try again in a moment.",
        "tap_button_link": "Tap the button below to open the link.",
        "fallback_steps": (
            "⏳ Checking your brain…",
            "🔎 Pulling notes & recent context…",
            "✍️ Putting the answer together…",
        ),
        "tool_phases": {
            "brain_search": "🔎 Searching your saved notes…",
            "brain_remember": "🧠 Saving to your Second Brain…",
            "brain_capture_voice": "🧠 Saving your voice note…",
            "brain_summary": "📋 Summarizing your Second Brain…",
            "brain_weekly_review": "📋 Building your weekly review…",
            "brain_connections": "🕸️ Finding connections across your notes…",
            "brain_loops": "✅ Checking your open follow-ups…",
            "brain_sync": "🔄 Syncing your connected apps…",
            "brain_connect": "🔌 Checking your app connections…",
            "brain_edit": "✏️ Updating your note…",
            "brain_append": "✏️ Adding to your note…",
        },
        "heartbeat_default_stem": "Checking your brain",
        "heartbeat_short": "{stem} (working in the background, please wait a moment)…",
        "heartbeat_long": "{stem} ({elapsed} elapsed, working in the background, please wait a few minutes)…",
        "btn_starter_connect": "🔗 Connect Gmail & Calendar",
        "btn_starter_voice": "🎙️ Try a 10-sec Voice Note",
        "btn_starter_tz": "🌍 Set My Timezone",
        "btn_connect_apps": "🔗 Connect Apps",
        "btn_edit_labels": "✏️ Edit Labels",
        "btn_sync_now": "🔄 Sync Now",
        "btn_back_apps": "⬅️ Back to Connected Apps",
        "btn_cancel": "✖️ Cancel",
        "btn_edit_another_label": "✏️ Edit Another Label",
        "btn_back_to_apps": "🔌 Back to Apps",
        "btn_custom_tz": "✏️ Custom City / UTC",
        "btn_done_prefix": "✅ Done: ",
        "btn_pause_prefix": "⏸️ Pause ",
        "btn_resume_prefix": "▶️ Resume ",
        "btn_remove": "🗑 Remove",
        "tz_picker": (
            "🌍 **Choose Your Timezone**\n\n"
            "Pick your region below so daily summaries and scheduled reminders arrive at the right local time:"
        ),
        "tz_custom_prompt": (
            "🌍 **Enter Your Timezone**\n\n"
            "Send your city, IANA zone, or UTC offset in your next message, for example:\n"
            "• `New York`, `London`, `Berlin`, `Dubai`, `Singapore`, `Tokyo`\n"
            "• `America/Toronto`, `Asia/Kolkata`, `UTC+2`, or `UTC-5`\n\n"
            "Or tap Cancel to keep your current schedule."
        ),
        "tz_updated_header": "✅ **Timezone Updated**",
        "tz_updated_count": "Updated {count} schedule(s) to follow **{tz}**.",
        "tz_updated_saved": "Saved **{tz}** for your schedules.",
        "tz_updated_tail": "Your daily summary and scheduled reminders will now arrive in your local time.",
        "tz_cancelled": "👍 Cancelled, timezone unchanged.",
        "tz_unrecognized": (
            "⚠️ I couldn't recognize that timezone. Try a major city like `London` or `New York`, "
            "an IANA zone like `America/New_York`, or `UTC+2` (or say `cancel`)."
        ),
        "oauth_cancelled": "👍 No problem, cancelled **{label}** setup.",
        "label_cancelled": "👍 Cancelled, account label unchanged.",
        "search_usage": "🔍 Usage: `/search <topic, person, company, or meeting>`",
        "search_no_match_prefix": "🔍 **No saved notes matched ",
        "search_no_match": (
            "🔍 **No saved notes matched '{query}'**\n\n"
            "Send me a quick note or voice memo to save it, "
            "or tap **Connect Apps** below to sync your tools."
        ),
        "loops_caught_up": "✅ You're all caught up, no open follow-ups!",
        "loops_header_prefix": "✅ **Open Follow-Ups",
        "loops_header": "✅ **Open Follow-Ups ({count}):**\n",
        "loops_mine": "🤝 **Your Promises**",
        "loops_theirs": "⏳ **Waiting on Others**",
        "loops_tap_hint": "\nTap a button below to mark one done (or use `/loops done <id>`).",
        "sync_complete_indexed": "🔄 **Sync complete!** Updated {count} note(s).",
        "sync_complete_added": "🔄 **Sync complete!** Imported {count} new note(s).",
        "sync_issues_prefix": "⚠️ **Sync finished with issues",
        "sync_issues_footer": "\nTap a button below to reconnect or top up.",
        "reminders_header_prefix": "⏰ **Scheduled Reminders**",
        "reminders_empty": (
            "⏰ **Scheduled Reminders** (0/{max_crons} active)\n\n"
            "You don't have any personal reminders yet.\n"
            'Ask naturally, e.g. *"Every Friday at 9am send me a weekly follow-ups recap"*.'
        ),
        "reminders_header": "⏰ **Scheduled Reminders** ({active}/{max_crons} active · {total} total)\n",
        "reminders_status_active": "Active",
        "reminders_status_paused": "Paused",
        "reminders_tap_hint": "\nTap a button below to pause, resume, or remove a reminder.",
        "cb_not_authorized": "Not authorized.",
        "cb_cancelled": "Cancelled.",
        "cb_cancelled_removal": "👍 Cancelled, nothing was removed.",
        "cb_cancelled_action": "👍 Cancelled, nothing was sent or changed.",
        "cb_already_expired": "👍 Already expired or cancelled, nothing was changed.",
        "cb_expired_confirm": "Confirmation expired. Ask again if you still want to proceed.",
        "cb_error": "Something went wrong. Please try again.",
        "cb_not_saved": "Not saved.",
        "cb_executing": "Executing approved action…",
        "cb_action_done": "✅ Done: **{summary}**",
        "cb_action_failed": "⚠️ Couldn't complete that action: {err}",
    },
    "es-ES": {
        "welcome_back": (
            "🧠 **¡Hola, bienvenido de nuevo a tu Segundo Cerebro!**\n\n"
            "Envía una nota, mantén pulsado el micrófono para una nota de voz, reenvía una captura o pregunta por cualquier cosa que hayas guardado antes. "
            "Lo organizaré y haré seguimiento de tus tareas pendientes automáticamente.\n\n"
            "¿Quieres conectar Gmail, Calendar, Notion o Slack, o ver un resumen rápido? Pídemelo con total naturalidad (o escribe /help para ver los atajos)."
        ),
        "welcome_starter": (
            "🧠 **¡Hola, bienvenido a tu Segundo Cerebro!**\n\n"
            "Estoy aquí para recordar todo lo que no quieres llevar en la cabeza, desde notas de voz rápidas y reuniones hasta capturas, contactos y seguimientos pendientes.\n\n"
            "Escríbeme como si te enviaras un mensaje a ti mismo o pulsa uno de los accesos rápidos de abajo."
        ),
        "help_text": (
            "🧠 **Atajos de Tuik Brain**\n\n"
            "Siempre puedes hablarme con normalidad. Si prefieres comandos rápidos, aquí tienes los disponibles:\n"
            "• /new: Empezar una conversación nueva\n"
            "• /summary: Resumen diario de notas sincronizadas, reuniones y seguimientos\n"
            "• /search: Buscar notas, reuniones, contactos e imágenes\n"
            "• /loops: Ver tus compromisos y seguimientos abiertos\n"
            "• /reminders: Ver, pausar o eliminar tus recordatorios personales (hasta 5)\n"
            "• /revert: Deshacer el último guardado, edición, archivo o cambio (alias: /undo)\n"
            "• /sync: Sincronizar ahora tus aplicaciones y notas conectadas\n"
            "• /customize: Ver o personalizar las categorías de tu cerebro\n"
            "• /connect: Conectar Granola, Notion, Fireflies, Google, Outlook, Slack y más\n"
            "• /labels: Ver o renombrar etiquetas de tus cuentas conectadas\n"
            "• /credits: Ver el gasto diario, semanal o mensual y tu saldo de OpenRouter (alias: /billing)"
        ),
        "voice_starter_prompt": (
            "🎙️ Mantén pulsado el micrófono ahora mismo y cuéntame algo que tengas en mente. "
            "Lo transcribiré, extraeré los seguimientos pendientes y lo guardaré por ti."
        ),
        "new_session_prefix": "✨ **Nueva conversación iniciada",
        "new_session_header": "✨ **Nueva conversación iniciada**",
        "new_session_header_titled": "✨ **Nueva conversación iniciada: {title}**",
        "new_session_body": (
            "Tus notas guardadas, reuniones, contactos y recordatorios siguen intactos.\n\n"
            "Envía una nota, nota de voz, foto o pregunta cuando quieras."
        ),
        "stopped": "⏹️ Detenido.",
        "white_label_deflection": (
            "Soy tu asistente de Tuik Brain, pensado para ayudarte a capturar, organizar, conectar y recordar "
            "tus notas, reuniones, seguimientos, contactos y archivos."
        ),
        "credits_openrouter": (
            "💳 **Necesitas créditos de IA**\n\n"
            "Se han agotado tus créditos de OpenRouter o has alcanzado tu límite de gasto. Recarga saldo o amplía el límite e inténtalo de nuevo:\n"
            "• [Recargar OpenRouter]({or_topup})\n"
            "• [Claves de OpenRouter]({or_keys})"
        ),
        "credits_composio": (
            "💳 **Necesitas créditos de integraciones**\n\n"
            "Se han agotado tus créditos de integración de aplicaciones. Recarga tu plan de Composio e inténtalo de nuevo:\n"
            "• [Gestionar facturación de Composio]({composio_topup})"
        ),
        "credits_treg": (
            "💳 **Necesitas créditos de investigación web**\n\n"
            "Se han agotado tus créditos de investigación (treg.to). Recarga saldo e inténtalo de nuevo:\n"
            "• [Recargar treg.to]({treg_topup})"
        ),
        "key_issue_openrouter": (
            "🔑 **Problema con la clave de IA**\n\n"
            "La clave API del modelo de IA parece inválida, caducada o revocada. Revisa tu clave en OpenRouter e inténtalo de nuevo:\n"
            "• [Claves de OpenRouter]({or_keys})"
        ),
        "rate_limited": "⏳ El servicio de IA tiene un límite temporal de solicitudes ahora mismo. Espera unos segundos y vuelve a enviarlo.",
        "snag_temp": (
            "Ha ocurrido un pequeño contratiempo temporal de mi lado y no se ha perdido nada. "
            "Inténtalo de nuevo en un momento o dime qué necesitas y lo reviso enseguida."
        ),
        "snag_cli": "No se pudo completar justo ahora, pero no se ha perdido nada. Inténtalo de nuevo en un momento.",
        "network_busy": "El servicio está temporalmente ocupado o inaccesible. Inténtalo de nuevo en un momento.",
        "generic_error": "Algo ha fallado justo ahora. Inténtalo de nuevo en un momento.",
        "tap_button_link": "Pulsa el botón de abajo para abrir el enlace.",
        "fallback_steps": (
            "⏳ Revisando tu cerebro…",
            "🔎 Recuperando notas y contexto reciente…",
            "✍️ Preparando la respuesta…",
        ),
        "tool_phases": {
            "brain_search": "🔎 Buscando en tus notas guardadas…",
            "brain_remember": "🧠 Guardando en tu Segundo Cerebro…",
            "brain_capture_voice": "🧠 Guardando tu nota de voz…",
            "brain_summary": "📋 Resumiendo tu Segundo Cerebro…",
            "brain_weekly_review": "📋 Preparando tu revisión semanal…",
            "brain_connections": "🕸️ Buscando conexiones entre tus notas…",
            "brain_loops": "✅ Revisando tus seguimientos pendientes…",
            "brain_sync": "🔄 Sincronizando tus aplicaciones conectadas…",
            "brain_connect": "🔌 Comprobando tus conexiones…",
            "brain_edit": "✏️ Actualizando tu nota…",
            "brain_append": "✏️ Añadiendo información a tu nota…",
        },
        "heartbeat_default_stem": "Revisando tu cerebro",
        "heartbeat_short": "{stem} (trabajando en segundo plano, espera un momento)…",
        "heartbeat_long": "{stem} ({elapsed} transcurridos, trabajando en segundo plano, espera unos minutos)…",
        "btn_starter_connect": "🔗 Conectar Gmail y Calendar",
        "btn_starter_voice": "🎙️ Probar nota de voz de 10 s",
        "btn_starter_tz": "🌍 Elegir mi zona horaria",
        "btn_connect_apps": "🔗 Conectar apps",
        "btn_edit_labels": "✏️ Editar etiquetas",
        "btn_sync_now": "🔄 Sincronizar ahora",
        "btn_back_apps": "⬅️ Volver a apps conectadas",
        "btn_cancel": "✖️ Cancelar",
        "btn_edit_another_label": "✏️ Editar otra etiqueta",
        "btn_back_to_apps": "🔌 Volver a apps",
        "btn_custom_tz": "✏️ Ciudad / UTC personalizada",
        "btn_done_prefix": "✅ Hecho: ",
        "btn_pause_prefix": "⏸️ Pausar ",
        "btn_resume_prefix": "▶️ Reanudar ",
        "btn_remove": "🗑 Eliminar",
        "tz_picker": (
            "🌍 **Elige tu zona horaria**\n\n"
            "Selecciona tu región abajo para que los resúmenes diarios y recordatorios lleguen a tu hora local:"
        ),
        "tz_custom_prompt": (
            "🌍 **Introduce tu zona horaria**\n\n"
            "Envía tu ciudad, zona IANA o desfase UTC en el siguiente mensaje, por ejemplo:\n"
            "• `Madrid`, `Londres`, `Nueva York`, `Berlín`, `Dubái`, `Tokio`\n"
            "• `Europe/Madrid`, `America/New_York`, `UTC+1` o `UTC-5`\n\n"
            "O pulsa Cancelar para mantener tu horario actual."
        ),
        "tz_updated_header": "✅ **Zona horaria actualizada**",
        "tz_updated_count": "Se han actualizado {count} programaciones a **{tz}**.",
        "tz_updated_saved": "Guardado **{tz}** para tus recordatorios y resúmenes.",
        "tz_updated_tail": "Tu resumen diario y recordatorios llegarán ahora en tu hora local.",
        "tz_cancelled": "👍 Cancelado, la zona horaria no ha cambiado.",
        "tz_unrecognized": (
            "⚠️ No pude reconocer esa zona horaria. Prueba con una ciudad como `Madrid` o `Nueva York`, "
            "una zona IANA como `Europe/Madrid`, o `UTC+1` (o escribe `cancelar`)."
        ),
        "oauth_cancelled": "👍 Sin problema, configuración de **{label}** cancelada.",
        "label_cancelled": "👍 Cancelado, la etiqueta de la cuenta no ha cambiado.",
        "search_usage": "🔍 Uso: `/search <tema, persona, empresa o reunión>`",
        "search_no_match_prefix": "🔍 **No hay notas guardadas que coincidan con ",
        "search_no_match": (
            "🔍 **No hay notas guardadas que coincidan con '{query}'**\n\n"
            "Envíame una nota rápida o nota de voz para guardarla, "
            "o pulsa **Conectar apps** abajo para sincronizar tus herramientas."
        ),
        "loops_caught_up": "✅ Estás al día, no tienes seguimientos pendientes.",
        "loops_header_prefix": "✅ **Seguimientos abiertos",
        "loops_header": "✅ **Seguimientos abiertos ({count}):**\n",
        "loops_mine": "🤝 **Tus compromisos**",
        "loops_theirs": "⏳ **Pendiente de otros**",
        "loops_tap_hint": "\nPulsa un botón abajo para marcar uno como hecho (o usa `/loops done <id>`).",
        "sync_complete_indexed": "🔄 **¡Sincronización completa!** {count} nota(s) actualizada(s).",
        "sync_complete_added": "🔄 **¡Sincronización completa!** {count} nota(s) nueva(s) importada(s).",
        "sync_issues_prefix": "⚠️ **Sincronización completada con incidencias",
        "sync_issues_footer": "\nPulsa un botón abajo para reconectar o recargar saldo.",
        "reminders_header_prefix": "⏰ **Recordatorios programados**",
        "reminders_empty": (
            "⏰ **Recordatorios programados** (0/{max_crons} activos)\n\n"
            "Todavía no tienes recordatorios personales.\n"
            'Pídelo con normalidad, por ejemplo: *"Cada viernes a las 9:00 envíame un resumen de mis seguimientos pendientes"*.'
        ),
        "reminders_header": "⏰ **Recordatorios programados** ({active}/{max_crons} activos · {total} en total)\n",
        "reminders_status_active": "Activo",
        "reminders_status_paused": "Pausado",
        "reminders_tap_hint": "\nPulsa un botón abajo para pausar, reanudar o eliminar un recordatorio.",
        "cb_not_authorized": "No autorizado.",
        "cb_cancelled": "Cancelado.",
        "cb_cancelled_removal": "👍 Cancelado, no se ha eliminado nada.",
        "cb_cancelled_action": "👍 Cancelado, no se envió ni modificó nada.",
        "cb_already_expired": "👍 Ya había caducado o se canceló, no se modificó nada.",
        "cb_expired_confirm": "La confirmación ha caducado. Vuelve a pedirlo si aún quieres continuar.",
        "cb_error": "Algo ha fallado. Inténtalo de nuevo.",
        "cb_not_saved": "No guardado.",
        "cb_executing": "Ejecutando acción aprobada…",
        "cb_action_done": "✅ Hecho: **{summary}**",
        "cb_action_failed": "⚠️ No se pudo completar esa acción: {err}",
    },
    "fr-FR": {
        "welcome_back": (
            "🧠 **Bonjour, ravi de vous retrouver dans votre Second Cerveau !**\n\n"
            "Envoyez une note, maintenez le micro pour une note vocale, transférez une capture d'écran ou posez une question sur ce que vous avez enregistré. "
            "J'organise tout et je suis vos actions en cours automatiquement.\n\n"
            "Envie de connecter Gmail, Calendar, Notion ou Slack, ou d'obtenir un rapide résumé ? Demandez simplement en langage naturel (ou tapez /help pour les raccourcis)."
        ),
        "welcome_starter": (
            "🧠 **Bonjour, bienvenue dans votre Second Cerveau !**\n\n"
            "Je suis là pour retenir tout ce que vous ne voulez pas garder en tête : notes vocales, comptes rendus de réunion, captures d'écran, contacts et suivis en cours.\n\n"
            "Écrivez-moi simplement comme vous vous enverriez un message, ou appuyez sur un raccourci ci-dessous."
        ),
        "help_text": (
            "🧠 **Raccourcis Tuik Brain**\n\n"
            "Vous pouvez toujours me parler naturellement. Si vous aimez les commandes rapides, voici celles disponibles :\n"
            "• /new : Démarrer une nouvelle conversation\n"
            "• /summary : Résumé quotidien des notes synchronisées, réunions et suivis\n"
            "• /search : Rechercher dans vos notes, réunions, contacts et images\n"
            "• /loops : Voir vos engagements et suivis ouverts\n"
            "• /reminders : Voir, mettre en pause ou supprimer vos rappels personnels (jusqu'à 5)\n"
            "• /revert : Annuler le dernier enregistrement, édition, archivage ou suivi (alias : /undo)\n"
            "• /sync : Synchroniser vos applications et notes connectées maintenant\n"
            "• /customize : Voir ou personnaliser les catégories de votre cerveau\n"
            "• /connect : Connecter Granola, Notion, Fireflies, Google, Outlook, Slack et plus\n"
            "• /labels : Voir ou renommer les libellés de vos comptes connectés\n"
            "• /credits : Voir vos dépenses quotidiennes, hebdomadaires ou mensuelles et la facturation OpenRouter (alias : /billing)"
        ),
        "voice_starter_prompt": (
            "🎙️ Maintenez le bouton micro maintenant et dites-moi une chose que vous avez en tête. "
            "Je la transcris, j'en extrais les suivis et je l'enregistre pour vous."
        ),
        "new_session_prefix": "✨ **Nouvelle conversation démarrée",
        "new_session_header": "✨ **Nouvelle conversation démarrée**",
        "new_session_header_titled": "✨ **Nouvelle conversation démarrée : {title}**",
        "new_session_body": (
            "Vos notes enregistrées, réunions, contacts et rappels sont toujours bien en place.\n\n"
            "Envoyez une note, une note vocale, une photo ou une question quand vous voulez."
        ),
        "stopped": "⏹️ Arrêté.",
        "white_label_deflection": (
            "Je suis votre assistant Tuik Brain, conçu pour vous aider à capturer, organiser, relier et retrouver "
            "vos notes, réunions, suivis, contacts et médias."
        ),
        "credits_openrouter": (
            "💳 **Crédits IA requis**\n\n"
            "Vos crédits de modèle IA sur OpenRouter sont épuisés ou ont atteint leur plafond. Ajoutez des crédits ou relevez la limite, puis réessayez :\n"
            "• [Recharger OpenRouter]({or_topup})\n"
            "• [Clés OpenRouter]({or_keys})"
        ),
        "credits_composio": (
            "💳 **Crédits d'intégration requis**\n\n"
            "Vos crédits d'intégration d'applications sont épuisés. Rechargez votre forfait Composio puis réessayez :\n"
            "• [Gérer la facturation Composio]({composio_topup})"
        ),
        "credits_treg": (
            "💳 **Crédits de recherche web requis**\n\n"
            "Vos crédits de recherche web (treg.to) sont épuisés. Rechargez puis réessayez :\n"
            "• [Recharger treg.to]({treg_topup})"
        ),
        "key_issue_openrouter": (
            "🔑 **Problème de clé IA**\n\n"
            "Ma clé API de modèle IA semble invalide, expirée ou révoquée. Vérifiez votre clé OpenRouter puis réessayez :\n"
            "• [Clés OpenRouter]({or_keys})"
        ),
        "rate_limited": "⏳ Le service d'IA atteint temporairement sa limite de requêtes. Patientez quelques secondes et renvoyez votre message.",
        "snag_temp": (
            "Un petit souci temporaire est survenu de mon côté, et rien n'a été perdu. "
            "Réessayez dans un instant ou dites-moi ce qu'il vous faut."
        ),
        "snag_cli": "Cela n'a pas abouti correctement à l'instant, mais rien n'a été perdu. Réessayez dans un moment.",
        "network_busy": "Le service est momentanément indisponible ou occupé. Réessayez dans un instant.",
        "generic_error": "Un problème est survenu à l'instant. Réessayez dans un moment.",
        "tap_button_link": "Appuyez sur le bouton ci-dessous pour ouvrir le lien.",
        "fallback_steps": (
            "⏳ Consultation de votre cerveau…",
            "🔎 Récupération des notes et du contexte récent…",
            "✍️ Rédaction de la réponse…",
        ),
        "tool_phases": {
            "brain_search": "🔎 Recherche dans vos notes enregistrées…",
            "brain_remember": "🧠 Enregistrement dans votre Second Cerveau…",
            "brain_capture_voice": "🧠 Enregistrement de votre note vocale…",
            "brain_summary": "📋 Résumé de votre Second Cerveau…",
            "brain_weekly_review": "📋 Préparation de votre bilan hebdomadaire…",
            "brain_connections": "🕸️ Recherche de liens entre vos notes…",
            "brain_loops": "✅ Vérification de vos suivis ouverts…",
            "brain_sync": "🔄 Synchronisation de vos applications connectées…",
            "brain_connect": "🔌 Vérification de vos connexions…",
            "brain_edit": "✏️ Mise à jour de votre note…",
            "brain_append": "✏️ Ajout à votre note…",
        },
        "heartbeat_default_stem": "Consultation de votre cerveau",
        "heartbeat_short": "{stem} (traitement en arrière-plan, merci de patienter un instant)…",
        "heartbeat_long": "{stem} ({elapsed} écoulées, traitement en arrière-plan, merci de patienter quelques minutes)…",
        "btn_starter_connect": "🔗 Connecter Gmail & Calendar",
        "btn_starter_voice": "🎙️ Essayer une note vocale de 10 s",
        "btn_starter_tz": "🌍 Choisir mon fuseau horaire",
        "btn_connect_apps": "🔗 Connecter des apps",
        "btn_edit_labels": "✏️ Modifier les libellés",
        "btn_sync_now": "🔄 Synchroniser maintenant",
        "btn_back_apps": "⬅️ Retour aux apps connectées",
        "btn_cancel": "✖️ Annuler",
        "btn_edit_another_label": "✏️ Modifier un autre libellé",
        "btn_back_to_apps": "🔌 Retour aux apps",
        "btn_custom_tz": "✏️ Ville / UTC personnalisée",
        "btn_done_prefix": "✅ Terminé : ",
        "btn_pause_prefix": "⏸️ Mettre en pause ",
        "btn_resume_prefix": "▶️ Reprendre ",
        "btn_remove": "🗑 Supprimer",
        "tz_picker": (
            "🌍 **Choisissez votre fuseau horaire**\n\n"
            "Sélectionnez votre région ci-dessous pour recevoir vos résumés quotidiens et rappels à l'heure locale :"
        ),
        "tz_custom_prompt": (
            "🌍 **Indiquez votre fuseau horaire**\n\n"
            "Envoyez votre ville, fuseau IANA ou décalage UTC dans votre prochain message, par exemple :\n"
            "• `Paris`, `Londres`, `New York`, `Berlin`, `Dubaï`, `Tokyo`\n"
            "• `Europe/Paris`, `America/Toronto`, `UTC+1` ou `UTC-5`\n\n"
            "Ou appuyez sur Annuler pour conserver votre réglage actuel."
        ),
        "tz_updated_header": "✅ **Fuseau horaire mis à jour**",
        "tz_updated_count": "{count} planification(s) mise(s) à jour sur **{tz}**.",
        "tz_updated_saved": "**{tz}** enregistré pour vos planifications.",
        "tz_updated_tail": "Votre résumé quotidien et vos rappels arriveront désormais à votre heure locale.",
        "tz_cancelled": "👍 Annulé, fuseau horaire inchangé.",
        "tz_unrecognized": (
            "⚠️ Je n'ai pas reconnu ce fuseau horaire. Essayez une grande ville comme `Paris` ou `New York`, "
            "un fuseau IANA comme `Europe/Paris`, ou `UTC+1` (ou écrivez `annuler`)."
        ),
        "oauth_cancelled": "👍 Pas de souci, configuration de **{label}** annulée.",
        "label_cancelled": "👍 Annulé, le libellé du compte n'a pas changé.",
        "search_usage": "🔍 Utilisation : `/search <sujet, personne, entreprise ou réunion>`",
        "search_no_match_prefix": "🔍 **Aucune note enregistrée ne correspond à ",
        "search_no_match": (
            "🔍 **Aucune note enregistrée ne correspond à '{query}'**\n\n"
            "Envoyez-moi une note rapide ou une note vocale pour l'enregistrer, "
            "ou appuyez sur **Connecter des apps** ci-dessous pour synchroniser vos outils."
        ),
        "loops_caught_up": "✅ Vous êtes à jour, aucun suivi en attente !",
        "loops_header_prefix": "✅ **Suivis ouverts",
        "loops_header": "✅ **Suivis ouverts ({count}) :**\n",
        "loops_mine": "🤝 **Vos engagements**",
        "loops_theirs": "⏳ **En attente des autres**",
        "loops_tap_hint": "\nAppuyez sur un bouton ci-dessous pour en marquer un comme terminé (ou utilisez `/loops done <id>`).",
        "sync_complete_indexed": "🔄 **Synchronisation terminée !** {count} note(s) mise(s) à jour.",
        "sync_complete_added": "🔄 **Synchronisation terminée !** {count} nouvelle(s) note(s) importée(s).",
        "sync_issues_prefix": "⚠️ **Synchronisation terminée avec des incidents",
        "sync_issues_footer": "\nAppuyez sur un bouton ci-dessous pour reconnecter ou recharger.",
        "reminders_header_prefix": "⏰ **Rappels planifiés**",
        "reminders_empty": (
            "⏰ **Rappels planifiés** (0/{max_crons} actifs)\n\n"
            "Vous n'avez pas encore de rappels personnels.\n"
            'Demandez naturellement, par exemple : *"Chaque vendredi à 9h, envoie-moi un récapitulatif de mes suivis en cours"*.'
        ),
        "reminders_header": "⏰ **Rappels planifiés** ({active}/{max_crons} actifs · {total} au total)\n",
        "reminders_status_active": "Actif",
        "reminders_status_paused": "En pause",
        "reminders_tap_hint": "\nAppuyez sur un bouton ci-dessous pour mettre en pause, reprendre ou supprimer un rappel.",
        "cb_not_authorized": "Non autorisé.",
        "cb_cancelled": "Annulé.",
        "cb_cancelled_removal": "👍 Annulé, rien n'a été supprimé.",
        "cb_cancelled_action": "👍 Annulé, rien n'a été envoyé ni modifié.",
        "cb_already_expired": "👍 Déjà expiré ou annulé, rien n'a été modifié.",
        "cb_expired_confirm": "La confirmation a expiré. Redemandez si vous souhaitez toujours continuer.",
        "cb_error": "Un problème est survenu. Veuillez réessayer.",
        "cb_not_saved": "Non enregistré.",
        "cb_executing": "Exécution de l'action approuvée…",
        "cb_action_done": "✅ Terminé : **{summary}**",
        "cb_action_failed": "⚠️ Impossible de terminer cette action : {err}",
    },
    "pt-PT": {
        "welcome_back": (
            "🧠 **Olá, bem-vindo de volta ao teu Segundo Cérebro!**\n\n"
            "Envia uma nota, mantém o microfone premido para uma nota de voz, reencaminha uma captura de ecrã ou pergunta por qualquer coisa que tenhas guardado antes. "
            "Vou organizar tudo e acompanhar os teus pendentes automaticamente.\n\n"
            "Queres ligar o Gmail, Calendar, Notion ou Slack, ou receber um resumo rápido? Pede por palavras simples a qualquer altura (ou escreve /help para ver os atalhos)."
        ),
        "welcome_starter": (
            "🧠 **Olá, bem-vindo ao teu Segundo Cérebro!**\n\n"
            "Estou aqui para guardar o que não queres carregar na cabeça, desde notas de voz rápidas e atas de reuniões até capturas de ecrã, contactos e seguimentos pendentes.\n\n"
            "Escreve-me como se mandasses uma mensagem a ti próprio ou toca num dos atalhos abaixo."
        ),
        "help_text": (
            "🧠 **Atalhos do Tuik Brain**\n\n"
            "Podes sempre falar comigo normalmente. Se preferires comandos rápidos, tens estes disponíveis:\n"
            "• /new: Começar uma conversa nova\n"
            "• /summary: Resumo diário de notas sincronizadas, reuniões e seguimentos\n"
            "• /search: Pesquisar notas, reuniões, contactos e imagens\n"
            "• /loops: Ver os teus compromissos e seguimentos em aberto\n"
            "• /reminders: Ver, pausar ou apagar os teus lembretes agendados (até 5)\n"
            "• /revert: Anular o último registo, edição, arquivamento ou atualização (atalho: /undo)\n"
            "• /sync: Sincronizar já as tuas aplicações e notas ligadas\n"
            "• /customize: Ver ou personalizar as categorias do teu cérebro\n"
            "• /connect: Ligar Granola, Notion, Fireflies, Google, Outlook, Slack e mais\n"
            "• /labels: Ver ou renomear etiquetas nas tuas contas ligadas\n"
            "• /credits: Ver gastos diários, semanais ou mensais e faturação OpenRouter (atalho: /billing)"
        ),
        "voice_starter_prompt": (
            "🎙️ Mantém o botão do microfone premido agora mesmo e diz-me algo que tens em mente. "
            "Vou transcrever, extrair eventuais pendentes e guardar tudo por ti."
        ),
        "new_session_prefix": "✨ **Nova conversa iniciada",
        "new_session_header": "✨ **Nova conversa iniciada**",
        "new_session_header_titled": "✨ **Nova conversa iniciada: {title}**",
        "new_session_body": (
            "As tuas notas guardadas, reuniões, contactos e lembretes continuam exatamente onde os deixaste.\n\n"
            "Envia uma nota, nota de voz, foto ou pergunta sempre que precisares."
        ),
        "stopped": "⏹️ Parado.",
        "white_label_deflection": (
            "Sou o teu assistente Tuik Brain, criado para te ajudar a registar, organizar, ligar e recuperar "
            "as tuas notas, reuniões, seguimentos, contactos e ficheiros."
        ),
        "credits_openrouter": (
            "💳 **Créditos de IA necessários**\n\n"
            "Os teus créditos de modelos de IA na OpenRouter esgotaram ou atingiram o limite de gastos. Carrega saldo ou aumenta o limite e tenta novamente:\n"
            "• [Carregar OpenRouter]({or_topup})\n"
            "• [Chaves OpenRouter]({or_keys})"
        ),
        "credits_composio": (
            "💳 **Créditos de integrações necessários**\n\n"
            "Os teus créditos de integração de aplicações esgotaram. Carrega o teu plano Composio e tenta novamente:\n"
            "• [Gerir faturação Composio]({composio_topup})"
        ),
        "credits_treg": (
            "💳 **Créditos de pesquisa web necessários**\n\n"
            "Os teus créditos de pesquisa web (treg.to) esgotaram. Carrega saldo e tenta novamente:\n"
            "• [Carregar treg.to]({treg_topup})"
        ),
        "key_issue_openrouter": (
            "🔑 **Problema com a chave de IA**\n\n"
            "A chave API do modelo de IA parece inválida, expirada ou revogada. Confirma a tua chave na OpenRouter e tenta novamente:\n"
            "• [Chaves OpenRouter]({or_keys})"
        ),
        "rate_limited": "⏳ O serviço de IA está temporariamente limitado por excesso de pedidos. Aguarda uns segundos e envia novamente!",
        "snag_temp": (
            "Ocorreu um pequeno problema temporário do meu lado e nada se perdeu. "
            "Tenta novamente dentro de momentos ou diz-me o que precisas que eu verifico já."
        ),
        "snag_cli": "Não foi possível concluir agora mesmo, mas nada se perdeu. Tenta novamente dentro de momentos.",
        "network_busy": "O serviço está temporariamente indisponível ou ocupado. Tenta novamente dentro de momentos.",
        "generic_error": "Algo correu mal agora mesmo. Tenta novamente dentro de momentos.",
        "tap_button_link": "Toca no botão abaixo para abrir a ligação.",
        "fallback_steps": (
            "⏳ A consultar o teu cérebro…",
            "🔎 A reunir notas e contexto recente…",
            "✍️ A preparar a resposta…",
        ),
        "tool_phases": {
            "brain_search": "🔎 A pesquisar nas tuas notas guardadas…",
            "brain_remember": "🧠 A guardar no teu Segundo Cérebro…",
            "brain_capture_voice": "🧠 A guardar a tua nota de voz…",
            "brain_summary": "📋 A resumir o teu Segundo Cérebro…",
            "brain_weekly_review": "📋 A preparar a tua revisão semanal…",
            "brain_connections": "🕸️ A encontrar ligações entre as tuas notas…",
            "brain_loops": "✅ A verificar os teus seguimentos em aberto…",
            "brain_sync": "🔄 A sincronizar as tuas aplicações ligadas…",
            "brain_connect": "🔌 A verificar as ligações das tuas aplicações…",
            "brain_edit": "✏️ A atualizar a tua nota…",
            "brain_append": "✏️ A acrescentar à tua nota…",
        },
        "heartbeat_default_stem": "A consultar o teu cérebro",
        "heartbeat_short": "{stem} (a trabalhar em segundo plano, aguarda um momento)…",
        "heartbeat_long": "{stem} ({elapsed} decorridos, a trabalhar em segundo plano, aguarda alguns minutos)…",
        "btn_starter_connect": "🔗 Ligar Gmail e Calendar",
        "btn_starter_voice": "🎙️ Testar nota de voz de 10 s",
        "btn_starter_tz": "🌍 Definir o meu fuso horário",
        "btn_connect_apps": "🔗 Ligar aplicações",
        "btn_edit_labels": "✏️ Editar etiquetas",
        "btn_sync_now": "🔄 Sincronizar agora",
        "btn_back_apps": "⬅️ Voltar às aplicações ligadas",
        "btn_cancel": "✖️ Cancelar",
        "btn_edit_another_label": "✏️ Editar outra etiqueta",
        "btn_back_to_apps": "🔌 Voltar às aplicações",
        "btn_custom_tz": "✏️ Cidade / UTC personalizada",
        "btn_done_prefix": "✅ Feito: ",
        "btn_pause_prefix": "⏸️ Pausar ",
        "btn_resume_prefix": "▶️ Retomar ",
        "btn_remove": "🗑 Remover",
        "tz_picker": (
            "🌍 **Escolhe o teu fuso horário**\n\n"
            "Escolhe a tua região abaixo para que os resumos diários e lembretes cheguem à tua hora local:"
        ),
        "tz_custom_prompt": (
            "🌍 **Introduz o teu fuso horário**\n\n"
            "Envia a tua cidade, zona IANA ou diferença UTC na próxima mensagem, por exemplo:\n"
            "• `Lisboa`, `Londres`, `Nova Iorque`, `Berlim`, `Dubai`, `Tóquio`\n"
            "• `Europe/Lisbon`, `America/New_York`, `UTC+0` ou `UTC-5`\n\n"
            "Ou toca em Cancelar para manter o horário atual."
        ),
        "tz_updated_header": "✅ **Fuso horário atualizado**",
        "tz_updated_count": "Atualizados {count} agendamento(s) para **{tz}**.",
        "tz_updated_saved": "Guardado **{tz}** para os teus agendamentos.",
        "tz_updated_tail": "O teu resumo diário e lembretes agendados passam agora a chegar na tua hora local.",
        "tz_cancelled": "👍 Cancelado, o fuso horário não foi alterado.",
        "tz_unrecognized": (
            "⚠️ Não consegui reconhecer esse fuso horário. Experimenta uma cidade como `Lisboa` ou `Londres`, "
            "uma zona IANA como `Europe/Lisbon`, ou `UTC+0` (ou escreve `cancelar`)."
        ),
        "oauth_cancelled": "👍 Sem problema, configuração de **{label}** cancelada.",
        "label_cancelled": "👍 Cancelado, a etiqueta da conta não foi alterada.",
        "search_usage": "🔍 Utilização: `/search <tema, pessoa, empresa ou reunião>`",
        "search_no_match_prefix": "🔍 **Nenhuma nota guardada corresponde a ",
        "search_no_match": (
            "🔍 **Nenhuma nota guardada corresponde a '{query}'**\n\n"
            "Envia-me uma nota rápida ou nota de voz para a guardar, "
            "ou toca em **Ligar aplicações** abaixo para sincronizar as tuas ferramentas."
        ),
        "loops_caught_up": "✅ Tudo em dia, não tens seguimentos pendentes!",
        "loops_header_prefix": "✅ **Seguimentos em aberto",
        "loops_header": "✅ **Seguimentos em aberto ({count}):**\n",
        "loops_mine": "🤝 **Os teus compromissos**",
        "loops_theirs": "⏳ **À espera de terceiros**",
        "loops_tap_hint": "\nToca num botão abaixo para marcar um como concluído (ou usa `/loops done <id>`).",
        "sync_complete_indexed": "🔄 **Sincronização concluída!** {count} nota(s) atualizada(s).",
        "sync_complete_added": "🔄 **Sincronização concluída!** {count} nova(s) nota(s) importada(s).",
        "sync_issues_prefix": "⚠️ **Sincronização concluída com problemas",
        "sync_issues_footer": "\nToca num botão abaixo para voltar a ligar ou carregar saldo.",
        "reminders_header_prefix": "⏰ **Lembretes agendados**",
        "reminders_empty": (
            "⏰ **Lembretes agendados** (0/{max_crons} ativos)\n\n"
            "Ainda não tens lembretes pessoais.\n"
            'Pede naturalmente, por exemplo: *"Todas as sextas às 9h envia-me o resumo dos meus pendentes"*.'
        ),
        "reminders_header": "⏰ **Lembretes agendados** ({active}/{max_crons} ativos · {total} no total)\n",
        "reminders_status_active": "Ativo",
        "reminders_status_paused": "Pausado",
        "reminders_tap_hint": "\nToca num botão abaixo para pausar, retomar ou remover um lembrete.",
        "cb_not_authorized": "Sem autorização.",
        "cb_cancelled": "Cancelado.",
        "cb_cancelled_removal": "👍 Cancelado, nada foi removido.",
        "cb_cancelled_action": "👍 Cancelado, nada foi enviado nem alterado.",
        "cb_already_expired": "👍 Já expirou ou foi cancelado, nada foi alterado.",
        "cb_expired_confirm": "A confirmação expirou. Pede novamente se ainda quiseres avançar.",
        "cb_error": "Algo correu mal. Tenta novamente.",
        "cb_not_saved": "Não guardado.",
        "cb_executing": "A executar ação aprovada…",
        "cb_action_done": "✅ Concluído: **{summary}**",
        "cb_action_failed": "⚠️ Não foi possível concluir essa ação: {err}",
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


def all_prefixes(key: str) -> tuple[str, ...]:
    out: list[str] = []
    for bucket in STRINGS.values():
        val = bucket.get(key)
        if isinstance(val, str) and val.strip():
            first = val.strip().splitlines()[0].strip()
            if first not in out:
                out.append(first)
    return tuple(out)
