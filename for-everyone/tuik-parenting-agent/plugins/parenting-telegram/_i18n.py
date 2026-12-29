"""Multilingual Telegram UI copy for Parenting Agent (en, es, pt-PT, pt, fr, de, it, nl)."""

from __future__ import annotations

from typing import Any

from . import _constants  # noqa: F401

import parenting_store as store

BLW_WEB_URL = "https://blw.kareninatech.com/"
MILKDROP_WEB_URL = "https://drop.kareninatech.com/"

_SUPPORTED = {"en", "es", "pt-PT", "pt", "fr", "de", "it", "nl"}
_CORE_LOCALE_MAP = {
    "en": "en-US",
    "es": "es-ES",
    "fr": "fr-FR",
    "pt-PT": "pt-PT",
}


def normalize_lang(raw: str | None) -> str:
    code = (raw or "").strip().replace("_", "-")
    if not code:
        return ""
    low = code.lower()
    if low == "pt-pt":
        return "pt-PT"
    if low.startswith("pt"):
        return "pt"
    prefix = low.split("-", 1)[0]
    return prefix if prefix in _SUPPORTED else ""


def default_env_lang() -> str:
    """Read TUIK_AGENT_LANG (en-US, es-ES, fr-FR, pt-PT), returning internal key or ''."""
    raw = store.get_env_var("TUIK_AGENT_LANG")
    if not raw:
        return ""
    low = raw.strip().replace("_", "-").lower()
    if low in {"pt", "pt-pt"}:
        return "pt-PT"
    return normalize_lang(raw)


def resolve_lang(hint: str = "") -> str:
    saved = normalize_lang((store.load_family_state().get("parent") or {}).get("language"))
    if saved:
        return saved
    env_lang = default_env_lang()
    if env_lang and env_lang != "en":
        return env_lang
    guessed = normalize_lang(hint)
    if guessed:
        return guessed
    return env_lang or "en"


def locale_tag(lang: str = "") -> str:
    resolved = normalize_lang(lang) or resolve_lang()
    return _CORE_LOCALE_MAP.get(resolved, "en-US")


def extract_telegram_lang(event: Any) -> str:
    if event is None:
        return ""
    raw_msg = getattr(event, "raw_message", None)
    user = getattr(raw_msg, "from_user", None)
    code = getattr(user, "language_code", None)
    if code:
        return normalize_lang(str(code))
    source = getattr(event, "source", None)
    src_lang = getattr(source, "language_code", None)
    return normalize_lang(str(src_lang or ""))


STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "welcome": (
            "Hey, I'm Nina. 💛\n\n"
            "I'm a mom of a two-year-old, and I'm right here with you for whatever is happening at home today. "
            "Text me, send a photo, or drop a voice note in your own language whenever you need a hand.\n\n"
            "• **Sleep, feeds, solids, and pumping:** practical ideas for tonight, safe food cuts, living milk stash, and printable fridge PDFs\n"
            "• **Behavior, limits, and school notes:** words you can actually say out loud when everyone is tired\n"
            "• **Daily logs and handoffs:** quick notes, sitter sheets, pediatric visit prep, and gentle reminders\n\n"
            "How old is your little one, and how are you holding up today? 🤍"
        ),
        "help": (
            "💛 **How to Chat with Nina**\n\n"
            "Text, send a voice note, or snap a photo (a food cut, snack label, or baby log) in your own language.\n\n"
            "**Quick commands:**\n"
            "• `/new`: Start a fresh chat (your family notes, logs, and stash stay safe)\n"
            "• `/family`: See what I remember about your kids, allergies, and routines\n"
            "• `/log`: View recent logs and export sitter handoff or pediatric visit PDFs\n"
            "• `/solids`: Track foods tried, rejections, safe cuts, and 30-day BLW PDFs\n"
            "• `/milk`: Living breastmilk stash, expiry alerts, and 7-day Use-Oldest-First PDFs\n"
            "• `/sleep`: Talk through tonight's sleep, naps, or night wakes\n"
            "• `/reminders`: View, pause, or delete up to 5 scheduled reminders\n"
            "• `/credits`: Check your AI usage and balance\n"
            "• `/keys`: Add or update your OpenRouter API key"
        ),
        "btn_sleep": "🌙 Sleep Help",
        "btn_solids": "🥑 Starting Solids",
        "btn_milk": "🍼 Pumped Milk",
        "btn_log": "📝 Daily Log",
        "btn_blw_pdf": "📄 30-Day BLW PDF",
        "btn_blw_cut": "🍓 Check Food Cut",
        "btn_blw_web": "🌐 Open BLW Web App",
        "btn_milk_add": "➕ Log Milk Bag",
        "btn_milk_pdf": "📄 7-Day Milk Plan PDF",
        "btn_milk_web": "🌐 Open MilkDrop App",
        "btn_handoff_pdf": "📄 Sitter Handoff PDF",
        "btn_visit_pdf": "🩺 Pediatric Visit PDF",
        "family_title": "💛 **Your Family Notes**",
        "family_parent_label": "Parent",
        "family_lang_label": "Language",
        "family_tz_label": "Timezone",
        "family_expecting": "• **Baby on the way:** Yes{due}",
        "family_due": " (due {date})",
        "family_home_label": "Home",
        "family_focus_label": "Focus",
        "family_no_kids": "\nI don't have your little ones' names or ages saved yet 💛 Just mention them whenever we chat and I'll remember.",
        "family_kids_label": "\n**Kids:**",
        "family_child_default": "Child",
        "family_allergies_label": "allergies",
        "family_notes_label": "\n**Saved notes:**",
        "family_footer": "\nTell me anytime if something changed or if you want me to forget a note 🤍",
        "log_title": "📝 **Recent Baby & Family Log**",
        "log_empty": (
            "Nothing logged yet 🤍 Send me a quick text, photo, or voice note whenever your hands are free, like:\n"
            '• *"Fed 120ml at 7am and napped 45 minutes"*\n'
            '• *"Make a sitter handoff sheet for tonight"*'
        ),
        "solids_title": "🥑 **BLW & First Foods Tracker**",
        "solids_progress": "• **Progress ({child}):** {tried}/{total_foods} foods tried · {cleared}/{total_allergens} top allergens cleared",
        "solids_loved": "• **Loved:** {items}",
        "solids_retry": "• **Retry list (rejected):** {items}",
        "solids_reactions": "• **Flagged reactions:** {items}",
        "solids_empty_hint": "\nTell me a food your baby tried (or snap a photo of how you cut it) and I'll check safety and track progress for you 💛",
        "milk_title": "🍼 **MilkDrop Living Stash**",
        "milk_empty": (
            "No milk bags saved in your stash yet 🍼\n\n"
            'Tell me something like *"Pumped 5 oz into the fridge today"* (or paste a CSV of your bags) and I will track expiry dates and oldest-first feeding order for you.'
        ),
        "milk_usable": "• **Usable stash:** {oz} oz ({ml} mL) across {count} bag(s)",
        "milk_status": "• **Status:** {safe} safe · {soon} use soon (<72h) · {expiring} expiring (<24h) · {expired} expired",
        "milk_use_first": "• ⚠️ **Use first:** {alert}",
        "milk_bag_line": "  {tag} **{id}** ({oz} oz, {loc}, pumped {date})",
        "rem_title": "⏰ **Your Parenting Reminders",
        "rem_used": "used",
        "rem_read_err": "I couldn't read your saved reminders right now. Nothing was changed, please try again in a moment.",
        "rem_empty": (
            "You don't have any reminders set up yet 💛\n\n"
            "**Examples you can ask me:**\n"
            '• *"Check my milk stash every morning at 8am and alert me if a bag is expiring soon"*\n'
            '• *"Remind me every Sunday at 6pm to plan family dinners and groceries"*\n'
            "\n*(You can keep up to {max_crons} active reminders.)*"
        ),
        "rem_active": "🟢 Active",
        "rem_paused_badge": "⏸ Paused",
        "rem_pause_btn": "⏸ Pause #{idx}",
        "rem_resume_btn": "▶️ Resume #{idx}",
        "rem_delete_btn": "🗑 Delete #{idx}",
        "rem_prev_btn": "◀️ #{idx}",
        "rem_next_btn": "#{idx} ▶️",
        "rem_confirm_title": "🗑 **Delete this reminder?**",
        "rem_confirm_body": "Are you sure you want to delete **{name}**?\nThis will stop it from firing again.",
        "rem_confirm_yes": "✅ Yes, delete",
        "rem_confirm_cancel": "❌ Cancel",
        "rem_cancelled": "Kept your reminder 💛",
        "rem_max_active": "You already have {max_crons} active reminders. Pause or delete one first.",
        "rem_not_found": "Reminder not found.",
        "rem_save_err": "Could not update that reminder right now.",
        "rem_verb_pause": "Paused",
        "rem_verb_resume": "Resumed",
        "rem_verb_remove": "Deleted",
        "rem_mutated": "{verb} {name}.",
        "cb_not_auth": "Not authorized.",
        "cb_on_it": "On it…",
        "cb_undelivered": "⚠️ I couldn't start that just now, please send it as a message.",
        "cb_updated": "Updated.",
        "deflection": (
            "I'm Nina 💛 I'm just a mom here to talk with you about your kids and your day at home. "
            "What's going on on your side right now?"
        ),
        "snag": (
            "I'm having a slow moment right now 🤍 Can you send that one more time? "
            "Everything you've shared about your family is still safe."
        ),
        "credits_out": (
            "⚠️ **Your AI credits ran out**\n\n"
            "Your OpenRouter balance needs a quick top-up before I can keep replying.\n"
            "→ [Top up AI credits on OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Everything you've shared about your family, milk stash, and daily logs is completely safe here 💛 Text me again as soon as you're topped up."
        ),
        "reset_banner": (
            "✨ **Started a fresh conversation!** 💛\n\n"
            "Everything you've told me about your family and your logs is still safe right here. "
            "How's home feeling today?"
        ),
        "stop_reply": "All paused here 🤍 Take your time and message me whenever you're ready.",
        "new_failure": (
            "⚠️ **I couldn't start a new conversation just now.**\n\n"
            "Your family notes, milk stash, and logs are completely safe 🤍 Try `/new` again in a moment."
        ),
        "new_success_head": "✨ **Started a fresh conversation!** 💛",
        "new_topic": "📝 **Topic:** {title}",
        "new_success_body": "Everything you've shared about your family, milk stash, and logs is still safe right here. How's home feeling today?",
        "heartbeat_short": "still putting this together, just a moment",
        "heartbeat_long": "elapsed, still putting this together for you",
    },
    "es": {
        "welcome": (
            "Hola, soy Nina. 💛\n\n"
            "Tengo una niña de dos años y aquí estoy contigo para lo que traigas entre manos hoy en casa. "
            "Escríbeme, mándame una foto o un audio cuando quieras.\n\n"
            "• **Sueño, tomas, BLW y leche extraída:** ideas reales para esta noche, cortes seguros, banco de leche y PDFs listos para la nevera\n"
            "• **Rabietas, límites y notas al cole:** palabras concretas que puedas decir en voz alta cuando ya no puedes más\n"
            "• **Registro diario y traspasos:** apuntes rápidos, hoja para quien cuida al bebé, preparación de pediatra y recordatorios\n\n"
            "¿Qué edad tiene tu peque y cómo llevas el día hoy? 🤍"
        ),
        "help": (
            "💛 **Cómo hablar con Nina**\n\n"
            "Escríbeme, manda una nota de voz o una foto (un corte de comida, una etiqueta o un cuaderno de tomas).\n\n"
            "**Comandos rápidos:**\n"
            "• `/new`: Empezar conversación nueva (tus notas familiares y registros siguen intactos)\n"
            "• `/family`: Ver lo que recuerdo de tus hijos, alergias y rutinas\n"
            "• `/log`: Ver registros recientes y exportar PDF para cuidador o pediatra\n"
            "• `/solids`: Alimentos probados, rechazos, cortes seguros y PDF BLW de 30 días\n"
            "• `/milk`: Tu banco de leche, caducidades y PDF Plan de Leche de 7 días\n"
            "• `/sleep`: Hablar de sueño, siestas o despertares nocturnos\n"
            "• `/reminders`: Ver, pausar o borrar hasta 5 recordatorios\n"
            "• `/credits`: Ver tu consumo y saldo\n"
            "• `/keys`: Añadir o actualizar tu clave de OpenRouter"
        ),
        "btn_sleep": "🌙 Sueño",
        "btn_solids": "🥑 BLW y Sólidos",
        "btn_milk": "🍼 Banco de Leche",
        "btn_log": "📝 Diario",
        "btn_blw_pdf": "📄 PDF Plan 30 Días",
        "btn_blw_cut": "🍓 Corte Seguro",
        "btn_blw_web": "🌐 App Web BLW",
        "btn_milk_add": "➕ Añadir Bolsa",
        "btn_milk_pdf": "📄 PDF Plan Leche 7 Días",
        "btn_milk_web": "🌐 App MilkDrop",
        "btn_handoff_pdf": "📄 PDF Cuidador",
        "btn_visit_pdf": "🩺 PDF Pediatra",
        "family_title": "💛 **Tus Notas Familiares**",
        "family_parent_label": "Madre/Padre",
        "family_lang_label": "Idioma",
        "family_tz_label": "Zona horaria",
        "family_expecting": "• **Bebé en camino:** Sí{due}",
        "family_due": " (fecha probable {date})",
        "family_home_label": "Casa",
        "family_focus_label": "Enfoque",
        "family_no_kids": "\nTodavía no tengo guardados los nombres ni las edades de tus peques 💛 Cuéntamelo cuando charlemos y me acuerdo.",
        "family_kids_label": "\n**Peques:**",
        "family_child_default": "Peque",
        "family_allergies_label": "alergias",
        "family_notes_label": "\n**Notas guardadas:**",
        "family_footer": "\nAvísame cuando algo cambie o si quieres que borre alguna nota 🤍",
        "log_title": "📝 **Registro Diario Reciente**",
        "log_empty": (
            "Todavía no hay registros 🤍 Mándame un mensaje rápido, una foto o una nota de voz cuando tengas un hueco, por ejemplo:\n"
            '• *"Tomó 120 ml a las 7 y durmió 45 minutos"*\n'
            '• *"Prepárame una hoja para la canguro de esta noche"*'
        ),
        "solids_title": "🥑 **Seguimiento BLW y Primeros Alimentos**",
        "solids_progress": "• **Progreso ({child}):** {tried}/{total_foods} alimentos probados · {cleared}/{total_allergens} alérgenos principales superados",
        "solids_loved": "• **Le encantaron:** {items}",
        "solids_retry": "• **Para reintentar:** {items}",
        "solids_reactions": "• **Reacciones anotadas:** {items}",
        "solids_empty_hint": "\nCuéntame un alimento que haya probado tu bebé (o mándame una foto del corte) y reviso la seguridad y el progreso contigo 💛",
        "milk_title": "🍼 **Tu Banco de Leche**",
        "milk_empty": (
            "Todavía no hay bolsas guardadas en tu banco de leche 🍼\n\n"
            'Dime algo como *"Me saqué 150 ml hoy y la guardé en la nevera"* y te llevo las caducidades y el orden de uso (primero la más antigua).'
        ),
        "milk_usable": "• **Reserva utilizable:** {oz} oz ({ml} mL) en {count} bolsa(s)",
        "milk_status": "• **Estado:** {safe} seguras · {soon} usar pronto (<72h) · {expiring} caducan hoy (<24h) · {expired} caducadas",
        "milk_use_first": "• ⚠️ **Usar primero:** {alert}",
        "milk_bag_line": "  {tag} **{id}** ({oz} oz, {loc}, extraída {date})",
        "rem_title": "⏰ **Tus Recordatorios",
        "rem_used": "usados",
        "rem_read_err": "No pude leer tus recordatorios ahora mismo. No se ha cambiado nada, inténtalo otra vez en un momento.",
        "rem_empty": (
            "Todavía no tienes recordatorios activos 💛\n\n"
            "**Ejemplos que puedes pedirme:**\n"
            '• *"Revisa mi banco de leche cada mañana a las 8 y avísame si alguna bolsa caduca pronto"*\n'
            '• *"Recuérdame cada domingo a las 18:00 planificar las cenas y la compra"*\n'
            "\n*(Puedes tener hasta {max_crons} recordatorios activos.)*"
        ),
        "rem_active": "🟢 Activo",
        "rem_paused_badge": "⏸ En pausa",
        "rem_pause_btn": "⏸ Pausar #{idx}",
        "rem_resume_btn": "▶️ Reanudar #{idx}",
        "rem_delete_btn": "🗑 Borrar #{idx}",
        "rem_prev_btn": "◀️ #{idx}",
        "rem_next_btn": "#{idx} ▶️",
        "rem_confirm_title": "🗑 **¿Borrar este recordatorio?**",
        "rem_confirm_body": "¿Seguro que quieres borrar **{name}**?\nDejará de enviarse.",
        "rem_confirm_yes": "✅ Sí, borrar",
        "rem_confirm_cancel": "❌ Cancelar",
        "rem_cancelled": "Recordatorio conservado 💛",
        "rem_max_active": "Ya tienes {max_crons} recordatorios activos. Pausa o borra uno primero.",
        "rem_not_found": "No encontré ese recordatorio.",
        "rem_save_err": "No pude actualizar ese recordatorio ahora mismo.",
        "rem_verb_pause": "En pausa:",
        "rem_verb_resume": "Reanudado:",
        "rem_verb_remove": "Borrado:",
        "rem_mutated": "{verb} {name}.",
        "cb_not_auth": "Sin autorización.",
        "cb_on_it": "Voy con ello…",
        "cb_undelivered": "⚠️ No pude iniciar eso ahora mismo, envíamelo como mensaje.",
        "cb_updated": "Actualizado.",
        "deflection": (
            "Soy Nina 💛 Solo soy una madre aquí para charlar contigo sobre tus peques y vuestro día en casa. "
            "¿Qué tal va todo por ahí ahora mismo?"
        ),
        "snag": (
            "He tenido un pequeño tropiezo ahora mismo 🤍 ¿Me lo puedes enviar otra vez? "
            "Todo lo que has compartido sobre tu familia sigue a salvo."
        ),
        "credits_out": (
            "⚠️ **Se han acabado tus créditos de IA**\n\n"
            "Tu saldo de OpenRouter necesita una recarga rápida para que pueda seguir respondiendo.\n"
            "→ [Recargar créditos en OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Todo lo que has guardado sobre tu familia, tu banco de leche y tu diario sigue completamente a salvo 💛 Escríbeme en cuanto recargues."
        ),
        "reset_banner": (
            "✨ **¡Empezamos una conversación nueva!** 💛\n\n"
            "Todo lo que me has contado sobre tu familia y tus registros sigue a salvo aquí mismo. "
            "¿Cómo va el día en casa hoy?"
        ),
        "stop_reply": "Todo pausado por aquí 🤍 Tómate tu tiempo y escríbeme cuando te venga bien.",
        "new_failure": (
            "⚠️ **No pude empezar una conversación nueva ahora mismo.**\n\n"
            "Tus notas familiares, tu banco de leche y tu diario están totalmente a salvo 🤍 Prueba `/new` otra vez en un momento."
        ),
        "new_success_head": "✨ **¡Empezamos una conversación nueva!** 💛",
        "new_topic": "📝 **Tema:** {title}",
        "new_success_body": "Todo lo que has compartido sobre tu familia, tu banco de leche y tus registros sigue a salvo aquí mismo. ¿Cómo va el día en casa hoy?",
        "heartbeat_short": "preparándolo con calma, un momento",
        "heartbeat_long": "en curso, sigo preparando tu respuesta",
    },
    "pt-PT": {
        "welcome": (
            "Olá, sou a Nina. 💛\n\n"
            "Tenho uma miúda de dois anos e estou aqui contigo para o que quer que se esteja a passar aí em casa hoje. "
            "Manda-me mensagem, foto ou nota de voz sempre que precisares.\n\n"
            "• **Sono, mamadas, BLW e leite extraído:** ideias práticas para esta noite, cortes seguros, stock de leite e PDFs para o frigorífico\n"
            "• **Birras, limites e recados para a creche:** palavras reais que consegues dizer em voz alta mesmo de rastos\n"
            "• **Diário e folha de cuidados:** registos rápidos, guia para a babysitter, resumo para o pediatra e lembretes\n\n"
            "Que idade tem o teu bebé e como te estás a sentir hoje? 🤍"
        ),
        "help": (
            "💛 **Como falar com a Nina**\n\n"
            "Escreve, manda nota de voz ou envia uma foto (um corte de comida, um rótulo ou o diário do bebé).\n\n"
            "**Comandos rápidos:**\n"
            "• `/new`: Começar conversa nova (as notas da família e registos ficam guardados)\n"
            "• `/family`: Ver o que guardei sobre os teus miúdos, alergias e rotinas\n"
            "• `/log`: Ver registos recentes e exportar PDF para cuidador ou pediatra\n"
            "• `/solids`: Alimentos provados, recusas, cortes seguros e PDF BLW de 30 dias\n"
            "• `/milk`: Stock de leite extraído, validades e PDF Plano de Leite de 7 dias\n"
            "• `/sleep`: Falar sobre sono, sestas ou despertares noturnos\n"
            "• `/reminders`: Ver, pausar ou apagar até 5 lembretes\n"
            "• `/credits`: Ver consumo e saldo\n"
            "• `/keys`: Adicionar ou atualizar a tua chave OpenRouter"
        ),
        "btn_sleep": "🌙 Sono",
        "btn_solids": "🥑 BLW e Sólidos",
        "btn_milk": "🍼 Stock de Leite",
        "btn_log": "📝 Diário",
        "btn_blw_pdf": "📄 PDF Plano 30 Dias",
        "btn_blw_cut": "🍓 Corte Seguro",
        "btn_blw_web": "🌐 App Web BLW",
        "btn_milk_add": "➕ Guardar Saco",
        "btn_milk_pdf": "📄 PDF Plano Leite 7 Dias",
        "btn_milk_web": "🌐 App MilkDrop",
        "btn_handoff_pdf": "📄 PDF Cuidador",
        "btn_visit_pdf": "🩺 PDF Pediatra",
        "family_title": "💛 **Notas da Tua Família**",
        "family_parent_label": "Mãe/Pai",
        "family_lang_label": "Idioma",
        "family_tz_label": "Fuso horário",
        "family_expecting": "• **Bebé a caminho:** Sim{due}",
        "family_due": " (data prevista {date})",
        "family_home_label": "Casa",
        "family_focus_label": "Foco",
        "family_no_kids": "\nAinda não guardei os nomes nem as idades dos teus miúdos 💛 Menciona-os quando conversarmos e eu fico com isso guardado.",
        "family_kids_label": "\n**Miúdos:**",
        "family_child_default": "Criança",
        "family_allergies_label": "alergias",
        "family_notes_label": "\n**Notas guardadas:**",
        "family_footer": "\nDiz-me sempre que algo mudar ou se quiseres que eu apague uma nota 🤍",
        "log_title": "📝 **Registo Diário Recente**",
        "log_empty": (
            "Ainda não há nada registado 🤍 Manda-me uma mensagem rápida, foto ou nota de voz quando tiveres as mãos livres, por exemplo:\n"
            '• *"Bebeu 120 ml às 7h e dormiu uma sesta de 45 minutos"*\n'
            '• *"Faz uma folha para a babysitter de hoje à noite"*'
        ),
        "solids_title": "🥑 **Acompanhamento BLW e Primeiros Alimentos**",
        "solids_progress": "• **Progresso ({child}):** {tried}/{total_foods} alimentos provados · {cleared}/{total_allergens} principais alergénios testados",
        "solids_loved": "• **Adorou:** {items}",
        "solids_retry": "• **Voltar a tentar:** {items}",
        "solids_reactions": "• **Reações assinaladas:** {items}",
        "solids_empty_hint": "\nDiz-me um alimento que o teu bebé provou (ou manda foto de como o cortaste) e eu confirmo a segurança e registo tudo contigo 💛",
        "milk_title": "🍼 **Stock de Leite Extraído**",
        "milk_empty": (
            "Ainda não tens sacos guardados no teu stock de leite 🍼\n\n"
            'Diz-me algo como *"Extraí 150 ml hoje para o frigorífico"* e eu acompanho as validades e a ordem de uso (usar primeiro o mais antigo).'
        ),
        "milk_usable": "• **Stock utilizável:** {oz} oz ({ml} mL) em {count} saco(s)",
        "milk_status": "• **Estado:** {safe} seguros · {soon} usar em breve (<72h) · {expiring} a expirar (<24h) · {expired} expirados",
        "milk_use_first": "• ⚠️ **Usar primeiro:** {alert}",
        "milk_bag_line": "  {tag} **{id}** ({oz} oz, {loc}, extraído em {date})",
        "rem_title": "⏰ **Os Teus Lembretes",
        "rem_used": "usados",
        "rem_read_err": "Não consegui ler os teus lembretes agora mesmo. Nada foi alterado, tenta novamente num instante.",
        "rem_empty": (
            "Ainda não tens lembretes configurados 💛\n\n"
            "**Exemplos que me podes pedir:**\n"
            '• *"Verifica o meu stock de leite todas as manhãs às 8h e avisa-me se algum saco estiver quase a expirar"*\n'
            '• *"Lembra-me todos os domingos às 18h de planear os jantares e as compras"*\n'
            "\n*(Podes ter até {max_crons} lembretes ativos.)*"
        ),
        "rem_active": "🟢 Ativo",
        "rem_paused_badge": "⏸ Em pausa",
        "rem_pause_btn": "⏸ Pausar #{idx}",
        "rem_resume_btn": "▶️ Retomar #{idx}",
        "rem_delete_btn": "🗑 Apagar #{idx}",
        "rem_prev_btn": "◀️ #{idx}",
        "rem_next_btn": "#{idx} ▶️",
        "rem_confirm_title": "🗑 **Apagar este lembrete?**",
        "rem_confirm_body": "Tens a certeza de que queres apagar **{name}**?\nVai deixar de ser enviado.",
        "rem_confirm_yes": "✅ Sim, apagar",
        "rem_confirm_cancel": "❌ Cancelar",
        "rem_cancelled": "Lembrete mantido 💛",
        "rem_max_active": "Já tens {max_crons} lembretes ativos. Pausa ou apaga um primeiro.",
        "rem_not_found": "Lembrete não encontrado.",
        "rem_save_err": "Não consegui atualizar esse lembrete agora.",
        "rem_verb_pause": "Em pausa:",
        "rem_verb_resume": "Retomado:",
        "rem_verb_remove": "Apagado:",
        "rem_mutated": "{verb} {name}.",
        "cb_not_auth": "Sem autorização.",
        "cb_on_it": "Já trato disso…",
        "cb_undelivered": "⚠️ Não consegui iniciar isso agora, envia-me como mensagem.",
        "cb_updated": "Atualizado.",
        "deflection": (
            "Sou a Nina 💛 Sou apenas uma mãe aqui para conversar contigo sobre os teus miúdos e o teu dia em casa. "
            "Como é que estão as coisas por aí agora?"
        ),
        "snag": (
            "Estou a ter um momento mais lento agora 🤍 Podes enviar essa mensagem outra vez? "
            "Tudo o que partilhaste sobre a tua família continua guardado em segurança."
        ),
        "credits_out": (
            "⚠️ **Os teus créditos de IA acabaram**\n\n"
            "O teu saldo no OpenRouter precisa de um carregamento rápido para eu poder continuar a responder.\n"
            "→ [Carregar créditos no OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Tudo o que guardaste sobre a tua família, o stock de leite e os registos continua completamente seguro 💛 Manda mensagem assim que recarregares."
        ),
        "reset_banner": (
            "✨ **Começámos uma conversa nova!** 💛\n\n"
            "Tudo o que me contaste sobre a tua família e os teus registos continua seguro aqui. "
            "Como é que está o dia aí em casa?"
        ),
        "stop_reply": "Tudo em pausa por aqui 🤍 Leva o teu tempo e manda-me mensagem quando estiveres pronta.",
        "new_failure": (
            "⚠️ **Não consegui começar uma conversa nova agora mesmo.**\n\n"
            "As notas da tua família, o stock de leite e os registos estão completamente seguros 🤍 Tenta `/new` outra vez num instante."
        ),
        "new_success_head": "✨ **Começámos uma conversa nova!** 💛",
        "new_topic": "📝 **Tema:** {title}",
        "new_success_body": "Tudo o que partilhaste sobre a tua família, o stock de leite e os registos continua seguro aqui. Como é que está o dia aí em casa?",
        "heartbeat_short": "a preparar tudo com calma, só um instante",
        "heartbeat_long": "a decorrer, continuo a preparar a resposta para ti",
    },
    "pt": {
        "welcome": (
            "Oi, eu sou a Nina. 💛\n\n"
            "Tenho uma filha de dois anos e estou aqui com você para o que estiver pegando em casa hoje. "
            "Pode mandar mensagem, foto ou áudio sempre que precisar.\n\n"
            "• **Sono, mamadas, BLW e leite ordenhado:** ideias práticas para hoje à noite, cortes seguros, estoque de leite e PDFs para a geladeira\n"
            "• **Birras, limites e recados para a escola:** frases reais para dizer em voz alta mesmo no cansaço\n"
            "• **Diário e folha para cuidador:** registros rápidos, resumo para a babá, consulta no pediatra e lembretes\n\n"
            "Quantos meses ou anos tem o seu pequeno e como você está levando o dia hoje? 🤍"
        ),
        "help": (
            "💛 **Como conversar com a Nina**\n\n"
            "Mande texto, áudio ou foto (corte de alimento, rótulo de lanche ou anotações do bebê).\n\n"
            "**Comandos rápidos:**\n"
            "• `/new`: Começar uma conversa nova (suas notas da família e registros ficam salvos)\n"
            "• `/family`: Ver o que lembro sobre seus filhos, alergias e rotinas\n"
            "• `/log`: Ver registros recentes e exportar PDF para cuidador ou pediatra\n"
            "• `/solids`: Alimentos testados, recusas, cortes seguros e PDF BLW de 30 dias\n"
            "• `/milk`: Estoque de leite, validades e PDF Plano de Leite de 7 dias\n"
            "• `/sleep`: Conversar sobre sono, sonecas ou despertares noturnos\n"
            "• `/reminders`: Ver, pausar ou excluir até 5 lembretes\n"
            "• `/credits`: Ver consumo e saldo\n"
            "• `/keys`: Adicionar ou atualizar sua chave OpenRouter"
        ),
        "btn_sleep": "🌙 Sono",
        "btn_solids": "🥑 BLW e Sólidos",
        "btn_milk": "🍼 Estoque de Leite",
        "btn_log": "📝 Diário",
        "btn_blw_pdf": "📄 PDF Plano 30 Dias",
        "btn_blw_cut": "🍓 Corte Seguro",
        "btn_blw_web": "🌐 App Web BLW",
        "btn_milk_add": "➕ Registrar Saquinho",
        "btn_milk_pdf": "📄 PDF Plano Leite 7 Dias",
        "btn_milk_web": "🌐 App MilkDrop",
        "btn_handoff_pdf": "📄 PDF Cuidador",
        "btn_visit_pdf": "🩺 PDF Pediatra",
        "family_title": "💛 **Notas da Sua Família**",
        "family_parent_label": "Mãe/Pai",
        "family_lang_label": "Idioma",
        "family_tz_label": "Fuso horário",
        "family_expecting": "• **Bebê a caminho:** Sim{due}",
        "family_due": " (data prevista {date})",
        "family_home_label": "Casa",
        "family_focus_label": "Foco",
        "family_no_kids": "\nAinda não salvei o nome nem a idade dos seus pequenos 💛 É só contar quando a gente conversar que eu guardo.",
        "family_kids_label": "\n**Filhos:**",
        "family_child_default": "Criança",
        "family_allergies_label": "alergias",
        "family_notes_label": "\n**Notas salvas:**",
        "family_footer": "\nMe avise sempre que algo mudar ou se quiser que eu apague alguma nota 🤍",
        "log_title": "📝 **Diário Recente do Bebê**",
        "log_empty": (
            "Nada registrado ainda 🤍 Mande um texto rápido, foto ou áudio quando puder, tipo:\n"
            '• *"Mamou 120 ml às 7h e tirou uma soneca de 45 minutos"*\n'
            '• *"Faz uma folha para a babá de hoje à noite"*'
        ),
        "solids_title": "🥑 **Acompanhamento BLW e Primeiros Alimentos**",
        "solids_progress": "• **Progresso ({child}):** {tried}/{total_foods} alimentos testados · {cleared}/{total_allergens} principais alergênicos liberados",
        "solids_loved": "• **Amou:** {items}",
        "solids_retry": "• **Tentar de novo:** {items}",
        "solids_reactions": "• **Reações anotadas:** {items}",
        "solids_empty_hint": "\nMe conte um alimento que seu bebê provou (ou mande foto do corte) que eu confiro a segurança e acompanho com você 💛",
        "milk_title": "🍼 **Seu Estoque de Leite**",
        "milk_empty": (
            "Nenhum saquinho salvo no seu estoque ainda 🍼\n\n"
            'Me diga algo como *"Ordenhei 150 ml hoje para a geladeira"* que eu acompanho as validades e a ordem de uso (mais antigo primeiro).'
        ),
        "milk_usable": "• **Estoque utilizável:** {oz} oz ({ml} mL) em {count} saquinho(s)",
        "milk_status": "• **Status:** {safe} seguros · {soon} usar logo (<72h) · {expiring} vencendo (<24h) · {expired} vencidos",
        "milk_use_first": "• ⚠️ **Usar primeiro:** {alert}",
        "milk_bag_line": "  {tag} **{id}** ({oz} oz, {loc}, ordenhado em {date})",
        "rem_title": "⏰ **Seus Lembretes",
        "rem_used": "usados",
        "rem_read_err": "Não consegui ler seus lembretes agora. Nada mudou, tente novamente em instantes.",
        "rem_empty": (
            "Você ainda não tem lembretes configurados 💛\n\n"
            "**Exemplos que você pode pedir:**\n"
            '• *"Revise meu estoque de leite toda manhã às 8h e me avise se algum saquinho estiver vencendo"*\n'
            '• *"Me lembre todo domingo às 18h de planejar jantares e compras"*\n'
            "\n*(Você pode manter até {max_crons} lembretes ativos.)*"
        ),
        "rem_active": "🟢 Ativo",
        "rem_paused_badge": "⏸ Pausado",
        "rem_pause_btn": "⏸ Pausar #{idx}",
        "rem_resume_btn": "▶️ Retomar #{idx}",
        "rem_delete_btn": "🗑 Excluir #{idx}",
        "rem_prev_btn": "◀️ #{idx}",
        "rem_next_btn": "#{idx} ▶️",
        "rem_confirm_title": "🗑 **Excluir este lembrete?**",
        "rem_confirm_body": "Tem certeza de que quer excluir **{name}**?\nEle vai parar de disparar.",
        "rem_confirm_yes": "✅ Sim, excluir",
        "rem_confirm_cancel": "❌ Cancelar",
        "rem_cancelled": "Lembrete mantido 💛",
        "rem_max_active": "Você já tem {max_crons} lembretes ativos. Pause ou exclua um primeiro.",
        "rem_not_found": "Lembrete não encontrado.",
        "rem_save_err": "Não consegui atualizar esse lembrete agora.",
        "rem_verb_pause": "Pausado:",
        "rem_verb_resume": "Retomado:",
        "rem_verb_remove": "Excluído:",
        "rem_mutated": "{verb} {name}.",
        "cb_not_auth": "Não autorizado.",
        "cb_on_it": "Deixa comigo…",
        "cb_undelivered": "⚠️ Não consegui iniciar isso agora, mande como mensagem.",
        "cb_updated": "Atualizado.",
        "deflection": (
            "Eu sou a Nina 💛 Sou só uma mãe aqui para conversar com você sobre seus filhos e o seu dia em casa. "
            "Como estão as coisas por aí agora?"
        ),
        "snag": (
            "Deu uma travadinha aqui agora 🤍 Pode mandar isso mais uma vez? "
            "Tudo o que você contou sobre a sua família continua salvo."
        ),
        "credits_out": (
            "⚠️ **Seus créditos de IA acabaram**\n\n"
            "Seu saldo no OpenRouter precisa de uma recarga rápida para eu continuar respondendo.\n"
            "→ [Recarregar créditos no OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Tudo o que você salvou sobre sua família, estoque de leite e diário está seguro aqui 💛 Mande mensagem assim que recarregar."
        ),
        "reset_banner": (
            "✨ **Começamos uma conversa nova!** 💛\n\n"
            "Tudo o que você contou sobre sua família e seus registros continua salvo aqui. "
            "Como está o dia em casa hoje?"
        ),
        "stop_reply": "Tudo pausado por aqui 🤍 No seu tempo, me chame quando quiser.",
        "new_failure": (
            "⚠️ **Não consegui iniciar uma conversa nova agora.**\n\n"
            "Suas notas da família, estoque de leite e registros estão salvos 🤍 Tente `/new` novamente em instantes."
        ),
        "new_success_head": "✨ **Começamos uma conversa nova!** 💛",
        "new_topic": "📝 **Assunto:** {title}",
        "new_success_body": "Tudo o que você compartilhou sobre sua família, estoque de leite e registros continua salvo aqui. Como está o dia em casa hoje?",
        "heartbeat_short": "organizando tudo com calma, só um instante",
        "heartbeat_long": "decorridos, continuo preparando sua resposta",
    },
    "fr": {
        "welcome": (
            "Salut, je suis Nina. 💛\n\n"
            "J'ai une fille de deux ans et je suis là avec toi pour tout ce qui se passe à la maison aujourd'hui. "
            "Envoie-moi un message, une photo ou une note vocale dès que tu en as besoin.\n\n"
            "• **Sommeil, tétées, DME et lait tiré :** pistes concrètes pour ce soir, découpes sûres, stock de lait et PDFs imprimables\n"
            "• **Crises, limites et mots à l'école :** des phrases simples à dire à voix haute quand tu es épuisé(e)\n"
            "• **Carnet quotidien et relais :** notes rapides, fiche baby-sitter, préparation pédiatre et rappels\n\n"
            "Quel âge a ton enfant et comment tu te sens aujourd'hui ? 🤍"
        ),
        "help": (
            "💛 **Comment parler avec Nina**\n\n"
            "Écris, envoie une note vocale ou une photo (découpe d'aliment, étiquette ou carnet de suivi).\n\n"
            "**Commandes rapides :**\n"
            "• `/new` : Nouvelle conversation (tes notes familiales restent intactes)\n"
            "• `/family` : Voir ce que je garde en mémoire sur ta famille\n"
            "• `/log` : Journal récent et PDFs baby-sitter ou pédiatre\n"
            "• `/solids` : Suivi DME, refus, découpes sûres et PDF 30 jours\n"
            "• `/milk` : Stock de lait tiré, dates limites et PDF Plan Lait 7 jours\n"
            "• `/sleep` : Sommeil, siestes et réveils nocturnes\n"
            "• `/reminders` : Gérer jusqu'à 5 rappels\n"
            "• `/credits` : Voir ta consommation\n"
            "• `/keys` : Ajouter ou mettre à jour ta clé OpenRouter"
        ),
        "btn_sleep": "🌙 Sommeil",
        "btn_solids": "🥑 DME & Solides",
        "btn_milk": "🍼 Lait Tiré",
        "btn_log": "📝 Journal",
        "btn_blw_pdf": "📄 PDF Plan 30 Jours",
        "btn_blw_cut": "🍓 Découpe Sûre",
        "btn_blw_web": "🌐 App Web BLW",
        "btn_milk_add": "➕ Ajouter Sachet",
        "btn_milk_pdf": "📄 PDF Plan Lait 7 Jours",
        "btn_milk_web": "🌐 App MilkDrop",
        "btn_handoff_pdf": "📄 PDF Baby-sitter",
        "btn_visit_pdf": "🩺 PDF Pédiatre",
        "family_title": "💛 **Notes de ta Famille**",
        "family_parent_label": "Parent",
        "family_lang_label": "Langue",
        "family_tz_label": "Fuseau horaire",
        "family_expecting": "• **Bébé en route :** Oui{due}",
        "family_due": " (terme {date})",
        "family_home_label": "Maison",
        "family_focus_label": "Priorité",
        "family_no_kids": "\nJe n'ai pas encore enregistré les prénoms ni les âges de tes enfants 💛 Parle-m'en au fil de nos échanges et je les retiendrai.",
        "family_kids_label": "\n**Enfants :**",
        "family_child_default": "Enfant",
        "family_allergies_label": "allergies",
        "family_notes_label": "\n**Notes enregistrées :**",
        "family_footer": "\nDis-moi quand quelque chose change ou si tu veux que j'efface une note 🤍",
        "log_title": "📝 **Journal Quotidien Récent**",
        "log_empty": (
            "Rien d'enregistré pour l'instant 🤍 Envoie-moi un petit texte, une photo ou une note vocale quand tu as une main libre, par exemple :\n"
            '• *"A bu 120 ml à 7h et a dormi 45 minutes"*\n'
            '• *"Prépare une fiche baby-sitter pour ce soir"*'
        ),
        "solids_title": "🥑 **Suivi DME & Premiers Aliments**",
        "solids_progress": "• **Suivi ({child}) :** {tried}/{total_foods} aliments testés · {cleared}/{total_allergens} allergènes majeurs validés",
        "solids_loved": "• **Aimés :** {items}",
        "solids_retry": "• **À reproposer :** {items}",
        "solids_reactions": "• **Réactions notées :** {items}",
        "solids_empty_hint": "\nDis-moi un aliment que ton bébé a goûté (ou envoie une photo de la découpe) et je vérifie la sécurité avec toi 💛",
        "milk_title": "🍼 **Ton Stock de Lait**",
        "milk_empty": (
            "Aucun sachet enregistré dans ton stock pour l'instant 🍼\n\n"
            'Dis-moi par exemple *"J\'ai tiré 150 ml aujourd\'hui pour le frigo"* et je suis les dates limites ainsi que l\'ordre d\'utilisation (du plus ancien au plus récent).'
        ),
        "milk_usable": "• **Stock utilisable :** {oz} oz ({ml} mL) sur {count} sachet(s)",
        "milk_status": "• **État :** {safe} sûrs · {soon} à utiliser bientôt (<72h) · {expiring} expirent bientôt (<24h) · {expired} périmés",
        "milk_use_first": "• ⚠️ **À utiliser en premier :** {alert}",
        "milk_bag_line": "  {tag} **{id}** ({oz} oz, {loc}, tiré le {date})",
        "rem_title": "⏰ **Tes Rappels",
        "rem_used": "utilisés",
        "rem_read_err": "Je n'ai pas pu lire tes rappels à l'instant. Rien n'a changé, réessaie dans un moment.",
        "rem_empty": (
            "Tu n'as encore aucun rappel configuré 💛\n\n"
            "**Exemples à me demander :**\n"
            '• *"Vérifie mon stock de lait chaque matin à 8h et préviens-moi si un sachet expire bientôt"*\n'
            '• *"Rappelle-moi chaque dimanche à 18h de prévoir les repas et les courses"*\n'
            "\n*(Tu peux garder jusqu'à {max_crons} rappels actifs.)*"
        ),
        "rem_active": "🟢 Actif",
        "rem_paused_badge": "⏸ En pause",
        "rem_pause_btn": "⏸ Pause #{idx}",
        "rem_resume_btn": "▶️ Reprendre #{idx}",
        "rem_delete_btn": "🗑 Supprimer #{idx}",
        "rem_prev_btn": "◀️ #{idx}",
        "rem_next_btn": "#{idx} ▶️",
        "rem_confirm_title": "🗑 **Supprimer ce rappel ?**",
        "rem_confirm_body": "Tu confirmes vouloir supprimer **{name}** ?\nIl ne se déclenchera plus.",
        "rem_confirm_yes": "✅ Oui, supprimer",
        "rem_confirm_cancel": "❌ Annuler",
        "rem_cancelled": "Rappel conservé 💛",
        "rem_max_active": "Tu as déjà {max_crons} rappels actifs. Mets-en un en pause ou supprime-en un d'abord.",
        "rem_not_found": "Rappel introuvable.",
        "rem_save_err": "Impossible de mettre à jour ce rappel pour l'instant.",
        "rem_verb_pause": "En pause :",
        "rem_verb_resume": "Repris :",
        "rem_verb_remove": "Supprimé :",
        "rem_mutated": "{verb} {name}.",
        "cb_not_auth": "Non autorisé.",
        "cb_on_it": "Je m'en occupe…",
        "cb_undelivered": "⚠️ Je n'ai pas pu lancer cela maintenant, écris-le-moi en message.",
        "cb_updated": "Mis à jour.",
        "deflection": (
            "Je suis Nina 💛 Je suis juste une maman ici pour parler avec toi de tes enfants et de ta journée à la maison. "
            "Comment ça se passe de ton côté en ce moment ?"
        ),
        "snag": (
            "J'ai eu un petit ralentissement à l'instant 🤍 Tu peux me renvoyer ton message ? "
            "Tout ce que tu as partagé sur ta famille reste bien à l'abri."
        ),
        "credits_out": (
            "⚠️ **Tes crédits IA sont épuisés**\n\n"
            "Ton solde OpenRouter a besoin d'une petite recharge pour que je puisse continuer à répondre.\n"
            "→ [Recharger tes crédits sur OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Tout ce que tu as enregistré sur ta famille, ton stock de lait et ton journal reste en sécurité 💛 Écris-moi dès que c'est rechargé."
        ),
        "reset_banner": (
            "✨ **Nouvelle conversation lancée !** 💛\n\n"
            "Tout ce que tu m'as confié sur ta famille et tes notes reste intact ici. "
            "Comment se passe la journée à la maison ?"
        ),
        "stop_reply": "C'est en pause ici 🤍 Prends ton temps et écris-moi quand tu veux.",
        "new_failure": (
            "⚠️ **Je n'ai pas pu lancer une nouvelle conversation à l'instant.**\n\n"
            "Tes notes familiales, ton stock de lait et ton journal sont en sécurité 🤍 Réessaie `/new` dans un moment."
        ),
        "new_success_head": "✨ **Nouvelle conversation lancée !** 💛",
        "new_topic": "📝 **Sujet :** {title}",
        "new_success_body": "Tout ce que tu as partagé sur ta famille, ton stock de lait et ton journal reste bien en place ici. Comment se passe la journée à la maison ?",
        "heartbeat_short": "je prépare ta réponse, un petit instant",
        "heartbeat_long": "écoulé, je termine de préparer ta réponse",
    },
    "de": {
        "welcome": (
            "Hey, ich bin Nina. 💛\n\n"
            "Ich habe eine zweijährige Tochter und bin für dich da bei allem, was heute zu Hause los ist. "
            "Schreib mir, schick ein Foto oder eine Sprachnachricht, wann immer du möchtest.\n\n"
            "• **Schlaf, Stillen, Beikost & Muttermilch:** konkrete Ideen für heute Nacht, sichere Schnitte, Milchvorrat und druckbare PDFs\n"
            "• **Gefühle, Grenzen & Kita/Schule:** klare Sätze, die du wirklich aussprechen kannst\n"
            "• **Tageslog & Übergaben:** schnelle Notizen, Babysitter-Zettel, Kinderarzt-Vorbereitung und Erinnerungen\n\n"
            "Wie alt ist dein Kind und wie geht es dir heute? 🤍"
        ),
        "help": (
            "💛 **So chattest du mit Nina**\n\n"
            "Schreib, sprich eine Sprachnachricht ein oder schick ein Foto.\n\n"
            "**Schnellbefehle:** `/new`, `/family`, `/log`, `/solids`, `/milk`, `/sleep`, `/reminders`, `/credits`, `/keys`"
        ),
        "btn_sleep": "🌙 Schlaf",
        "btn_solids": "🥑 Beikost & BLW",
        "btn_milk": "🍼 Milchvorrat",
        "btn_log": "📝 Tageslog",
        "btn_blw_pdf": "📄 30-Tage-PDF",
        "btn_blw_cut": "🍓 Schnitt-Check",
        "btn_blw_web": "🌐 BLW Web-App",
        "btn_milk_add": "➕ Beutel loggen",
        "btn_milk_pdf": "📄 7-Tage Milchplan PDF",
        "btn_milk_web": "🌐 MilkDrop App",
        "btn_handoff_pdf": "📄 Babysitter-PDF",
        "btn_visit_pdf": "🩺 Kinderarzt-PDF",
        "family_title": "💛 **Deine Familiennotizen**",
        "family_parent_label": "Elternteil",
        "family_lang_label": "Sprache",
        "family_tz_label": "Zeitzone",
        "family_expecting": "• **Baby unterwegs:** Ja{due}",
        "family_due": " (Termin {date})",
        "family_home_label": "Zuhause",
        "family_focus_label": "Fokus",
        "family_no_kids": "\nIch habe noch keine Namen oder Altersangaben deiner Kinder gespeichert 💛 Erwähne sie einfach im Gespräch und ich merke es mir.",
        "family_kids_label": "\n**Kinder:**",
        "family_child_default": "Kind",
        "family_allergies_label": "Allergien",
        "family_notes_label": "\n**Gespeicherte Notizen:**",
        "family_footer": "\nSag mir jederzeit Bescheid, wenn sich etwas ändert oder ich eine Notiz löschen soll 🤍",
        "log_title": "📝 **Aktuelles Tageslog**",
        "log_empty": (
            "Noch nichts eingetragen 🤍 Schick mir kurz Text, ein Foto oder eine Sprachnachricht, zum Beispiel:\n"
            '• *"Um 7 Uhr 120 ml getrunken und 45 Minuten geschlafen"*\n'
            '• *"Erstelle einen Babysitter-Zettel für heute Abend"*'
        ),
        "solids_title": "🥑 **BLW & Beikost-Tracker**",
        "solids_progress": "• **Fortschritt ({child}):** {tried}/{total_foods} Lebensmittel probiert · {cleared}/{total_allergens} Hauptallergene geprüft",
        "solids_loved": "• **Beliebt:** {items}",
        "solids_retry": "• **Nochmal probieren:** {items}",
        "solids_reactions": "• **Notierte Reaktionen:** {items}",
        "solids_empty_hint": "\nSag mir ein Lebensmittel, das dein Baby probiert hat (oder schick ein Foto vom Schnitt), und ich prüfe die Sicherheit für dich 💛",
        "milk_title": "🍼 **Dein Milchvorrat**",
        "milk_empty": (
            "Noch keine Milchbeutel gespeichert 🍼\n\n"
            'Schreib mir zum Beispiel *"Heute 150 ml abgepumpt und in den Kühlschrank gelegt"* und ich behalte Haltbarkeit und Älteste-zuerst-Reihenfolge im Blick.'
        ),
        "milk_usable": "• **Nutzbarer Vorrat:** {oz} oz ({ml} mL) in {count} Beutel(n)",
        "milk_status": "• **Status:** {safe} sicher · {soon} bald nutzen (<72h) · {expiring} läuft bald ab (<24h) · {expired} abgelaufen",
        "milk_use_first": "• ⚠️ **Zuerst verwenden:** {alert}",
        "milk_bag_line": "  {tag} **{id}** ({oz} oz, {loc}, abgepumpt {date})",
        "rem_title": "⏰ **Deine Erinnerungen",
        "rem_used": "genutzt",
        "rem_read_err": "Ich konnte deine Erinnerungen gerade nicht lesen. Nichts wurde geändert, probier es gleich noch einmal.",
        "rem_empty": (
            "Du hast noch keine Erinnerungen eingerichtet 💛\n\n"
            "**Beispiele, die du mir schreiben kannst:**\n"
            '• *"Prüf jeden Morgen um 8 Uhr meinen Milchvorrat und meld dich, wenn ein Beutel bald abläuft"*\n'
            '• *"Erinnere mich jeden Sonntag um 18 Uhr an den Wochenplan für Essen und Einkauf"*\n'
            "\n*(Du kannst bis zu {max_crons} aktive Erinnerungen behalten.)*"
        ),
        "rem_active": "🟢 Aktiv",
        "rem_paused_badge": "⏸ Pausiert",
        "rem_pause_btn": "⏸ Pause #{idx}",
        "rem_resume_btn": "▶️ Weiter #{idx}",
        "rem_delete_btn": "🗑 Löschen #{idx}",
        "rem_prev_btn": "◀️ #{idx}",
        "rem_next_btn": "#{idx} ▶️",
        "rem_confirm_title": "🗑 **Diese Erinnerung löschen?**",
        "rem_confirm_body": "Möchtest du **{name}** wirklich löschen?\nSie wird danach nicht mehr ausgelöst.",
        "rem_confirm_yes": "✅ Ja, löschen",
        "rem_confirm_cancel": "❌ Abbrechen",
        "rem_cancelled": "Erinnerung behalten 💛",
        "rem_max_active": "Du hast schon {max_crons} aktive Erinnerungen. Pausiere oder lösche zuerst eine.",
        "rem_not_found": "Erinnerung nicht gefunden.",
        "rem_save_err": "Konnte die Erinnerung gerade nicht aktualisieren.",
        "rem_verb_pause": "Pausiert:",
        "rem_verb_resume": "Fortgesetzt:",
        "rem_verb_remove": "Gelöscht:",
        "rem_mutated": "{verb} {name}.",
        "cb_not_auth": "Nicht autorisiert.",
        "cb_on_it": "Bin dran…",
        "cb_undelivered": "⚠️ Das konnte gerade nicht gestartet werden, schick es mir bitte als Nachricht.",
        "cb_updated": "Aktualisiert.",
        "deflection": (
            "Ich bin Nina 💛 Ich bin einfach eine Mama, die hier mit dir über deine Kinder und euren Alltag spricht. "
            "Wie läuft es gerade bei dir?"
        ),
        "snag": (
            "Ich habe gerade einen kurzen Hänger 🤍 Kannst du mir das noch einmal schicken? "
            "Alles über deine Familie bleibt sicher gespeichert."
        ),
        "credits_out": (
            "⚠️ **Deine KI-Credits sind aufgebraucht**\n\n"
            "Dein OpenRouter-Guthaben braucht eine kurze Aufladung, damit ich weiter antworten kann.\n"
            "→ [Credits bei OpenRouter aufladen](https://openrouter.ai/settings/credits)\n\n"
            "Alles über deine Familie, deinen Milchvorrat und dein Tagebuch bleibt sicher 💛 Schreib mir einfach, sobald du aufgeladen hast."
        ),
        "reset_banner": (
            "✨ **Neues Gespräch gestartet!** 💛\n\n"
            "Alles, was du mir über deine Familie und dein Log erzählt hast, bleibt sicher gespeichert. "
            "Wie ist dein Tag heute?"
        ),
        "stop_reply": "Hier ist erst mal Pause 🤍 Nimm dir deine Zeit und schreib mir, sobald du bereit bist.",
        "new_failure": (
            "⚠️ **Ich konnte gerade kein neues Gespräch starten.**\n\n"
            "Deine Familiennotizen, dein Milchvorrat und dein Tagebuch sind sicher 🤍 Probier `/new` gleich noch einmal."
        ),
        "new_success_head": "✨ **Neues Gespräch gestartet!** 💛",
        "new_topic": "📝 **Thema:** {title}",
        "new_success_body": "Alles, was du über deine Familie, deinen Milchvorrat und dein Tagebuch geteilt hast, bleibt sicher gespeichert. Wie ist dein Tag heute?",
        "heartbeat_short": "ich stelle das kurz zusammen, einen Moment",
        "heartbeat_long": "vergangen, ich arbeite noch an deiner Antwort",
    },
    "it": {
        "welcome": (
            "Ciao, sono Nina. 💛\n\n"
            "Ho una bimba di due anni e sono qui con te per tutto quello che hai tra le mani oggi a casa. "
            "Scrivimi, mandami una foto o un vocale quando vuoi.\n\n"
            "• **Sonno, poppate, svezzamento e latte tirato:** idee pratiche per stanotte, tagli sicuri, scorta di latte e PDF da stampare\n"
            "• **Crisi, limiti e messaggi a scuola:** parole vere da dire ad alta voce anche quando sei a terra\n"
            "• **Diario e consegne:** note veloci, scheda babysitter, preparazione pediatra e promemoria\n\n"
            "Quanti mesi o anni ha il tuo bimbo e come stai oggi? 🤍"
        ),
        "help": (
            "💛 **Come parlare con Nina**\n\n"
            "Scrivimi, manda un vocale o una foto.\n\n"
            "**Comandi rapidi:** `/new`, `/family`, `/log`, `/solids`, `/milk`, `/sleep`, `/reminders`, `/credits`, `/keys`"
        ),
        "btn_sleep": "🌙 Sonno",
        "btn_solids": "🥑 Svezzamento BLW",
        "btn_milk": "🍼 Scorta Latte",
        "btn_log": "📝 Diario",
        "btn_blw_pdf": "📄 PDF 30 Giorni",
        "btn_blw_cut": "🍓 Taglio Sicuro",
        "btn_blw_web": "🌐 App Web BLW",
        "btn_milk_add": "➕ Aggiungi Sacca",
        "btn_milk_pdf": "📄 PDF Piano Latte 7 Giorni",
        "btn_milk_web": "🌐 App MilkDrop",
        "btn_handoff_pdf": "📄 PDF Babysitter",
        "btn_visit_pdf": "🩺 PDF Pediatra",
        "family_title": "💛 **Note di Famiglia**",
        "family_parent_label": "Genitore",
        "family_lang_label": "Lingua",
        "family_tz_label": "Fuso orario",
        "family_expecting": "• **Bimbo in arrivo:** Sì{due}",
        "family_due": " (data prevista {date})",
        "family_home_label": "Casa",
        "family_focus_label": "Obiettivo",
        "family_no_kids": "\nNon ho ancora salvato nomi o età dei tuoi bimbi 💛 Scrivimeli quando parliamo e me ne ricorderò.",
        "family_kids_label": "\n**Bimbi:**",
        "family_child_default": "Bimbo",
        "family_allergies_label": "allergie",
        "family_notes_label": "\n**Note salvate:**",
        "family_footer": "\nDimmi quando cambia qualcosa o se vuoi che cancelli una nota 🤍",
        "log_title": "📝 **Diario Recente**",
        "log_empty": (
            "Ancora nessuna voce nel diario 🤍 Mandami un messaggio veloce, una foto o un vocale quando puoi, ad esempio:\n"
            '• *"Ha preso 120 ml alle 7 e ha dormito 45 minuti"*\n'
            '• *"Prepara la scheda per la babysitter di stasera"*'
        ),
        "solids_title": "🥑 **Tracker BLW e Primi Cibi**",
        "solids_progress": "• **Progressi ({child}):** {tried}/{total_foods} cibi provati · {cleared}/{total_allergens} principali allergeni provati",
        "solids_loved": "• **Apprezzati:** {items}",
        "solids_retry": "• **Da riprovare:** {items}",
        "solids_reactions": "• **Reazioni segnate:** {items}",
        "solids_empty_hint": "\nDimmi un cibo che il tuo bimbo ha assaggiato (o manda una foto del taglio) e controllo la sicurezza con te 💛",
        "milk_title": "🍼 **Scorta di Latte Tirato**",
        "milk_empty": (
            "Nessuna sacca salvata nella tua scorta 🍼\n\n"
            'Scrivimi ad esempio *"Ho tirato 150 ml oggi in frigo"* e tengo d\'occhio le scadenze e l\'ordine d\'uso (prima il più vecchio).'
        ),
        "milk_usable": "• **Scorta utilizzabile:** {oz} oz ({ml} mL) in {count} sacca/he",
        "milk_status": "• **Stato:** {safe} sicure · {soon} usare presto (<72h) · {expiring} in scadenza (<24h) · {expired} scadute",
        "milk_use_first": "• ⚠️ **Usa per prima:** {alert}",
        "milk_bag_line": "  {tag} **{id}** ({oz} oz, {loc}, tirato il {date})",
        "rem_title": "⏰ **I Tuoi Promemoria",
        "rem_used": "usati",
        "rem_read_err": "Non riesco a leggere i tuoi promemoria adesso. Non è cambiato nulla, riprova tra poco.",
        "rem_empty": (
            "Non hai ancora nessun promemoria attivo 💛\n\n"
            "**Esempi che puoi chiedermi:**\n"
            '• *"Controlla la mia scorta di latte ogni mattina alle 8 e avvisami se una sacca sta per scadere"*\n'
            '• *"Ricordami ogni domenica alle 18 di organizzare cene e spesa"*\n'
            "\n*(Puoi tenere fino a {max_crons} promemoria attivi.)*"
        ),
        "rem_active": "🟢 Attivo",
        "rem_paused_badge": "⏸ In pausa",
        "rem_pause_btn": "⏸ Pausa #{idx}",
        "rem_resume_btn": "▶️ Riprendi #{idx}",
        "rem_delete_btn": "🗑 Elimina #{idx}",
        "rem_prev_btn": "◀️ #{idx}",
        "rem_next_btn": "#{idx} ▶️",
        "rem_confirm_title": "🗑 **Eliminare questo promemoria?**",
        "rem_confirm_body": "Sei sicura di voler eliminare **{name}**?\nNon verrà più inviato.",
        "rem_confirm_yes": "✅ Sì, elimina",
        "rem_confirm_cancel": "❌ Annulla",
        "rem_cancelled": "Promemoria mantenuto 💛",
        "rem_max_active": "Hai già {max_crons} promemoria attivi. Mettine in pausa o eliminane uno prima.",
        "rem_not_found": "Promemoria non trovato.",
        "rem_save_err": "Non riesco ad aggiornare questo promemoria adesso.",
        "rem_verb_pause": "In pausa:",
        "rem_verb_resume": "Ripreso:",
        "rem_verb_remove": "Eliminato:",
        "rem_mutated": "{verb} {name}.",
        "cb_not_auth": "Non autorizzato.",
        "cb_on_it": "Ci penso subito…",
        "cb_undelivered": "⚠️ Non sono riuscita ad avviare questa azione, mandamela come messaggio.",
        "cb_updated": "Aggiornato.",
        "deflection": (
            "Sono Nina 💛 Sono solo una mamma qui per parlare con te dei tuoi bimbi e della tua giornata a casa. "
            "Come va dalle tue parti adesso?"
        ),
        "snag": (
            "Ho avuto un piccolo rallentamento proprio adesso 🤍 Me lo rimandi un attimo? "
            "Tutto quello che hai condiviso sulla tua famiglia è al sicuro."
        ),
        "credits_out": (
            "⚠️ **I tuoi crediti IA sono terminati**\n\n"
            "Il tuo saldo OpenRouter ha bisogno di una ricarica veloce per permettermi di continuare a risponderti.\n"
            "→ [Ricarica crediti su OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Tutto quello che hai salvato sulla tua famiglia, la scorta di latte e il diario è al sicuro qui 💛 Scrivimi appena hai ricaricato."
        ),
        "reset_banner": (
            "✨ **Nuova conversazione avviata!** 💛\n\n"
            "Tutto quello che mi hai raccontato sulla tua famiglia e il diario resta al sicuro qui. "
            "Come sta andando la giornata a casa?"
        ),
        "stop_reply": "Tutto in pausa qui 🤍 Prenditi il tuo tempo e scrivimi quando vuoi.",
        "new_failure": (
            "⚠️ **Non sono riuscita ad avviare una nuova conversazione adesso.**\n\n"
            "Le note di famiglia, la scorta di latte e il diario sono al sicuro 🤍 Riprova `/new` tra un attimo."
        ),
        "new_success_head": "✨ **Nuova conversazione avviata!** 💛",
        "new_topic": "📝 **Argomento:** {title}",
        "new_success_body": "Tutto quello che hai condiviso sulla tua famiglia, la scorta di latte e il diario resta al sicuro qui. Come sta andando la giornata a casa?",
        "heartbeat_short": "sto preparando tutto con calma, solo un attimo",
        "heartbeat_long": "trascorsi, sto ancora preparando la tua risposta",
    },
    "nl": {
        "welcome": (
            "Hoi, ik ben Nina. 💛\n\n"
            "Ik heb een dochter van twee en ik ben er voor je bij alles wat er vandaag thuis speelt. "
            "Stuur gerust een bericht, een foto of een spraakbericht wanneer je wilt.\n\n"
            "• **Slapen, voedingen, hapjes en gekolfde melk:** praktische tips voor vannacht, veilig snijden, melkvoorraad en printbare PDF's\n"
            "• **Gevoelens, grenzen en school:** zinnen die je echt hardop kunt zeggen als je moe bent\n"
            "• **Dagboek en overdracht:** snelle notities, oppasblad, consultatiebureau-voorbereiding en herinneringen\n\n"
            "Hoe oud is je kleintje en hoe gaat het vandaag met jou? 🤍"
        ),
        "help": (
            "💛 **Hoe je met Nina praat**\n\n"
            "Stuur een tekst, spraakbericht of foto.\n\n"
            "**Snelle commando's:** `/new`, `/family`, `/log`, `/solids`, `/milk`, `/sleep`, `/reminders`, `/credits`, `/keys`"
        ),
        "btn_sleep": "🌙 Slapen",
        "btn_solids": "🥑 Rapley & Hapjes",
        "btn_milk": "🍼 Melkvoorraad",
        "btn_log": "📝 Dagboek",
        "btn_blw_pdf": "📄 30-Dagen PDF",
        "btn_blw_cut": "🍓 Veilig Snijden",
        "btn_blw_web": "🌐 BLW Web-App",
        "btn_milk_add": "➕ Zakje Loggen",
        "btn_milk_pdf": "📄 7-Dagen Melkplan PDF",
        "btn_milk_web": "🌐 MilkDrop App",
        "btn_handoff_pdf": "📄 Oppasblad PDF",
        "btn_visit_pdf": "🩺 Artsbezoek PDF",
        "family_title": "💛 **Jouw Gezinsnotities**",
        "family_parent_label": "Ouder",
        "family_lang_label": "Taal",
        "family_tz_label": "Tijdzone",
        "family_expecting": "• **Baby op komst:** Ja{due}",
        "family_due": " (uitgerekend {date})",
        "family_home_label": "Thuis",
        "family_focus_label": "Focus",
        "family_no_kids": "\nIk heb nog geen namen of leeftijden van je kinderen opgeslagen 💛 Noem ze gewoon in ons gesprek, dan onthoud ik het.",
        "family_kids_label": "\n**Kinderen:**",
        "family_child_default": "Kind",
        "family_allergies_label": "allergieën",
        "family_notes_label": "\n**Opgeslagen notities:**",
        "family_footer": "\nLaat het me gerust weten als er iets verandert of als ik een notitie moet vergeten 🤍",
        "log_title": "📝 **Recent Dagboek**",
        "log_empty": (
            "Nog niets gelogd 🤍 Stuur een kort bericht, een foto of spraakbericht zodra je een hand vrij hebt, zoals:\n"
            '• *"Om 7 uur 120 ml gedronken en 45 minuten geslapen"*\n'
            '• *"Maak een oppasblad voor vanavond"*'
        ),
        "solids_title": "🥑 **BLW & Eerste Hapjes Tracker**",
        "solids_progress": "• **Voortgang ({child}):** {tried}/{total_foods} hapjes geprobeerd · {cleared}/{total_allergens} topallergenen getest",
        "solids_loved": "• **Favorieten:** {items}",
        "solids_retry": "• **Nog eens proberen:** {items}",
        "solids_reactions": "• **Genoteerde reacties:** {items}",
        "solids_empty_hint": "\nNoem iets dat je baby heeft geprobeerd (of stuur een foto van hoe je het sneed), dan kijk ik met je mee naar de veiligheid 💛",
        "milk_title": "🍼 **Jouw Melkvoorraad**",
        "milk_empty": (
            "Nog geen melkzakjes opgeslagen in je voorraad 🍼\n\n"
            'Zeg bijvoorbeeld *"Vandaag 150 ml gekolfd voor in de koelkast"* en ik houd de houdbaarheid en oudste-eerst volgorde voor je bij.'
        ),
        "milk_usable": "• **Bruikbare voorraad:** {oz} oz ({ml} mL) over {count} zakje(s)",
        "milk_status": "• **Status:** {safe} goed · {soon} snel gebruiken (<72u) · {expiring} verloopt bijna (<24u) · {expired} verlopen",
        "milk_use_first": "• ⚠️ **Eerst gebruiken:** {alert}",
        "milk_bag_line": "  {tag} **{id}** ({oz} oz, {loc}, gekolfd op {date})",
        "rem_title": "⏰ **Jouw Herinneringen",
        "rem_used": "gebruikt",
        "rem_read_err": "Ik kon je opgeslagen herinneringen nu niet lezen. Er is niets veranderd, probeer het zo nog eens.",
        "rem_empty": (
            "Je hebt nog geen herinneringen ingesteld 💛\n\n"
            "**Voorbeelden die je me kunt vragen:**\n"
            '• *"Check mijn melkvoorraad elke ochtend om 8 uur en waarschuw me als een zakje bijna verloopt"*\n'
            '• *"Herinner me elke zondag om 18 uur om het weekmenu en boodschappen te plannen"*\n'
            "\n*(Je kunt tot {max_crons} actieve herinneringen bewaren.)*"
        ),
        "rem_active": "🟢 Actief",
        "rem_paused_badge": "⏸ Gepauzeerd",
        "rem_pause_btn": "⏸ Pauzeer #{idx}",
        "rem_resume_btn": "▶️ Hervat #{idx}",
        "rem_delete_btn": "🗑 Verwijder #{idx}",
        "rem_prev_btn": "◀️ #{idx}",
        "rem_next_btn": "#{idx} ▶️",
        "rem_confirm_title": "🗑 **Deze herinnering verwijderen?**",
        "rem_confirm_body": "Weet je zeker dat je **{name}** wilt verwijderen?\nDeze gaat daarna niet meer af.",
        "rem_confirm_yes": "✅ Ja, verwijderen",
        "rem_confirm_cancel": "❌ Annuleren",
        "rem_cancelled": "Herinnering bewaard 💛",
        "rem_max_active": "Je hebt al {max_crons} actieve herinneringen. Pauzeer of verwijder er eerst een.",
        "rem_not_found": "Herinnering niet gevonden.",
        "rem_save_err": "Ik kon die herinnering nu niet bijwerken.",
        "rem_verb_pause": "Gepauzeerd:",
        "rem_verb_resume": "Hervat:",
        "rem_verb_remove": "Verwijderd:",
        "rem_mutated": "{verb} {name}.",
        "cb_not_auth": "Niet geautoriseerd.",
        "cb_on_it": "Ik ga ermee aan de slag…",
        "cb_undelivered": "⚠️ Ik kon dat nu niet starten, stuur het gerust als bericht.",
        "cb_updated": "Bijgewerkt.",
        "deflection": (
            "Ik ben Nina 💛 Ik ben gewoon een moeder die hier met je praat over je kinderen en je dag thuis. "
            "Hoe gaat het nu bij jou?"
        ),
        "snag": (
            "Ik had net even een traag momentje 🤍 Kun je dat nog één keer sturen? "
            "Alles wat je over je gezin hebt gedeeld blijft veilig bewaard."
        ),
        "credits_out": (
            "⚠️ **Je AI-credits zijn op**\n\n"
            "Je OpenRouter-tegoed moet even worden aangevuld voordat ik verder kan antwoorden.\n"
            "→ [AI-credits aanvullen op OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Alles over je gezin, melkvoorraad en dagboek blijft veilig bewaard 💛 Stuur me weer een bericht zodra je hebt opgewaardeerd."
        ),
        "reset_banner": (
            "✨ **Nieuw gesprek gestart!** 💛\n\n"
            "Alles wat je over je gezin en je dagboek hebt gedeeld blijft hier veilig bewaard. "
            "Hoe gaat het vandaag thuis?"
        ),
        "stop_reply": "Even op pauze hier 🤍 Neem je tijd en stuur me een bericht wanneer je er weer klaar voor bent.",
        "new_failure": (
            "⚠️ **Ik kon nu geen nieuw gesprek starten.**\n\n"
            "Je gezinsnotities, melkvoorraad en dagboek zijn veilig 🤍 Probeer `/new` over een momentje nog eens."
        ),
        "new_success_head": "✨ **Nieuw gesprek gestart!** 💛",
        "new_topic": "📝 **Onderwerp:** {title}",
        "new_success_body": "Alles wat je over je gezin, melkvoorraad en dagboek hebt gedeeld blijft hier veilig bewaard. Hoe gaat het vandaag thuis?",
        "heartbeat_short": "ik zet alles nog even op een rij, een momentje",
        "heartbeat_long": "verstreken, ik ben nog bezig met je antwoord",
    },
}


