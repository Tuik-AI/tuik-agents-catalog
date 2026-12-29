"""4-language i18n helper for linkedin-telegram (en-US, es-ES, fr-FR, pt-PT)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from li_config import profile_dir

SUPPORTED_LANGS: tuple[str, ...] = ("en-US", "es-ES", "fr-FR", "pt-PT")
DEFAULT_LANG = "en-US"

_PREFIX_MAP: dict[str, str] = {
    "en": "en-US",
    "es": "es-ES",
    "fr": "fr-FR",
    "pt": "pt-PT",
}


def normalize_lang(raw: str | None, *, default: str = DEFAULT_LANG) -> str:
    """Normalize a locale string to en-US, es-ES, fr-FR, or pt-PT."""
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

    file_val = _read_dotenv_lang(profile_dir() / ".env")
    if file_val:
        return normalize_lang(file_val)

    env_val = os.environ.get("TUIK_AGENT_LANG", "").strip()
    return normalize_lang(env_val) if env_val else DEFAULT_LANG


STRINGS: dict[str, dict[str, Any]] = {
    "en-US": {
        "welcome": (
            "✍️ **Hey, welcome to your LinkedIn Agent!**\n\n"
            "I help you write LinkedIn posts, comments, and replies that actually sound like you. "
            "Tell me a rough idea or hold the mic and ramble for 45 seconds, and I'll pitch a few sharp hooks first so you pick the angle you like. "
            "Nothing ever goes live without your okay.\n\n"
            "To get your real voice down first, paste up to 4 posts you've written or drop your LinkedIn profile link right here."
        ),
        "help": (
            "✍️ **What we can work on together on LinkedIn:**\n\n"
            "• **Voice note to post:** Hold the mic for 30 to 60 seconds and ramble a raw take\n"
            "• **3-Hook preview first:** Share a topic and tap your favorite angle before I draft the full post\n"
            "• **Founder & company visuals:** Tap **Add Image** or **Add Infographic** on any draft (drop a headshot or brand photo if you want)\n"
            "• **Match your real voice:** Save up to 4 posts you like plus 2 styles you never want to sound like\n"
            "• **Comments, replies & repurposing:** Drop any LinkedIn link, article, or rough note\n"
            "• **Publish or schedule:** Nothing goes live until you tap to approve\n\n"
            "**Shortcuts:** /new · /style · /ideas · /drafts · /connect · /reminders · /credits · /keys"
        ),
        "white_label_deflection": (
            "I'm your LinkedIn Agent, here to help you write, refine, and publish LinkedIn content in your voice. "
            "I can't share internal setup details, so let me know what post or idea you'd like to work on next."
        ),
        "credits_exhausted": (
            "⚠️ **Your AI credits ran out**\n\n"
            "Your OpenRouter balance needs a quick top-up before I can keep writing.\n"
            "→ [Top up OpenRouter credits](https://openrouter.ai/settings/credits)\n\n"
            "Your saved writing style, examples, and drafts are all completely safe. Just message me again once topped up!"
        ),
        "snag_temp": "I hit a temporary snag finishing that request. Could you try once more? Your saved writing style and drafts are safe.",
        "stopped": "Stopped the current task. Send a new message whenever you're ready.",
        "new_session_prefix": "✨ **Fresh chat started",
        "new_session_header": "✨ **Fresh chat started**",
        "new_session_header_titled": "✨ **Fresh chat started: {title}**",
        "new_session_ready_both": "Your writing style ({examples} {ex_word}) and {drafts} saved {dr_word} are ready.",
        "new_session_ready_style": "Your writing style ({examples} {ex_word}) is ready whenever you want to write.",
        "new_session_no_style": "Your writing style isn't set up yet. Send /style anytime so posts match your voice.",
        "new_session_footer": "Send a rough thought, voice note, or LinkedIn link whenever you're ready to draft a post or reply.",
        "ex_singular": "example",
        "ex_plural": "examples",
        "dr_singular": "draft",
        "dr_plural": "drafts",
        "fallback_steps": (
            "✍️ Crafting and polishing your LinkedIn content…",
            "🧹 Refining hooks, flow & natural phrasing…",
            "✨ Finishing your LinkedIn draft…",
        ),
        "tool_phases": {
            "linkedin_voice_get": "🎨 Loading your writing voice & story bank…",
            "linkedin_voice_save_example": "💾 Saving your writing example…",
            "linkedin_voice_save_profile": "💾 Saving your writing style profile…",
            "linkedin_voice_save_negative_example": "💾 Saving your anti-example…",
            "linkedin_story_bank_get": "🎨 Loading your writing voice & story bank…",
            "linkedin_draft_save": "💾 Saving your LinkedIn draft…",
            "linkedin_search_posts": "🔎 Researching what's landing on LinkedIn…",
            "linkedin_fetch_post": "🔎 Reading that LinkedIn post & context…",
            "linkedin_fetch_comments": "💬 Reviewing the LinkedIn comment thread…",
            "linkedin_fetch_user_posts": "🔎 Studying LinkedIn posts & style…",
            "linkedin_fetch_profile": "🔎 Checking the LinkedIn profile…",
            "web_search": "🔎 Checking live sources & context…",
            "web_extract": "📄 Reading reference link…",
            "vision_analyze": "👁️ Reviewing your image…",
            "delegate_task": "✍️ Writing & shaping your draft in your voice…",
            "linkedin_check_post": "🧹 Polishing hooks, rhythm & natural phrasing…",
            "image_generate": "🎨 Generating your LinkedIn visual…",
            "linkedin_zernio_connect_url": "🔗 Preparing your LinkedIn sign-in link…",
            "linkedin_zernio_publish": "🚀 Preparing your LinkedIn post…",
            "linkedin_zernio_list_posts": "📋 Checking your LinkedIn queue…",
            "linkedin_zernio_analytics": "📊 Pulling your LinkedIn post stats…",
            "cronjob_manage": "⏰ Updating your posting reminder…",
            "cronjob": "⏰ Updating your posting reminder…",
        },
        "heartbeat_default_stem": "⏳ Working on your LinkedIn content",
        "heartbeat_short": "{stem} (working in the background, please wait a moment)…",
        "heartbeat_long": "{stem} ({elapsed} elapsed, working in the background, please wait a few minutes)…",
        "style_header_prefix": "🎨 **Your Writing Style",
        "style_header": "🎨 **Your Writing Style ({ex_count}/{max_ex} examples · {neg_count}/{max_neg} anti-examples)**\n",
        "style_voice_line": "• **Voice:** {author_name} ({kind})",
        "style_tone_line": "• **Tone:** {tone}",
        "style_audience_line": "• **Audience:** {audience}",
        "style_pillars_line": "• **Pillars:** {pillars}",
        "style_examples_heading": "**Saved examples (sound like this):**",
        "style_example_item": "{slot}. **{title}** ({kind}, {words} words)",
        "style_examples_remaining": "\nYou can add **{remaining} more** anytime: paste a post or send your LinkedIn profile URL.",
        "style_examples_full": "\nAll 4 voice slots are filled! Tell me anytime if you want to replace slots 1 to 4.",
        "style_anti_heading": "\n**Anti-examples (never sound like this):**",
        "style_anti_empty": (
            "\n🚫 **Styles to avoid:** Save up to **2 posts you dislike** "
            "(tap **Add Anti-Example** below) so I never drift toward tones you hate."
        ),
        "style_empty": (
            "You haven't added any writing examples yet, and this is the #1 thing that makes your posts sound like you instead of AI.\n\n"
            "Send up to **4 posts or articles you've written**, drop your **LinkedIn profile URL**, or tap a button below to start!"
        ),
        "drafts_header": "📝 **Your LinkedIn Drafts & Queue**\n",
        "drafts_empty": "No drafts or scheduled posts yet. Tell me a topic or story and I'll write your first draft!",
        "drafts_scheduled_heading": "**Scheduled on LinkedIn:**",
        "drafts_scheduled_fallback": "scheduled",
        "drafts_recent_heading": "**Recent posts & drafts:**",
        "drafts_item": "• **{title}** ({words} words){badge}{score}{image}",
        "draft_badge_published": " · ✅ published",
        "draft_badge_scheduled": " · 🗓 scheduled",
        "draft_badge_draft": " · 📝 draft",
        "drafts_ready": " · ready",
        "drafts_needs_polish": " · needs polish",
        "drafts_image_attached": " · image attached",
        "connect_unavailable": "Publishing service is unavailable right now.",
        "connect_status_header": "🔗 **LinkedIn Publishing Status: Connected ({count} {acct_word})**\n",
        "acct_singular": "account",
        "acct_plural": "accounts",
        "connect_active": "🟢 Active",
        "connect_reconnect": "🟠 Needs reconnect",
        "connect_add_more": "\nNeed to add another profile or company page? → [Tap here to connect LinkedIn]({auth_url})",
        "connect_card_unlinked": (
            "🔗 **Connect Your LinkedIn Account**\n\n"
            "No LinkedIn profile or company page is linked yet. Tap the button below to connect in one step so I can publish, "
            "schedule, and track your post analytics (I will **never** post without your OK).\n\n"
            "→ [Tap here to connect LinkedIn]({auth_url})"
        ),
        "connect_failed": "⚠️ Couldn't start LinkedIn sign-in right now. Please try `/connect` again in a moment.",
        "ideas_prompt_topic": (
            '💡 Got it! Send me a quick reply saying "Give me 3 LinkedIn post ideas about {topic}" '
            "and I'll research live posts in your niche and pitch 3 disruptive hooks in your voice!"
        ),
        "ideas_prompt_empty": (
            "💡 **Want 3 tailored LinkedIn post ideas?**\n\n"
            'Just reply with a topic, industry, or rough experience (e.g. "AI agents for small businesses" or '
            '"a hiring mistake I made") and I\'ll scan what\'s working on LinkedIn right now and pitch 3 hooks in your style.'
        ),
        "reminders_header_prefix": "⏰ **Your LinkedIn Reminders (",
        "reminders_empty": (
            "⏰ **Your LinkedIn Reminders (0/{max_crons} active)**\n\n"
            "You don't have any posting reminders yet.\n\n"
            "Just ask in plain English. For example:\n"
            '• "Send me 3 post ideas every Monday at 8:30 AM"\n'
            '• "Remind me every Thursday at 9 AM to draft next week\'s post"'
        ),
        "reminders_header": "⏰ **Your LinkedIn Reminders ({active}/{max_crons} active)**\n",
        "reminders_active": "🟢 Active",
        "reminders_paused": "⏸ Paused",
        "reminders_tap_hint": "\nTap a button below, or use `/reminders pause 1` / `/reminders remove 1`.",
        "reminders_page_hint": "\nControls shown for reminder #{idx} ({page} of {total}).",
        "reminders_not_found": "Couldn't find reminder #{num}. Send `/reminders` to see your numbered list.",
        "cron_not_found": "That reminder wasn't found.",
        "cron_system_locked": "Built-in background jobs can't be modified here.",
        "cron_max_active": "You already have {max_crons}/{max_crons} active reminders. Pause or remove one first.",
        "cron_resumed": "Resumed '{name}'.",
        "cron_paused": "Paused '{name}'.",
        "cron_removed": "Removed '{name}'.",
        "cron_unsupported": "Unsupported reminder action.",
        "cron_save_failed": "Couldn't update that reminder right now.",
        "confirm_reminder_delete": "⚠️ Remove reminder **{name}**?\n\nTap **Approve** below to confirm or **Cancel** to keep it.",
        "btn_hook_1": "Hook 1",
        "btn_hook_2": "Hook 2",
        "btn_hook_3": "Hook 3",
        "btn_fresh_hooks": "🔄 3 Fresh Hooks",
        "btn_opt_1": "✅ Option 1",
        "btn_opt_2": "✅ Option 2",
        "btn_opt_other": "💡 Different Idea",
        "btn_publish": "🚀 Publish Now",
        "btn_schedule": "🗓 Schedule Best Slot",
        "btn_retry_visual": "🔄 Try Different Visual",
        "btn_tweak_post": "✏️ Tweak Post",
        "btn_add_image": "🖼 Add Image",
        "btn_add_infographic": "📊 Add Infographic",
        "btn_tweak_story": "✏️ Tweak Story",
        "btn_humanize": "🧹 Humanize More",
        "btn_keep_text": "✅ Keep Text Only",
        "btn_rewrite_hook": "✏️ Rewrite Hook",
        "btn_paste_posts": "📝 Paste My Posts",
        "btn_import_url": "🔍 Import From My URL",
        "btn_interview": "🎙 Style Interview",
        "btn_add_anti": "🚫 Add Anti-Example",
        "btn_pause_num": "⏸ Pause #{idx}",
        "btn_resume_num": "▶️ Resume #{idx}",
        "btn_remove_num": "🗑 Remove #{idx}",
        "btn_prev_page": "◀ Prev",
        "btn_next_page": "Next ▶",
        "btn_cancel": "✖️ Cancel",
        "btn_approve_remove": "🗑 Approve Remove",
        "btn_approve_cancel_post": "🗑 Approve Cancel Post",
        "btn_approve_reset_voice": "🗑 Approve Reset Style",
        "btn_approve_delete_draft": "🗑 Approve Delete Draft",
        "link_topup_openrouter": "💳 Top Up OpenRouter",
        "link_openrouter_keys": "🔑 OpenRouter Keys",
        "link_connect_zernio": "🚀 Connect Zernio",
        "link_connect_treg": "⚡ Connect treg.to",
        "link_topup_treg": "💳 Top Up treg.to",
        "link_connect_linkedin": "🔗 Connect LinkedIn Account",
        "link_view_post": "🔗 View Post on LinkedIn",
        "link_view_profile": "🔗 View LinkedIn Profile",
        "link_view_page": "🔗 View LinkedIn Page",
        "link_tap_below": "Tap the button below to open the link.",
        "link_button_below": "the button below",
        "prompt_publish": "Approved, please publish that draft to LinkedIn right now (and attach the draft's image_path if we generated or attached an image).",
        "prompt_schedule": "Approved, please schedule that draft for the next best LinkedIn posting window (and attach the draft's image_path if we generated or attached an image).",
        "prompt_rewrite": "Please pitch 3 sharper, more disruptive Hook + Re-hook pairs (~8 words max each) so I can pick one.",
        "prompt_humanize": "Please run another strict humanize & anti-AI-slop pass on that draft so it sounds even more natural in my voice.",
        "prompt_add_image": (
            "I want to add a corporate or founder LinkedIn image to that draft. "
            "Using linkedin-image-creator, suggest the 2 best visual directions for this post "
            "and invite me to drop up to 3 reference photos (like a headshot, product shot, or brand style) "
            "or tell you Option 1/2 to generate right away."
        ),
        "prompt_infographic": (
            "I want to add a clean infographic for that draft. "
            "Using linkedin-infographic, suggest the 2 best layout and visual look options for this post "
            "using only friendly, plain-English names (never technical slugs or internal names), "
            "and invite me to reply 1, 2, or drop a brand logo/color screenshot to match."
        ),
        "prompt_keep_text": (
            "Keep this post text-only, I'm happy with the story as-is. "
            "Please mark it ready to publish now or schedule for the next best slot."
        ),
        "prompt_opt_1": "Approved, go with Option 1 and generate that visual now.",
        "prompt_opt_2": "Approved, go with Option 2 and generate that visual now.",
        "prompt_opt_other": (
            "Neither Option 1 nor Option 2 feels quite right, pitch 2 fresh visual concepts first "
            "and wait for my approval before generating anything."
        ),
        "prompt_retry_visual": (
            "Let's try a different visual for this draft, pitch 2 fresh visual concepts first "
            "and wait for my approval before generating anything."
        ),
        "prompt_pick_hook_1": "I pick Hook 1, please write the full LinkedIn post using Hook 1 in my voice.",
        "prompt_pick_hook_2": "I pick Hook 2, please write the full LinkedIn post using Hook 2 in my voice.",
        "prompt_pick_hook_3": "I pick Hook 3, please write the full LinkedIn post using Hook 3 in my voice.",
        "prompt_fresh_hooks": "None of those 3 quite hit, please pitch 3 fresh, more disruptive Hook + Re-hook pairs from different angles.",
        "prompt_paste_examples": "I want to paste my example posts/articles now so you can learn my writing style.",
        "prompt_import_url": "I want to import my writing style automatically from my LinkedIn profile URL.",
        "prompt_interview": "Let's do a quick 5-question style and Story Bank interview so you learn my voice.",
        "prompt_add_anti_example": "I want to save a 'never sound like this' anti-example post so you know what tone or style I hate.",
        "prompt_drafts": "Show me my recent saved LinkedIn drafts and scheduled posts.",
        "prompt_ideas": "Pitch 3 fresh, sharp LinkedIn post hook ideas in my voice.",
        "cb_working": "Got it, working on it…",
        "cb_send_failed": "Couldn't send that. Please tap again or type your choice.",
        "cb_start_failed": "I couldn't start that action. Send a quick message first so this chat is active, then tap the button again.",
        "cb_unavailable": "This action is unavailable right now.",
        "cb_not_authorized": "Not authorized.",
        "cb_out_of_date": "That button is out of date.",
        "cb_reminder_invalid": "That reminder button is no longer valid.",
        "cb_cancelled": "Cancelled.",
        "cb_cancelled_msg": "Cancelled. Nothing was changed.",
        "cb_confirm_expired": "That confirmation button has expired. Please try again.",
        "cb_post_cancelled": "✅ Scheduled LinkedIn post cancelled.",
        "cb_voice_reset_done": "✅ Your saved writing style has been reset.",
        "cb_draft_deleted": "✅ Deleted draft **{title}**.",
        "cb_reminder_removed": "✅ Removed reminder **{name}**.",
        "cb_action_failed": "⚠️ Couldn't complete that action: {error}",
    },
    "es-ES": {
        "welcome": (
            "✍️ **¡Hola, bienvenido a tu Agente de LinkedIn!**\n\n"
            "Te ayudo a escribir publicaciones, comentarios y respuestas en LinkedIn que suenen de verdad a ti. "
            "Cuéntame una idea en bruto o mantén el micro 45 segundos hablando con naturalidad y primero te propondré varios ganchos para que elijas el enfoque que prefieras. "
            "Nada se publica sin tu aprobación.\n\n"
            "Para captar primero tu voz real, pega hasta 4 publicaciones que hayas escrito o comparte aquí el enlace de tu perfil de LinkedIn."
        ),
        "help": (
            "✍️ **Lo que podemos trabajar juntos en LinkedIn:**\n\n"
            "• **Nota de voz a publicación:** Mantén el micrófono entre 30 y 60 segundos y cuenta tu idea en bruto\n"
            "• **3 ganchos primero:** Comparte un tema y elige tu enfoque favorito antes de redactar el texto completo\n"
            "• **Imágenes e infografías:** Pulsa **Añadir imagen** o **Añadir infografía** en cualquier borrador (puedes subir una foto tuya o de marca)\n"
            "• **Tu voz real:** Guarda hasta 4 publicaciones tuyas más 2 estilos que nunca quieras imitar\n"
            "• **Comentarios, respuestas y reciclaje:** Pega cualquier enlace de LinkedIn, artículo o nota rápida\n"
            "• **Publicar o programar:** Nada sale en directo hasta que pulses aprobar\n\n"
            "**Atajos:** /new · /style · /ideas · /drafts · /connect · /reminders · /credits · /keys"
        ),
        "white_label_deflection": (
            "Soy tu Agente de LinkedIn, aquí para ayudarte a redactar, pulir y publicar contenido de LinkedIn con tu voz. "
            "No puedo compartir detalles internos de configuración, así que dime en qué publicación o idea quieres trabajar ahora."
        ),
        "credits_exhausted": (
            "⚠️ **Se agotaron tus créditos de IA**\n\n"
            "Tu saldo de OpenRouter necesita una recarga rápida para poder seguir escribiendo.\n"
            "→ [Recargar créditos en OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Tu estilo guardado, ejemplos y borradores siguen totalmente a salvo. Escríbeme de nuevo en cuanto recargues."
        ),
        "snag_temp": "He tenido un pequeño contratiempo al terminar esa petición. ¿Puedes intentarlo otra vez? Tu estilo y tus borradores están a salvo.",
        "stopped": "Tarea actual detenida. Envíame un mensaje nuevo cuando quieras.",
        "new_session_prefix": "✨ **Nueva conversación iniciada",
        "new_session_header": "✨ **Nueva conversación iniciada**",
        "new_session_header_titled": "✨ **Nueva conversación iniciada: {title}**",
        "new_session_ready_both": "Tu estilo de escritura ({examples} {ex_word}) y {drafts} {dr_word} guardados siguen listos.",
        "new_session_ready_style": "Tu estilo de escritura ({examples} {ex_word}) está listo cuando quieras redactar.",
        "new_session_no_style": "Aún no has configurado tu estilo de escritura. Usa /style cuando quieras para que las publicaciones suenen a ti.",
        "new_session_footer": "Envía una idea suelta, una nota de voz o un enlace de LinkedIn cuando quieras redactar una publicación o respuesta.",
        "ex_singular": "ejemplo",
        "ex_plural": "ejemplos",
        "dr_singular": "borrador",
        "dr_plural": "borradores",
        "fallback_steps": (
            "✍️ Redactando y puliendo tu contenido de LinkedIn…",
            "🧹 Afinando ganchos, ritmo y naturalidad…",
            "✨ Rematando tu borrador de LinkedIn…",
        ),
        "tool_phases": {
            "linkedin_voice_get": "🎨 Cargando tu voz y banco de historias…",
            "linkedin_voice_save_example": "💾 Guardando tu ejemplo de escritura…",
            "linkedin_voice_save_profile": "💾 Guardando tu perfil de estilo…",
            "linkedin_voice_save_negative_example": "💾 Guardando tu antiejemplo…",
            "linkedin_story_bank_get": "🎨 Cargando tu voz y banco de historias…",
            "linkedin_draft_save": "💾 Guardando tu borrador de LinkedIn…",
            "linkedin_search_posts": "🔎 Investigando qué está funcionando en LinkedIn…",
            "linkedin_fetch_post": "🔎 Leyendo esa publicación de LinkedIn y su contexto…",
            "linkedin_fetch_comments": "💬 Revisando el hilo de comentarios de LinkedIn…",
            "linkedin_fetch_user_posts": "🔎 Analizando publicaciones y estilo en LinkedIn…",
            "linkedin_fetch_profile": "🔎 Revisando el perfil de LinkedIn…",
            "web_search": "🔎 Comprobando fuentes y contexto en directo…",
            "web_extract": "📄 Leyendo enlace de referencia…",
            "vision_analyze": "👁️ Revisando tu imagen…",
            "delegate_task": "✍️ Redactando tu borrador con tu propia voz…",
            "linkedin_check_post": "🧹 Puliendo ganchos, ritmo y naturalidad…",
            "image_generate": "🎨 Generando tu imagen para LinkedIn…",
            "linkedin_zernio_connect_url": "🔗 Preparando tu enlace de acceso a LinkedIn…",
            "linkedin_zernio_publish": "🚀 Preparando tu publicación de LinkedIn…",
            "linkedin_zernio_list_posts": "📋 Revisando tu cola de LinkedIn…",
            "linkedin_zernio_analytics": "📊 Consultando las métricas de LinkedIn…",
            "cronjob_manage": "⏰ Actualizando tu recordatorio de publicación…",
            "cronjob": "⏰ Actualizando tu recordatorio de publicación…",
        },
        "heartbeat_default_stem": "⏳ Trabajando en tu contenido de LinkedIn",
        "heartbeat_short": "{stem} (trabajando en segundo plano, espera un momento)…",
        "heartbeat_long": "{stem} ({elapsed} transcurridos, trabajando en segundo plano, espera unos minutos)…",
        "style_header_prefix": "🎨 **Tu estilo de escritura",
        "style_header": "🎨 **Tu estilo de escritura ({ex_count}/{max_ex} ejemplos · {neg_count}/{max_neg} antiejemplos)**\n",
        "style_voice_line": "• **Voz:** {author_name} ({kind})",
        "style_tone_line": "• **Tono:** {tone}",
        "style_audience_line": "• **Audiencia:** {audience}",
        "style_pillars_line": "• **Pilares:** {pillars}",
        "style_examples_heading": "**Ejemplos guardados (suena así):**",
        "style_example_item": "{slot}. **{title}** ({kind}, {words} palabras)",
        "style_examples_remaining": "\nPuedes añadir **{remaining} más** cuando quieras: pega una publicación o comparte la URL de tu perfil de LinkedIn.",
        "style_examples_full": "\nYa tienes los 4 espacios llenos. Dime cuando quieras sustituir del 1 al 4.",
        "style_anti_heading": "\n**Antiejemplos (nunca suenes así):**",
        "style_anti_empty": (
            "\n🚫 **Estilos a evitar:** Guarda hasta **2 publicaciones que no te gusten** "
            "(pulsa **Añadir antiejemplo** abajo) para no acercarme nunca a tonos que detestes."
        ),
        "style_empty": (
            "Todavía no has añadido ejemplos de escritura, y esto es lo más importante para que tus publicaciones suenen a ti y no a IA.\n\n"
            "Envía hasta **4 publicaciones o artículos tuyos**, pega la **URL de tu perfil de LinkedIn** o pulsa un botón abajo para empezar."
        ),
        "drafts_header": "📝 **Tus borradores y cola de LinkedIn**\n",
        "drafts_empty": "Todavía no tienes borradores ni publicaciones programadas. Cuéntame un tema o una historia y redacto tu primer borrador.",
        "drafts_scheduled_heading": "**Programado en LinkedIn:**",
        "drafts_scheduled_fallback": "programado",
        "drafts_recent_heading": "**Publicaciones y borradores recientes:**",
        "drafts_item": "• **{title}** ({words} palabras){badge}{score}{image}",
        "draft_badge_published": " · ✅ publicado",
        "draft_badge_scheduled": " · 🗓 programado",
        "draft_badge_draft": " · 📝 borrador",
        "drafts_ready": " · listo",
        "drafts_needs_polish": " · por pulir",
        "drafts_image_attached": " · con imagen",
        "connect_unavailable": "El servicio de publicación no está disponible ahora mismo.",
        "connect_status_header": "🔗 **Estado de publicación en LinkedIn: Conectado ({count} {acct_word})**\n",
        "acct_singular": "cuenta",
        "acct_plural": "cuentas",
        "connect_active": "🟢 Activa",
        "connect_reconnect": "🟠 Necesita reconectar",
        "connect_add_more": "\n¿Quieres añadir otro perfil o página de empresa? → [Pulsa aquí para conectar LinkedIn]({auth_url})",
        "connect_card_unlinked": (
            "🔗 **Conecta tu cuenta de LinkedIn**\n\n"
            "Aún no hay ningún perfil ni página de empresa vinculada. Pulsa el botón de abajo para conectar en un paso y poder publicar, "
            "programar y seguir tus métricas (**nunca** publicaré sin tu aprobación).\n\n"
            "→ [Pulsa aquí para conectar LinkedIn]({auth_url})"
        ),
        "connect_failed": "⚠️ No se pudo iniciar el acceso a LinkedIn ahora mismo. Prueba `/connect` de nuevo en un momento.",
        "ideas_prompt_topic": (
            '💡 ¡Perfecto! Respóndeme con "Dame 3 ideas de publicaciones de LinkedIn sobre {topic}" '
            "e investigaré publicaciones actuales de tu sector para proponerte 3 ganchos con tu voz."
        ),
        "ideas_prompt_empty": (
            "💡 **¿Quieres 3 ideas personalizadas para LinkedIn?**\n\n"
            'Responde con un tema, sector o experiencia real (por ejemplo, "agentes de IA para pymes" o '
            '"un error de contratación que cometí") y revisaré qué funciona hoy en LinkedIn para proponerte 3 ganchos en tu estilo.'
        ),
        "reminders_header_prefix": "⏰ **Tus recordatorios de LinkedIn (",
        "reminders_empty": (
            "⏰ **Tus recordatorios de LinkedIn (0/{max_crons} activos)**\n\n"
            "Todavía no tienes recordatorios de publicación.\n\n"
            "Pídelo con total naturalidad. Por ejemplo:\n"
            '• "Envíame 3 ideas de publicaciones cada lunes a las 8:30"\n'
            '• "Recuérdame cada jueves a las 9:00 preparar la publicación de la semana siguiente"'
        ),
        "reminders_header": "⏰ **Tus recordatorios de LinkedIn ({active}/{max_crons} activos)**\n",
        "reminders_active": "🟢 Activo",
        "reminders_paused": "⏸ Pausado",
        "reminders_tap_hint": "\nPulsa un botón abajo, o usa `/reminders pause 1` / `/reminders remove 1`.",
        "reminders_page_hint": "\nControles del recordatorio #{idx} ({page} de {total}).",
        "reminders_not_found": "No encontré el recordatorio #{num}. Envía `/reminders` para ver tu lista numerada.",
        "cron_not_found": "No se encontró ese recordatorio.",
        "cron_system_locked": "Los procesos internos no se pueden modificar desde aquí.",
        "cron_max_active": "Ya tienes {max_crons}/{max_crons} recordatorios activos. Pausa o elimina uno primero.",
        "cron_resumed": "Reanudado '{name}'.",
        "cron_paused": "Pausado '{name}'.",
        "cron_removed": "Eliminado '{name}'.",
        "cron_unsupported": "Acción de recordatorio no compatible.",
        "cron_save_failed": "No se pudo actualizar ese recordatorio ahora mismo.",
        "confirm_reminder_delete": "⚠️ ¿Eliminar el recordatorio **{name}**?\n\nPulsa **Confirmar** abajo o **Cancelar** para mantenerlo.",
        "btn_hook_1": "Gancho 1",
        "btn_hook_2": "Gancho 2",
        "btn_hook_3": "Gancho 3",
        "btn_fresh_hooks": "🔄 3 ganchos nuevos",
        "btn_opt_1": "✅ Opción 1",
        "btn_opt_2": "✅ Opción 2",
        "btn_opt_other": "💡 Otra idea",
        "btn_publish": "🚀 Publicar ahora",
        "btn_schedule": "🗓 Programar mejor hora",
        "btn_retry_visual": "🔄 Probar otro diseño",
        "btn_tweak_post": "✏️ Ajustar publicación",
        "btn_add_image": "🖼 Añadir imagen",
        "btn_add_infographic": "📊 Añadir infografía",
        "btn_tweak_story": "✏️ Ajustar historia",
        "btn_humanize": "🧹 Humanizar más",
        "btn_keep_text": "✅ Solo texto",
        "btn_rewrite_hook": "✏️ Reescribir gancho",
        "btn_paste_posts": "📝 Pegar mis textos",
        "btn_import_url": "🔍 Importar desde mi URL",
        "btn_interview": "🎙 Entrevista de estilo",
        "btn_add_anti": "🚫 Añadir antiejemplo",
        "btn_pause_num": "⏸ Pausar #{idx}",
        "btn_resume_num": "▶️ Reanudar #{idx}",
        "btn_remove_num": "🗑 Eliminar #{idx}",
        "btn_prev_page": "◀ Anterior",
        "btn_next_page": "Siguiente ▶",
        "btn_cancel": "✖️ Cancelar",
        "btn_approve_remove": "🗑 Confirmar",
        "btn_approve_cancel_post": "🗑 Cancelar post",
        "btn_approve_reset_voice": "🗑 Restablecer estilo",
        "btn_approve_delete_draft": "🗑 Eliminar borrador",
        "link_topup_openrouter": "💳 Recargar OpenRouter",
        "link_openrouter_keys": "🔑 Claves de OpenRouter",
        "link_connect_zernio": "🚀 Conectar Zernio",
        "link_connect_treg": "⚡ Conectar treg.to",
        "link_topup_treg": "💳 Recargar treg.to",
        "link_connect_linkedin": "🔗 Conectar cuenta de LinkedIn",
        "link_view_post": "🔗 Ver publicación en LinkedIn",
        "link_view_profile": "🔗 Ver perfil de LinkedIn",
        "link_view_page": "🔗 Ver página de LinkedIn",
        "link_tap_below": "Pulsa el botón de abajo para abrir el enlace.",
        "link_button_below": "el botón de abajo",
        "prompt_publish": "Aprobado, publica este borrador en LinkedIn ahora mismo (y adjunta la imagen del borrador si hemos generado o añadido una).",
        "prompt_schedule": "Aprobado, programa este borrador para la próxima mejor franja en LinkedIn (y adjunta la imagen del borrador si hemos generado o añadido una).",
        "prompt_rewrite": "Propón 3 nuevos pares de Gancho + Segundo golpe más directos (unas 8 palabras máximo cada línea) para elegir uno.",
        "prompt_humanize": "Haz otra pasada estricta de humanización y naturalidad en este borrador para que suene aún más a mi voz real.",
        "prompt_add_image": (
            "Quiero añadir una imagen de fundador o empresa en LinkedIn para este borrador. "
            "Propón las 2 mejores direcciones visuales para esta publicación "
            "e invítame a enviar hasta 3 fotos de referencia (retrato, producto o estilo de marca) "
            "o elegir Opción 1/2 para generarla."
        ),
        "prompt_infographic": (
            "Quiero añadir una infografía limpia para este borrador. "
            "Propón las 2 mejores opciones de estructura y estilo visual usando solo nombres sencillos y claros, "
            "e invítame a responder 1, 2 o subir un logo o captura de colores de marca."
        ),
        "prompt_keep_text": (
            "Deja esta publicación solo con texto, me convence la historia tal cual. "
            "Déjala lista para publicar ahora o programar en la próxima mejor franja."
        ),
        "prompt_opt_1": "Aprobado, vamos con la Opción 1 y genera ese visual ahora.",
        "prompt_opt_2": "Aprobado, vamos con la Opción 2 y genera ese visual ahora.",
        "prompt_opt_other": (
            "Ninguna de las dos opciones encaja del todo, propón primero 2 conceptos visuales nuevos "
            "y espera mi confirmación antes de generar nada."
        ),
        "prompt_retry_visual": (
            "Probemos otro visual para este borrador, propón primero 2 conceptos visuales nuevos "
            "y espera mi confirmación antes de generar nada."
        ),
        "prompt_pick_hook_1": "Elijo el Gancho 1, redacta la publicación completa de LinkedIn con el Gancho 1 en mi voz.",
        "prompt_pick_hook_2": "Elijo el Gancho 2, redacta la publicación completa de LinkedIn con el Gancho 2 en mi voz.",
        "prompt_pick_hook_3": "Elijo el Gancho 3, redacta la publicación completa de LinkedIn con el Gancho 3 en mi voz.",
        "prompt_fresh_hooks": "Ninguno de esos 3 encaja del todo, propón 3 nuevos pares de Gancho + Segundo golpe desde ángulos distintos.",
        "prompt_paste_examples": "Quiero pegar ahora mis publicaciones o artículos de ejemplo para que aprendas mi estilo.",
        "prompt_import_url": "Quiero importar mi estilo automáticamente desde la URL de mi perfil de LinkedIn.",
        "prompt_interview": "Hagamos la entrevista rápida de 5 preguntas de estilo y banco de historias para captar mi voz.",
        "prompt_add_anti_example": "Quiero guardar un antiejemplo de estilo que no me gusta para que sepas qué tono evitar siempre.",
        "prompt_drafts": "Muéstrame mis borradores guardados recientes y publicaciones programadas en LinkedIn.",
        "prompt_ideas": "Propón 3 ideas nuevas y potentes de ganchos para LinkedIn en mi voz.",
        "cb_working": "Recibido, en ello…",
        "cb_send_failed": "No pude enviar esa acción. Pulsa de nuevo o escribe tu elección.",
        "cb_start_failed": "No pude iniciar esa acción. Envía un mensaje corto primero para activar este chat y vuelve a pulsar el botón.",
        "cb_unavailable": "Esta acción no está disponible ahora mismo.",
        "cb_not_authorized": "No autorizado.",
        "cb_out_of_date": "Ese botón ha caducado.",
        "cb_reminder_invalid": "Ese botón de recordatorio ya no es válido.",
        "cb_cancelled": "Cancelado.",
        "cb_cancelled_msg": "Cancelado. No se ha modificado nada.",
        "cb_confirm_expired": "Ese botón de confirmación ha caducado. Inténtalo de nuevo.",
        "cb_post_cancelled": "✅ Publicación programada de LinkedIn cancelada.",
        "cb_voice_reset_done": "✅ Tu estilo de escritura guardado se ha restablecido.",
        "cb_draft_deleted": "✅ Borrador **{title}** eliminado.",
        "cb_reminder_removed": "✅ Recordatorio **{name}** eliminado.",
        "cb_action_failed": "⚠️ No se pudo completar esa acción: {error}",
    },
    "fr-FR": {
        "welcome": (
            "✍️ **Bonjour, bienvenue dans votre Agent LinkedIn !**\n\n"
            "Je vous aide à écrire des posts, commentaires et réponses LinkedIn qui vous ressemblent vraiment. "
            "Partagez une idée brute ou maintenez le micro 45 secondes pour parler librement, et je vous propose d'abord plusieurs accroches afin que vous choisissiez l'angle qui vous plaît. "
            "Rien n'est jamais publié sans votre accord.\n\n"
            "Pour capter votre vraie voix dès le début, collez jusqu'à 4 posts que vous avez déjà écrits ou envoyez le lien de votre profil LinkedIn ici."
        ),
        "help": (
            "✍️ **Ce que nous pouvons faire ensemble sur LinkedIn :**\n\n"
            "• **Note vocale en post :** Maintenez le micro 30 à 60 secondes et racontez votre idée à chaud\n"
            "• **Aperçu de 3 accroches d'abord :** Donnez un sujet et choisissez votre angle préféré avant la rédaction complète\n"
            "• **Visuels fondateur et entreprise :** Appuyez sur **Ajouter une image** ou **Ajouter une infographie** sur n'importe quel brouillon\n"
            "• **Votre vraie voix :** Enregistrez jusqu'à 4 posts que vous aimez plus 2 styles à éviter absolument\n"
            "• **Commentaires, réponses et recyclage :** Déposez un lien LinkedIn, un article ou une note rapide\n"
            "• **Publier ou programmer :** Rien ne part en ligne avant votre validation par bouton\n\n"
            "**Raccourcis :** /new · /style · /ideas · /drafts · /connect · /reminders · /credits · /keys"
        ),
        "white_label_deflection": (
            "Je suis votre Agent LinkedIn, là pour vous aider à rédiger, affiner et publier du contenu LinkedIn avec votre voix. "
            "Je ne peux pas partager de détails techniques internes, dites-moi simplement sur quel post ou quelle idée vous voulez travailler."
        ),
        "credits_exhausted": (
            "⚠️ **Vos crédits IA sont épuisés**\n\n"
            "Votre solde OpenRouter a besoin d'une recharge rapide pour que je puisse continuer à écrire.\n"
            "→ [Recharger vos crédits OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Votre style enregistré, vos exemples et vos brouillons sont totalement en sécurité. Écrivez-moi dès que c'est rechargé !"
        ),
        "snag_temp": "Un petit souci temporaire est survenu pendant cette demande. Pouvez-vous réessayer ? Votre style et vos brouillons sont intacts.",
        "stopped": "Tâche en cours arrêtée. Envoyez un nouveau message quand vous êtes prêt.",
        "new_session_prefix": "✨ **Nouvelle conversation démarrée",
        "new_session_header": "✨ **Nouvelle conversation démarrée**",
        "new_session_header_titled": "✨ **Nouvelle conversation démarrée : {title}**",
        "new_session_ready_both": "Votre style d'écriture ({examples} {ex_word}) et {drafts} {dr_word} enregistrés sont prêts.",
        "new_session_ready_style": "Votre style d'écriture ({examples} {ex_word}) est prêt dès que vous souhaitez écrire.",
        "new_session_no_style": "Votre style d'écriture n'est pas encore configuré. Envoyez /style quand vous voulez pour que vos posts vous ressemblent.",
        "new_session_footer": "Envoyez une idée brute, une note vocale ou un lien LinkedIn dès que vous voulez rédiger un post ou une réponse.",
        "ex_singular": "exemple",
        "ex_plural": "exemples",
        "dr_singular": "brouillon",
        "dr_plural": "brouillons",
        "fallback_steps": (
            "✍️ Rédaction et mise en forme de votre contenu LinkedIn…",
            "🧹 Affinage des accroches, du rythme et du ton…",
            "✨ Finalisation de votre brouillon LinkedIn…",
        ),
        "tool_phases": {
            "linkedin_voice_get": "🎨 Chargement de votre style et de vos histoires…",
            "linkedin_voice_save_example": "💾 Enregistrement de votre exemple d'écriture…",
            "linkedin_voice_save_profile": "💾 Enregistrement de votre profil de style…",
            "linkedin_voice_save_negative_example": "💾 Enregistrement de votre contre-exemple…",
            "linkedin_story_bank_get": "🎨 Chargement de votre style et de vos histoires…",
            "linkedin_draft_save": "💾 Enregistrement de votre brouillon LinkedIn…",
            "linkedin_search_posts": "🔎 Recherche des posts qui performent sur LinkedIn…",
            "linkedin_fetch_post": "🔎 Lecture du post LinkedIn et du contexte…",
            "linkedin_fetch_comments": "💬 Lecture du fil de commentaires LinkedIn…",
            "linkedin_fetch_user_posts": "🔎 Analyse des posts et du style LinkedIn…",
            "linkedin_fetch_profile": "🔎 Consultation du profil LinkedIn…",
            "web_search": "🔎 Vérification des sources en direct…",
            "web_extract": "📄 Lecture du lien de référence…",
            "vision_analyze": "👁️ Analyse de votre image…",
            "delegate_task": "✍️ Rédaction du brouillon dans votre voix…",
            "linkedin_check_post": "🧹 Polissage des accroches et du naturel…",
            "image_generate": "🎨 Création de votre visuel LinkedIn…",
            "linkedin_zernio_connect_url": "🔗 Préparation du lien de connexion LinkedIn…",
            "linkedin_zernio_publish": "🚀 Préparation de votre publication LinkedIn…",
            "linkedin_zernio_list_posts": "📋 Vérification de votre file LinkedIn…",
            "linkedin_zernio_analytics": "📊 Récupération de vos statistiques LinkedIn…",
            "cronjob_manage": "⏰ Mise à jour de votre rappel de publication…",
            "cronjob": "⏰ Mise à jour de votre rappel de publication…",
        },
        "heartbeat_default_stem": "⏳ Travail en cours sur votre contenu LinkedIn",
        "heartbeat_short": "{stem} (traitement en arrière-plan, merci de patienter un instant)…",
        "heartbeat_long": "{stem} ({elapsed} écoulées, traitement en arrière-plan, merci de patienter quelques minutes)…",
        "style_header_prefix": "🎨 **Votre style d'écriture",
        "style_header": "🎨 **Votre style d'écriture ({ex_count}/{max_ex} exemples · {neg_count}/{max_neg} contre-exemples)**\n",
        "style_voice_line": "• **Voix :** {author_name} ({kind})",
        "style_tone_line": "• **Ton :** {tone}",
        "style_audience_line": "• **Audience :** {audience}",
        "style_pillars_line": "• **Piliers :** {pillars}",
        "style_examples_heading": "**Exemples enregistrés (à reproduire) :**",
        "style_example_item": "{slot}. **{title}** ({kind}, {words} mots)",
        "style_examples_remaining": "\nVous pouvez en ajouter **{remaining} de plus** à tout moment : collez un post ou envoyez l'URL de votre profil LinkedIn.",
        "style_examples_full": "\nVos 4 emplacements de voix sont remplis ! Dites-moi à tout moment si vous voulez remplacer un emplacement de 1 à 4.",
        "style_anti_heading": "\n**Contre-exemples (à ne jamais imiter) :**",
        "style_anti_empty": (
            "\n🚫 **Styles à éviter :** Enregistrez jusqu'à **2 posts que vous n'aimez pas** "
            "(appuyez sur **Ajouter un contre-exemple** ci-dessous) pour éviter tout ton qui vous déplaît."
        ),
        "style_empty": (
            "Vous n'avez pas encore ajouté d'exemples d'écriture, et c'est l'élément clé pour que vos posts sonnent vraiment comme vous.\n\n"
            "Envoyez jusqu'à **4 posts ou articles que vous avez écrits**, collez l'**URL de votre profil LinkedIn**, ou appuyez sur un bouton ci-dessous !"
        ),
        "drafts_header": "📝 **Vos brouillons et file LinkedIn**\n",
        "drafts_empty": "Aucun brouillon ni post programmé pour l'instant. Donnez-moi un sujet ou une anecdote et je rédige votre premier brouillon !",
        "drafts_scheduled_heading": "**Programmé sur LinkedIn :**",
        "drafts_scheduled_fallback": "programmé",
        "drafts_recent_heading": "**Posts et brouillons récents :**",
        "drafts_item": "• **{title}** ({words} mots){badge}{score}{image}",
        "draft_badge_published": " · ✅ publié",
        "draft_badge_scheduled": " · 🗓 programmé",
        "draft_badge_draft": " · 📝 brouillon",
        "drafts_ready": " · prêt",
        "drafts_needs_polish": " · à peaufiner",
        "drafts_image_attached": " · image jointe",
        "connect_unavailable": "Le service de publication est momentanément indisponible.",
        "connect_status_header": "🔗 **Statut LinkedIn : Connecté ({count} {acct_word})**\n",
        "acct_singular": "compte",
        "acct_plural": "comptes",
        "connect_active": "🟢 Actif",
        "connect_reconnect": "🟠 Reconnexion requise",
        "connect_add_more": "\nBesoin d'ajouter un autre profil ou une page entreprise ? → [Appuyez ici pour connecter LinkedIn]({auth_url})",
        "connect_card_unlinked": (
            "🔗 **Connectez votre compte LinkedIn**\n\n"
            "Aucun profil ni page entreprise LinkedIn n'est encore connecté. Appuyez sur le bouton ci-dessous pour relier votre compte en une étape afin de publier, "
            "programmer et suivre vos statistiques (je ne publierai **jamais** sans votre feu vert).\n\n"
            "→ [Appuyez ici pour connecter LinkedIn]({auth_url})"
        ),
        "connect_failed": "⚠️ Impossible de lancer la connexion LinkedIn pour le moment. Réessayez `/connect` dans un instant.",
        "ideas_prompt_topic": (
            '💡 Compris ! Répondez simplement : "Donne-moi 3 idées de posts LinkedIn sur {topic}" '
            "et j'analyserai les posts récents de votre secteur pour vous proposer 3 accroches dans votre voix !"
        ),
        "ideas_prompt_empty": (
            "💡 **Envie de 3 idées de posts LinkedIn sur mesure ?**\n\n"
            'Répondez avec un sujet, un secteur ou une expérience vécue (ex. : "agents IA pour PME" ou '
            '"une erreur de recrutement") et je regarderai ce qui fonctionne sur LinkedIn en ce moment pour vous proposer 3 accroches.'
        ),
        "reminders_header_prefix": "⏰ **Vos rappels LinkedIn (",
        "reminders_empty": (
            "⏰ **Vos rappels LinkedIn (0/{max_crons} actifs)**\n\n"
            "Vous n'avez pas encore de rappel de publication.\n\n"
            "Demandez simplement en français. Par exemple :\n"
            '• "Envoie-moi 3 idées de posts chaque lundi à 8h30"\n'
            '• "Rappelle-moi chaque jeudi à 9h de rédiger le post de la semaine prochaine"'
        ),
        "reminders_header": "⏰ **Vos rappels LinkedIn ({active}/{max_crons} actifs)**\n",
        "reminders_active": "🟢 Actif",
        "reminders_paused": "⏸ En pause",
        "reminders_tap_hint": "\nAppuyez sur un bouton ci-dessous, ou utilisez `/reminders pause 1` / `/reminders remove 1`.",
        "reminders_page_hint": "\nActions affichées pour le rappel #{idx} ({page} sur {total}).",
        "reminders_not_found": "Impossible de trouver le rappel #{num}. Envoyez `/reminders` pour voir la liste numérotée.",
        "cron_not_found": "Ce rappel est introuvable.",
        "cron_system_locked": "Les tâches internes ne peuvent pas être modifiées ici.",
        "cron_max_active": "Vous avez déjà {max_crons}/{max_crons} rappels actifs. Mettez-en un en pause ou supprimez-le d'abord.",
        "cron_resumed": "Rappel '{name}' repris.",
        "cron_paused": "Rappel '{name}' mis en pause.",
        "cron_removed": "Rappel '{name}' supprimé.",
        "cron_unsupported": "Action de rappel non prise en charge.",
        "cron_save_failed": "Impossible de mettre à jour ce rappel pour le moment.",
        "confirm_reminder_delete": "⚠️ Supprimer le rappel **{name}** ?\n\nAppuyez sur **Confirmer** ci-dessous ou **Annuler** pour le conserver.",
        "btn_hook_1": "Accroche 1",
        "btn_hook_2": "Accroche 2",
        "btn_hook_3": "Accroche 3",
        "btn_fresh_hooks": "🔄 3 nouvelles accroches",
        "btn_opt_1": "✅ Option 1",
        "btn_opt_2": "✅ Option 2",
        "btn_opt_other": "💡 Autre idée",
        "btn_publish": "🚀 Publier maintenant",
        "btn_schedule": "🗓 Programmer au meilleur créneau",
        "btn_retry_visual": "🔄 Autre visuel",
        "btn_tweak_post": "✏️ Ajuster le post",
        "btn_add_image": "🖼 Ajouter une image",
        "btn_add_infographic": "📊 Ajouter une infographie",
        "btn_tweak_story": "✏️ Ajuster l'histoire",
        "btn_humanize": "🧹 Rendre plus naturel",
        "btn_keep_text": "✅ Garder en texte seul",
        "btn_rewrite_hook": "✏️ Réécrire l'accroche",
        "btn_paste_posts": "📝 Coller mes posts",
        "btn_import_url": "🔍 Importer depuis mon URL",
        "btn_interview": "🎙 Interview de style",
        "btn_add_anti": "🚫 Ajouter un contre-exemple",
        "btn_pause_num": "⏸ Pause #{idx}",
        "btn_resume_num": "▶️ Reprendre #{idx}",
        "btn_remove_num": "🗑 Supprimer #{idx}",
        "btn_prev_page": "◀ Préc.",
        "btn_next_page": "Suiv. ▶",
        "btn_cancel": "✖️ Annuler",
        "btn_approve_remove": "🗑 Confirmer",
        "btn_approve_cancel_post": "🗑 Annuler le post",
        "btn_approve_reset_voice": "🗑 Réinitialiser",
        "btn_approve_delete_draft": "🗑 Supprimer brouillon",
        "link_topup_openrouter": "💳 Recharger OpenRouter",
        "link_openrouter_keys": "🔑 Clés OpenRouter",
        "link_connect_zernio": "🚀 Connecter Zernio",
        "link_connect_treg": "⚡ Connecter treg.to",
        "link_topup_treg": "💳 Recharger treg.to",
        "link_connect_linkedin": "🔗 Connecter le compte LinkedIn",
        "link_view_post": "🔗 Voir le post sur LinkedIn",
        "link_view_profile": "🔗 Voir le profil LinkedIn",
        "link_view_page": "🔗 Voir la page LinkedIn",
        "link_tap_below": "Appuyez sur le bouton ci-dessous pour ouvrir le lien.",
        "link_button_below": "le bouton ci-dessous",
        "prompt_publish": "Approuvé, publie ce brouillon sur LinkedIn maintenant (et joins l'image du brouillon si nous en avons généré ou ajouté une).",
        "prompt_schedule": "Approuvé, programme ce brouillon pour le prochain meilleur créneau LinkedIn (et joins l'image du brouillon si nous en avons généré ou ajouté une).",
        "prompt_rewrite": "Propose 3 nouvelles paires d'Accroche + Relance plus percutantes (8 mots max par ligne) pour que j'en choisisse une.",
        "prompt_humanize": "Refais une passe stricte pour rendre ce brouillon encore plus naturel et fidèle à ma voix.",
        "prompt_add_image": (
            "Je veux ajouter une image fondateur ou entreprise sur LinkedIn pour ce brouillon. "
            "Propose les 2 meilleures directions visuelles pour ce post "
            "et invite-moi à envoyer jusqu'à 3 photos de référence (portrait, produit ou univers de marque) "
            "ou choisir Option 1/2 pour lancer la génération."
        ),
        "prompt_infographic": (
            "Je veux ajouter une infographie claire pour ce brouillon. "
            "Propose les 2 meilleures options de mise en page et de style visuel avec des noms simples et clairs, "
            "et invite-moi à répondre 1, 2 ou envoyer un logo ou une capture des couleurs de ma marque."
        ),
        "prompt_keep_text": (
            "Garde ce post en texte seul, l'histoire me convient telle quelle. "
            "Prépare-le pour publier maintenant ou programmer au prochain meilleur créneau."
        ),
        "prompt_opt_1": "Approuvé, pars sur l'Option 1 et génère ce visuel maintenant.",
        "prompt_opt_2": "Approuvé, pars sur l'Option 2 et génère ce visuel maintenant.",
        "prompt_opt_other": (
            "Aucune des deux options ne convient vraiment, propose d'abord 2 nouveaux concepts visuels "
            "et attends mon accord avant de générer quoi que ce soit."
        ),
        "prompt_retry_visual": (
            "Essayons un autre visuel pour ce brouillon, propose d'abord 2 nouveaux concepts visuels "
            "et attends mon accord avant de générer quoi que ce soit."
        ),
        "prompt_pick_hook_1": "Je choisis l'Accroche 1, rédige le post LinkedIn complet avec l'Accroche 1 dans ma voix.",
        "prompt_pick_hook_2": "Je choisis l'Accroche 2, rédige le post LinkedIn complet avec l'Accroche 2 dans ma voix.",
        "prompt_pick_hook_3": "Je choisis l'Accroche 3, rédige le post LinkedIn complet avec l'Accroche 3 dans ma voix.",
        "prompt_fresh_hooks": "Aucune de ces 3 ne tombe juste, propose 3 nouvelles paires d'Accroche + Relance sous d'autres angles.",
        "prompt_paste_examples": "Je veux coller mes exemples de posts ou d'articles maintenant pour que tu apprennes mon style.",
        "prompt_import_url": "Je veux importer mon style automatiquement depuis l'URL de mon profil LinkedIn.",
        "prompt_interview": "Faisons l'interview rapide en 5 questions sur mon style et mes histoires pour capter ma voix.",
        "prompt_add_anti_example": "Je veux enregistrer un contre-exemple de style que je déteste pour que tu saches quel ton éviter.",
        "prompt_drafts": "Montre-moi mes brouillons enregistrés récents et mes posts LinkedIn programmés.",
        "prompt_ideas": "Propose 3 nouvelles idées d'accroches LinkedIn percutantes dans ma voix.",
        "cb_working": "Compris, je m'en occupe…",
        "cb_send_failed": "Impossible d'envoyer cette action. Réessayez ou tapez votre choix.",
        "cb_start_failed": "Impossible de lancer cette action. Envoyez d'abord un court message pour activer ce chat, puis appuyez à nouveau sur le bouton.",
        "cb_unavailable": "Cette action est indisponible pour le moment.",
        "cb_not_authorized": "Non autorisé.",
        "cb_out_of_date": "Ce bouton n'est plus à jour.",
        "cb_reminder_invalid": "Ce bouton de rappel n'est plus valide.",
        "cb_cancelled": "Annulé.",
        "cb_cancelled_msg": "Annulé. Rien n'a été modifié.",
        "cb_confirm_expired": "Ce bouton de confirmation a expiré. Veuillez réessayer.",
        "cb_post_cancelled": "✅ Post LinkedIn programmé annulé.",
        "cb_voice_reset_done": "✅ Votre style d'écriture enregistré a été réinitialisé.",
        "cb_draft_deleted": "✅ Brouillon **{title}** supprimé.",
        "cb_reminder_removed": "✅ Rappel **{name}** supprimé.",
        "cb_action_failed": "⚠️ Impossible de terminer cette action : {error}",
    },
    "pt-PT": {
        "welcome": (
            "✍️ **Olá, bem-vindo ao teu Agente de LinkedIn!**\n\n"
            "Ajudo-te a escrever publicações, comentários e respostas no LinkedIn que soam mesmo a ti. "
            "Conta-me uma ideia em bruto ou mantém o microfone premido durante 45 segundos a falar à vontade, e primeiro proponho-te alguns ganchos fortes para escolheres o ângulo que preferes. "
            "Nada é publicado sem a tua aprovação.\n\n"
            "Para captar primeiro a tua voz real, cola até 4 publicações que tenhas escrito ou envia aqui a ligação do teu perfil de LinkedIn."
        ),
        "help": (
            "✍️ **O que podemos trabalhar juntos no LinkedIn:**\n\n"
            "• **Nota de voz para publicação:** Mantém o microfone premido 30 a 60 segundos e partilha uma ideia em bruto\n"
            "• **Prévia de 3 ganchos primeiro:** Partilha um tema e escolhe o teu ângulo favorito antes de eu redigir o texto completo\n"
            "• **Visuais de fundador e empresa:** Toca em **Adicionar imagem** ou **Adicionar infografia** em qualquer rascunho\n"
            "• **Fiel à tua voz:** Guarda até 4 publicações tuas mais 2 estilos que nunca queres imitar\n"
            "• **Comentários, respostas e reaproveitamento:** Envia qualquer ligação do LinkedIn, artigo ou nota rápida\n"
            "• **Publicar ou agendar:** Nada fica online até tocares em aprovar\n\n"
            "**Atalhos:** /new · /style · /ideas · /drafts · /connect · /reminders · /credits · /keys"
        ),
        "white_label_deflection": (
            "Sou o teu Agente de LinkedIn, aqui para te ajudar a escrever, afinar e publicar conteúdo no LinkedIn com a tua voz. "
            "Não posso partilhar detalhes internos de configuração, por isso diz-me em que publicação ou ideia queres trabalhar agora."
        ),
        "credits_exhausted": (
            "⚠️ **Os teus créditos de IA esgotaram**\n\n"
            "O teu saldo na OpenRouter precisa de um carregamento rápido para eu continuar a escrever.\n"
            "→ [Carregar créditos na OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "O teu estilo guardado, exemplos e rascunhos continuam totalmente seguros. Envia-me mensagem assim que carregares!"
        ),
        "snag_temp": "Ocorreu um pequeno problema temporário ao concluir esse pedido. Podes tentar novamente? O teu estilo e rascunhos estão guardados.",
        "stopped": "Tarefa atual parada. Envia uma nova mensagem quando quiseres.",
        "new_session_prefix": "✨ **Nova conversa iniciada",
        "new_session_header": "✨ **Nova conversa iniciada**",
        "new_session_header_titled": "✨ **Nova conversa iniciada: {title}**",
        "new_session_ready_both": "O teu estilo de escrita ({examples} {ex_word}) e {drafts} {dr_word} guardados estão prontos.",
        "new_session_ready_style": "O teu estilo de escrita ({examples} {ex_word}) está pronto sempre que quiseres escrever.",
        "new_session_no_style": "Ainda não definiste o teu estilo de escrita. Envia /style quando quiseres para as publicações soarem a ti.",
        "new_session_footer": "Envia uma ideia solta, nota de voz ou ligação do LinkedIn sempre que quiseres preparar uma publicação ou resposta.",
        "ex_singular": "exemplo",
        "ex_plural": "exemplos",
        "dr_singular": "rascunho",
        "dr_plural": "rascunhos",
        "fallback_steps": (
            "✍️ A redigir e afinar o teu conteúdo de LinkedIn…",
            "🧹 A polir ganchos, ritmo e naturalidade…",
            "✨ A finalizar o teu rascunho de LinkedIn…",
        ),
        "tool_phases": {
            "linkedin_voice_get": "🎨 A carregar a tua voz e banco de histórias…",
            "linkedin_voice_save_example": "💾 A guardar o teu exemplo de escrita…",
            "linkedin_voice_save_profile": "💾 A guardar o teu perfil de estilo…",
            "linkedin_voice_save_negative_example": "💾 A guardar o teu contra-exemplo…",
            "linkedin_story_bank_get": "🎨 A carregar a tua voz e banco de histórias…",
            "linkedin_draft_save": "💾 A guardar o teu rascunho de LinkedIn…",
            "linkedin_search_posts": "🔎 A pesquisar o que está a resultar no LinkedIn…",
            "linkedin_fetch_post": "🔎 A ler essa publicação do LinkedIn e o contexto…",
            "linkedin_fetch_comments": "💬 A rever os comentários no LinkedIn…",
            "linkedin_fetch_user_posts": "🔎 A analisar publicações e estilo no LinkedIn…",
            "linkedin_fetch_profile": "🔎 A consultar o perfil de LinkedIn…",
            "web_search": "🔎 A consultar fontes e contexto em direto…",
            "web_extract": "📄 A ler a ligação de referência…",
            "vision_analyze": "👁️ A analisar a tua imagem…",
            "delegate_task": "✍️ A redigir o teu rascunho com a tua voz…",
            "linkedin_check_post": "🧹 A polir ganchos, ritmo e frases naturais…",
            "image_generate": "🎨 A gerar o teu visual de LinkedIn…",
            "linkedin_zernio_connect_url": "🔗 A preparar a tua ligação de acesso ao LinkedIn…",
            "linkedin_zernio_publish": "🚀 A preparar a tua publicação de LinkedIn…",
            "linkedin_zernio_list_posts": "📋 A verificar a tua fila de LinkedIn…",
            "linkedin_zernio_analytics": "📊 A obter as estatísticas do teu LinkedIn…",
            "cronjob_manage": "⏰ A atualizar o teu lembrete de publicação…",
            "cronjob": "⏰ A atualizar o teu lembrete de publicação…",
        },
        "heartbeat_default_stem": "⏳ A trabalhar no teu conteúdo de LinkedIn",
        "heartbeat_short": "{stem} (a trabalhar em segundo plano, aguarda um momento)…",
        "heartbeat_long": "{stem} ({elapsed} decorridos, a trabalhar em segundo plano, aguarda alguns minutos)…",
        "style_header_prefix": "🎨 **O teu estilo de escrita",
        "style_header": "🎨 **O teu estilo de escrita ({ex_count}/{max_ex} exemplos · {neg_count}/{max_neg} contra-exemplos)**\n",
        "style_voice_line": "• **Voz:** {author_name} ({kind})",
        "style_tone_line": "• **Tom:** {tone}",
        "style_audience_line": "• **Público:** {audience}",
        "style_pillars_line": "• **Pilares:** {pillars}",
        "style_examples_heading": "**Exemplos guardados (soar assim):**",
        "style_example_item": "{slot}. **{title}** ({kind}, {words} palavras)",
        "style_examples_remaining": "\nPodes adicionar **{remaining} mais** quando quiseres: cola uma publicação ou envia o URL do teu perfil de LinkedIn.",
        "style_examples_full": "\nTodos os 4 espaços de voz estão preenchidos! Diz-me quando quiseres substituir um dos espaços 1 a 4.",
        "style_anti_heading": "\n**Contra-exemplos (nunca soar assim):**",
        "style_anti_empty": (
            "\n🚫 **Estilos a evitar:** Guarda até **2 publicações de que não gostes** "
            "(toca em **Adicionar contra-exemplo** abaixo) para eu nunca derivar para tons de que não gostas."
        ),
        "style_empty": (
            "Ainda não adicionaste exemplos de escrita, e isso é o fator principal para as tuas publicações soarem a ti em vez de IA.\n\n"
            "Envia até **4 publicações ou artigos que tenhas escrito**, cola o **URL do teu perfil de LinkedIn** ou toca num botão abaixo para começar!"
        ),
        "drafts_header": "📝 **Os teus rascunhos e fila de LinkedIn**\n",
        "drafts_empty": "Ainda não tens rascunhos nem publicações agendadas. Conta-me um tema ou história e escrevo o teu primeiro rascunho!",
        "drafts_scheduled_heading": "**Agendado no LinkedIn:**",
        "drafts_scheduled_fallback": "agendado",
        "drafts_recent_heading": "**Publicações e rascunhos recentes:**",
        "drafts_item": "• **{title}** ({words} palavras){badge}{score}{image}",
        "draft_badge_published": " · ✅ publicado",
        "draft_badge_scheduled": " · 🗓 agendado",
        "draft_badge_draft": " · 📝 rascunho",
        "drafts_ready": " · pronto",
        "drafts_needs_polish": " · por afinar",
        "drafts_image_attached": " · imagem anexada",
        "connect_unavailable": "O serviço de publicação está temporariamente indisponível.",
        "connect_status_header": "🔗 **Estado de publicação no LinkedIn: Ligado ({count} {acct_word})**\n",
        "acct_singular": "conta",
        "acct_plural": "contas",
        "connect_active": "🟢 Ativa",
        "connect_reconnect": "🟠 Precisa de voltar a ligar",
        "connect_add_more": "\nPrecisas de adicionar outro perfil ou página de empresa? → [Toca aqui para ligar o LinkedIn]({auth_url})",
        "connect_card_unlinked": (
            "🔗 **Liga a tua conta de LinkedIn**\n\n"
            "Ainda não há nenhum perfil nem página de empresa ligada. Toca no botão abaixo para ligar num passo e poder publicar, "
            "agendar e acompanhar métricas (**nunca** publico sem a tua aprovação).\n\n"
            "→ [Toca aqui para ligar o LinkedIn]({auth_url})"
        ),
        "connect_failed": "⚠️ Não foi possível iniciar sessão no LinkedIn agora mesmo. Tenta `/connect` novamente dentro de momentos.",
        "ideas_prompt_topic": (
            '💡 Combinado! Responde-me com "Dá-me 3 ideias de publicações de LinkedIn sobre {topic}" '
            "e vou pesquisar publicações atuais na tua área para te propor 3 ganchos com a tua voz!"
        ),
        "ideas_prompt_empty": (
            "💡 **Queres 3 ideias à medida para o LinkedIn?**\n\n"
            'Responde com um tema, setor ou experiência real (por exemplo, "agentes de IA para PMEs" ou '
            '"um erro de recrutamento que cometi") e vejo o que está a resultar agora no LinkedIn para te propor 3 ganchos no teu estilo.'
        ),
        "reminders_header_prefix": "⏰ **Os teus lembretes de LinkedIn (",
        "reminders_empty": (
            "⏰ **Os teus lembretes de LinkedIn (0/{max_crons} ativos)**\n\n"
            "Ainda não tens lembretes de publicação.\n\n"
            "Basta pedir em português natural. Por exemplo:\n"
            '• "Envia-me 3 ideias de publicações todas as segundas às 8:30"\n'
            '• "Lembra-me todas as quintas às 9:00 de preparar a publicação da semana seguinte"'
        ),
        "reminders_header": "⏰ **Os teus lembretes de LinkedIn ({active}/{max_crons} ativos)**\n",
        "reminders_active": "🟢 Ativo",
        "reminders_paused": "⏸ Pausado",
        "reminders_tap_hint": "\nToca num botão abaixo, ou usa `/reminders pause 1` / `/reminders remove 1`.",
        "reminders_page_hint": "\nControlos do lembrete #{idx} ({page} de {total}).",
        "reminders_not_found": "Não encontrei o lembrete #{num}. Envia `/reminders` para ver a tua lista numerada.",
        "cron_not_found": "Esse lembrete não foi encontrado.",
        "cron_system_locked": "Tarefas internas não podem ser alteradas aqui.",
        "cron_max_active": "Já tens {max_crons}/{max_crons} lembretes ativos. Pausa ou remove um primeiro.",
        "cron_resumed": "Lembrete '{name}' retomado.",
        "cron_paused": "Lembrete '{name}' pausado.",
        "cron_removed": "Lembrete '{name}' removido.",
        "cron_unsupported": "Ação de lembrete não suportada.",
        "cron_save_failed": "Não foi possível atualizar esse lembrete agora.",
        "confirm_reminder_delete": "⚠️ Remover o lembrete **{name}**?\n\nToca em **Confirmar** abaixo ou em **Cancelar** para o manter.",
        "btn_hook_1": "Gancho 1",
        "btn_hook_2": "Gancho 2",
        "btn_hook_3": "Gancho 3",
        "btn_fresh_hooks": "🔄 3 novos ganchos",
        "btn_opt_1": "✅ Opção 1",
        "btn_opt_2": "✅ Opção 2",
        "btn_opt_other": "💡 Outra ideia",
        "btn_publish": "🚀 Publicar agora",
        "btn_schedule": "🗓 Agendar melhor horário",
        "btn_retry_visual": "🔄 Experimentar outro visual",
        "btn_tweak_post": "✏️ Ajustar publicação",
        "btn_add_image": "🖼 Adicionar imagem",
        "btn_add_infographic": "📊 Adicionar infografia",
        "btn_tweak_story": "✏️ Ajustar história",
        "btn_humanize": "🧹 Tornar mais natural",
        "btn_keep_text": "✅ Manter só texto",
        "btn_rewrite_hook": "✏️ Reescrever gancho",
        "btn_paste_posts": "📝 Colar os meus textos",
        "btn_import_url": "🔍 Importar do meu URL",
        "btn_interview": "🎙 Entrevista de estilo",
        "btn_add_anti": "🚫 Adicionar contra-exemplo",
        "btn_pause_num": "⏸ Pausar #{idx}",
        "btn_resume_num": "▶️ Retomar #{idx}",
        "btn_remove_num": "🗑 Remover #{idx}",
        "btn_prev_page": "◀ Anterior",
        "btn_next_page": "Seguinte ▶",
        "btn_cancel": "✖️ Cancelar",
        "btn_approve_remove": "🗑 Confirmar",
        "btn_approve_cancel_post": "🗑 Cancelar post",
        "btn_approve_reset_voice": "🗑 Repor estilo",
        "btn_approve_delete_draft": "🗑 Apagar rascunho",
        "link_topup_openrouter": "💳 Carregar OpenRouter",
        "link_openrouter_keys": "🔑 Chaves OpenRouter",
        "link_connect_zernio": "🚀 Ligar Zernio",
        "link_connect_treg": "⚡ Ligar treg.to",
        "link_topup_treg": "💳 Carregar treg.to",
        "link_connect_linkedin": "🔗 Ligar conta de LinkedIn",
        "link_view_post": "🔗 Ver publicação no LinkedIn",
        "link_view_profile": "🔗 Ver perfil de LinkedIn",
        "link_view_page": "🔗 Ver página de LinkedIn",
        "link_tap_below": "Toca no botão abaixo para abrir a ligação.",
        "link_button_below": "o botão abaixo",
        "prompt_publish": "Aprovado, publica este rascunho no LinkedIn agora mesmo (e anexa a imagem do rascunho se gerámos ou juntámos uma).",
        "prompt_schedule": "Aprovado, agenda este rascunho para a próxima melhor janela no LinkedIn (e anexa a imagem do rascunho se gerámos ou juntámos uma).",
        "prompt_rewrite": "Propõe 3 novos pares de Gancho + Segunda linha mais fortes (cerca de 8 palavras no máximo cada) para eu escolher um.",
        "prompt_humanize": "Faz mais uma revisão rigorosa de naturalidade neste rascunho para soar ainda mais à minha voz real.",
        "prompt_add_image": (
            "Quero adicionar uma imagem de fundador ou empresa no LinkedIn a este rascunho. "
            "Propõe as 2 melhores direções visuais para esta publicação "
            "e convida-me a enviar até 3 fotos de referência (retrato, produto ou estilo de marca) "
            "ou escolher Opção 1/2 para gerar já."
        ),
        "prompt_infographic": (
            "Quero adicionar uma infografia limpa a este rascunho. "
            "Propõe as 2 melhores opções de estrutura e estilo visual usando apenas nomes simples e claros, "
            "e convida-me a responder 1, 2 ou enviar um logótipo ou captura das cores da marca."
        ),
        "prompt_keep_text": (
            "Mantém esta publicação só em texto, estou satisfeito com a história tal como está. "
            "Deixa-a pronta para publicar agora ou agendar na próxima melhor janela."
        ),
        "prompt_opt_1": "Aprovado, avança com a Opção 1 e gera esse visual agora.",
        "prompt_opt_2": "Aprovado, avança com a Opção 2 e gera esse visual agora.",
        "prompt_opt_other": (
            "Nenhuma das duas opções convence totalmente, propõe primeiro 2 novos conceitos visuais "
            "e aguarda a minha aprovação antes de gerar qualquer imagem."
        ),
        "prompt_retry_visual": (
            "Vamos experimentar outro visual para este rascunho, propõe primeiro 2 novos conceitos visuais "
            "e aguarda a minha aprovação antes de gerar qualquer imagem."
        ),
        "prompt_pick_hook_1": "Escolho o Gancho 1, escreve a publicação completa de LinkedIn usando o Gancho 1 na minha voz.",
        "prompt_pick_hook_2": "Escolho o Gancho 2, escreve a publicação completa de LinkedIn usando o Gancho 2 na minha voz.",
        "prompt_pick_hook_3": "Escolho o Gancho 3, escreve a publicação completa de LinkedIn usando o Gancho 3 na minha voz.",
        "prompt_fresh_hooks": "Nenhum desses 3 acertou em cheio, propõe 3 novos pares de Gancho + Segunda linha a partir de ângulos diferentes.",
        "prompt_paste_examples": "Quero colar agora os meus exemplos de publicações ou artigos para aprenderes o meu estilo de escrita.",
        "prompt_import_url": "Quero importar o meu estilo automaticamente a partir do URL do meu perfil de LinkedIn.",
        "prompt_interview": "Vamos fazer a entrevista rápida de 5 perguntas sobre o meu estilo e histórias para captares a minha voz.",
        "prompt_add_anti_example": "Quero guardar um contra-exemplo de estilo de que não gosto para saberes que tom evitar sempre.",
        "prompt_drafts": "Mostra-me os meus rascunhos guardados recentes e publicações agendadas no LinkedIn.",
        "prompt_ideas": "Propõe 3 novas ideias de ganchos para LinkedIn na minha voz.",
        "cb_working": "Combinado, já estou nisso…",
        "cb_send_failed": "Não foi possível enviar. Toca novamente ou escreve a tua escolha.",
        "cb_start_failed": "Não consegui iniciar essa ação. Envia primeiro uma mensagem rápida para ativar este chat e volta a tocar no botão.",
        "cb_unavailable": "Esta ação não está disponível neste momento.",
        "cb_not_authorized": "Sem autorização.",
        "cb_out_of_date": "Esse botão já expirou.",
        "cb_reminder_invalid": "Esse botão de lembrete já não é válido.",
        "cb_cancelled": "Cancelado.",
        "cb_cancelled_msg": "Cancelado. Nada foi alterado.",
        "cb_confirm_expired": "Esse botão de confirmação expirou. Tenta novamente.",
        "cb_post_cancelled": "✅ Publicação agendada no LinkedIn cancelada.",
        "cb_voice_reset_done": "✅ O teu estilo de escrita guardado foi reposto.",
        "cb_draft_deleted": "✅ Rascunho **{title}** apagado.",
        "cb_reminder_removed": "✅ Lembrete **{name}** removido.",
        "cb_action_failed": "⚠️ Não foi possível concluir essa ação: {error}",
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