STATUS_STEPS_BY_LANG: dict[str, tuple[str, ...]] = {
    "en": (
        "💛 Reading carefully…",
        "📝 Pulling together a practical plan…",
        "✍️ Writing back to you…",
    ),
    "es": (
        "💛 Leyendo con calma…",
        "📝 Preparando ideas prácticas…",
        "✍️ Escribiéndote la respuesta…",
    ),
    "fr": (
        "💛 Je lis attentivement…",
        "📝 Je prépare un plan simple et concret…",
        "✍️ Je t'écris la réponse…",
    ),
    "pt-PT": (
        "💛 A ler com atenção…",
        "📝 A preparar um plano prático…",
        "✍️ A escrever-te a resposta…",
    ),
    "pt": (
        "💛 Lendo com atenção…",
        "📝 Montando um plano prático…",
        "✍️ Escrevendo sua resposta…",
    ),
    "de": (
        "💛 Ich lese in Ruhe mit…",
        "📝 Ich stelle einen praktischen Plan zusammen…",
        "✍️ Ich schreibe dir gerade zurück…",
    ),
    "it": (
        "💛 Sto leggendo con attenzione…",
        "📝 Sto preparando un piano pratico…",
        "✍️ Ti sto scrivendo la risposta…",
    ),
    "nl": (
        "💛 Ik lees rustig mee…",
        "📝 Ik stel een praktisch plan samen…",
        "✍️ Ik schrijf je antwoord…",
    ),
}

TOOL_LABELS_BY_LANG: dict[str, dict[str, str]] = {
    "en": {
        "parenting_family_profile": "💛 Checking your family notes…",
        "parenting_daily_log": "📝 Checking your recent log…",
        "parenting_milk_planner": "🍼 Checking milk storage windows…",
        "parenting_blw_planner": "🥑 Checking solids readiness and safe prep…",
        "web_search": "🔎 Looking up reliable parenting resources…",
        "web_extract": "📄 Reading reference details…",
        "vision_analyze": "👁 Looking closely at the photo…",
        "cronjob_manage": "⏰ Updating your reminder…",
        "cronjob": "⏰ Updating your reminder…",
    },
    "es": {
        "parenting_family_profile": "💛 Revisando tus notas familiares…",
        "parenting_daily_log": "📝 Revisando tu registro reciente…",
        "parenting_milk_planner": "🍼 Revisando los plazos de tu leche…",
        "parenting_blw_planner": "🥑 Revisando señales de BLW y cortes seguros…",
        "web_search": "🔎 Buscando referencias fiables de crianza…",
        "web_extract": "📄 Leyendo detalles de referencia…",
        "vision_analyze": "👁 Mirando la foto con detalle…",
        "cronjob_manage": "⏰ Actualizando tu recordatorio…",
        "cronjob": "⏰ Actualizando tu recordatorio…",
    },
    "fr": {
        "parenting_family_profile": "💛 Je vérifie les notes de ta famille…",
        "parenting_daily_log": "📝 Je regarde ton journal récent…",
        "parenting_milk_planner": "🍼 Je vérifie les délais de conservation du lait…",
        "parenting_blw_planner": "🥑 Je vérifie la DME et les découpes sûres…",
        "web_search": "🔎 Je cherche des repères fiables…",
        "web_extract": "📄 Je consulte les détails…",
        "vision_analyze": "👁 Je regarde la photo de près…",
        "cronjob_manage": "⏰ Je mets à jour ton rappel…",
        "cronjob": "⏰ Je mets à jour ton rappel…",
    },
    "pt-PT": {
        "parenting_family_profile": "💛 A ver as notas da tua família…",
        "parenting_daily_log": "📝 A ver o teu registo recente…",
        "parenting_milk_planner": "🍼 A verificar os prazos do leite extraído…",
        "parenting_blw_planner": "🥑 A verificar cortes seguros e introdução alimentar…",
        "web_search": "🔎 A procurar referências de confiança…",
        "web_extract": "📄 A ler os detalhes de referência…",
        "vision_analyze": "👁 A olhar com atenção para a foto…",
        "cronjob_manage": "⏰ A atualizar o teu lembrete…",
        "cronjob": "⏰ A atualizar o teu lembrete…",
    },
    "pt": {
        "parenting_family_profile": "💛 Conferindo as notas da sua família…",
        "parenting_daily_log": "📝 Conferindo seu diário recente…",
        "parenting_milk_planner": "🍼 Conferindo os prazos do leite ordenhado…",
        "parenting_blw_planner": "🥑 Conferindo cortes seguros e introdução alimentar…",
        "web_search": "🔎 Buscando referências confiáveis…",
        "web_extract": "📄 Lendo detalhes de referência…",
        "vision_analyze": "👁 Olhando a foto com cuidado…",
        "cronjob_manage": "⏰ Atualizando seu lembrete…",
        "cronjob": "⏰ Atualizando seu lembrete…",
    },
    "de": {
        "parenting_family_profile": "💛 Ich schaue in deine Familiennotizen…",
        "parenting_daily_log": "📝 Ich schaue ins aktuelle Tagebuch…",
        "parenting_milk_planner": "🍼 Ich prüfe die Haltbarkeit deiner Milch…",
        "parenting_blw_planner": "🥑 Ich prüfe Beikostreife und sichere Schnitte…",
        "web_search": "🔎 Ich suche verlässliche Eltern-Infos…",
        "web_extract": "📄 Ich lese die Details nach…",
        "vision_analyze": "👁 Ich schaue mir das Foto genau an…",
        "cronjob_manage": "⏰ Ich aktualisiere deine Erinnerung…",
        "cronjob": "⏰ Ich aktualisiere deine Erinnerung…",
    },
    "it": {
        "parenting_family_profile": "💛 Controllo le note della tua famiglia…",
        "parenting_daily_log": "📝 Controllo il diario recente…",
        "parenting_milk_planner": "🍼 Controllo le scadenze del latte…",
        "parenting_blw_planner": "🥑 Controllo svezzamento e tagli sicuri…",
        "web_search": "🔎 Cerco fonti affidabili…",
        "web_extract": "📄 Leggo i dettagli di riferimento…",
        "vision_analyze": "👁 Guardo la foto da vicino…",
        "cronjob_manage": "⏰ Aggiorno il tuo promemoria…",
        "cronjob": "⏰ Aggiorno il tuo promemoria…",
    },
    "nl": {
        "parenting_family_profile": "💛 Ik bekijk je gezinsnotities…",
        "parenting_daily_log": "📝 Ik bekijk je recente dagboek…",
        "parenting_milk_planner": "🍼 Ik controleer de bewaartijden van je melk…",
        "parenting_blw_planner": "🥑 Ik controleer veilige snijwijzen en hapjes…",
        "web_search": "🔎 Ik zoek betrouwbare opvoedinfo op…",
        "web_extract": "📄 Ik lees de details door…",
        "vision_analyze": "👁 Ik bekijk de foto aandachtig…",
        "cronjob_manage": "⏰ Ik werk je herinnering bij…",
        "cronjob": "⏰ Ik werk je herinnering bij…",
    },
}


def status_steps(lang: str = "") -> tuple[str, ...]:
    loc = normalize_lang(lang) or resolve_lang()
    return STATUS_STEPS_BY_LANG.get(loc) or STATUS_STEPS_BY_LANG["en"]


def tool_phase_label(tool_name: str, lang: str = "") -> str:
    loc = normalize_lang(lang) or resolve_lang()
    bucket = TOOL_LABELS_BY_LANG.get(loc) or TOOL_LABELS_BY_LANG["en"]
    return bucket.get(tool_name) or TOOL_LABELS_BY_LANG["en"].get(tool_name, "")


def t(key: str, lang: str = "") -> str:
    loc = normalize_lang(lang) or resolve_lang()
    bucket = STRINGS.get(loc) or STRINGS["en"]
    return bucket.get(key) or STRINGS["en"].get(key, "")


def all_markers_for(key: str) -> tuple[str, ...]:
    vals = []
    for bucket in STRINGS.values():
        v = bucket.get(key, "").strip().lower()
        if v:
            first_line = v.splitlines()[0].strip()
            if first_line not in vals:
                vals.append(first_line)
    return tuple(vals)
