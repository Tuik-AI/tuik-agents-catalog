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
            "⚠️ **Your AI model credits ran out**\n\n"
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
            "linkedin_story_bank_get": "🎨 Loading your writing voice & story bank…",
            "linkedin_search_posts": "🔎 Researching what's landing on LinkedIn…",
            "linkedin_fetch_post": "🔎 Reading that LinkedIn post & context…",
            "linkedin_fetch_comments": "💬 Reviewing the LinkedIn comment thread…",
            "linkedin_fetch_user_posts": "🔎 Studying LinkedIn posts & style…",
            "linkedin_fetch_profile": "🔎 Checking the LinkedIn profile…",
            "web_search": "🔎 Checking live sources & context…",
            "web_extract": "📄 Reading reference link…",
            "delegate_task": "✍️ Writing & shaping your draft in your voice…",
            "linkedin_check_post": "🧹 Polishing hooks, rhythm & natural phrasing…",
            "image_generate": "🎨 Generating your LinkedIn visual…",
            "linkedin_zernio_publish": "🚀 Preparing your LinkedIn post…",
            "cronjob_manage": "⏰ Updating your posting reminder…",
            "cronjob": "⏰ Updating your posting reminder…",
        },
        "heartbeat_default_stem": "Working on your LinkedIn content",
        "heartbeat_short": "{stem} (working in the background, please wait a moment)…",
        "heartbeat_long": "{stem} ({elapsed} elapsed, working in the background, please wait a few minutes)…",
        "style_header_prefix": "🎨 **Your Writing Style",
        "style_header": "🎨 **Your Writing Style ({ex_count}/{max_ex} examples · {neg_count}/{max_neg} anti-examples)**\n",
        "style_empty": (
            "You haven't added any writing examples yet, and this is the #1 thing that makes your posts sound like you instead of AI.\n\n"
            "Send up to **4 posts or articles you've written**, drop your **LinkedIn profile URL**, or tap a button below to start!"
        ),
        "drafts_header": "📝 **Your LinkedIn Drafts & Queue**\n",
        "drafts_empty": "No drafts or scheduled posts yet. Tell me a topic or story and I'll write your first draft!",
        "connect_unavailable": "Publishing service is unavailable right now.",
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
        "cb_working": "Got it, working on it…",
        "cb_send_failed": "Couldn't send that. Please tap again or type your choice.",
        "cb_start_failed": "I couldn't start that action. Send a quick message first so this chat is active, then tap the button again.",
        "cb_unavailable": "This action is unavailable right now.",
        "cb_not_authorized": "Not authorized.",
        "cb_out_of_date": "That button is out of date.",
        "cb_reminder_invalid": "That reminder button is no longer valid.",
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
            "linkedin_story_bank_get": "🎨 Cargando tu voz y banco de historias…",
            "linkedin_search_posts": "🔎 Investigando qué está funcionando en LinkedIn…",
            "linkedin_fetch_post": "🔎 Leyendo esa publicación de LinkedIn y su contexto…",
            "linkedin_fetch_comments": "💬 Revisando el hilo de comentarios de LinkedIn…",
            "linkedin_fetch_user_posts": "🔎 Analizando publicaciones y estilo en LinkedIn…",
            "linkedin_fetch_profile": "🔎 Revisando el perfil de LinkedIn…",
            "web_search": "🔎 Comprobando fuentes y contexto en directo…",
            "web_extract": "📄 Leyendo enlace de referencia…",
            "delegate_task": "✍️ Redactando tu borrador con tu propia voz…",
            "linkedin_check_post": "🧹 Puliendo ganchos, ritmo y naturalidad…",
            "image_generate": "🎨 Generando tu imagen para LinkedIn…",
            "linkedin_zernio_publish": "🚀 Preparando tu publicación de LinkedIn…",
            "cronjob_manage": "⏰ Actualizando tu recordatorio de publicación…",
            "cronjob": "⏰ Actualizando tu recordatorio de publicación…",
        },
        "heartbeat_default_stem": "Trabajando en tu contenido de LinkedIn",
        "heartbeat_short": "{stem} (trabajando en segundo plano, espera un momento)…",
        "heartbeat_long": "{stem} ({elapsed} transcurridos, trabajando en segundo plano, espera unos minutos)…",
        "style_header_prefix": "🎨 **Tu estilo de escritura",
        "style_header": "🎨 **Tu estilo de escritura ({ex_count}/{max_ex} ejemplos · {neg_count}/{max_neg} antiejemplos)**\n",
        "style_empty": (
            "Todavía no has añadido ejemplos de escritura, y esto es lo más importante para que tus publicaciones suenen a ti y no a IA.\n\n"
            "Envía hasta **4 publicaciones o artículos tuyos**, pega la **URL de tu perfil de LinkedIn** o pulsa un botón abajo para empezar."
        ),
        "drafts_header": "📝 **Tus borradores y cola de LinkedIn**\n",
        "drafts_empty": "Todavía no tienes borradores ni publicaciones programadas. Cuéntame un tema o una historia y redacto tu primer borrador.",
        "connect_unavailable": "El servicio de publicación no está disponible ahora mismo.",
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
        "cb_working": "Recibido, en ello…",
        "cb_send_failed": "No pude enviar esa acción. Pulsa de nuevo o escribe tu elección.",
        "cb_start_failed": "No pude iniciar esa acción. Envía un mensaje corto primero para activar este chat y vuelve a pulsar el botón.",
        "cb_unavailable": "Esta acción no está disponible ahora mismo.",
        "cb_not_authorized": "No autorizado.",
        "cb_out_of_date": "Ese botón ha caducado.",
        "cb_reminder_invalid": "Ese botón de recordatorio ya no es válido.",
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
            "⚠️ **Vos crédits de modèle IA sont épuisés**\n\n"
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
            "linkedin_story_bank_get": "🎨 Chargement de votre style et de vos histoires…",
            "linkedin_search_posts": "🔎 Recherche des posts qui performent sur LinkedIn…",
            "linkedin_fetch_post": "🔎 Lecture du post LinkedIn et du contexte…",
            "linkedin_fetch_comments": "💬 Lecture du fil de commentaires LinkedIn…",
            "linkedin_fetch_user_posts": "🔎 Analyse des posts et du style LinkedIn…",
            "linkedin_fetch_profile": "🔎 Consultation du profil LinkedIn…",
            "web_search": "🔎 Vérification des sources en direct…",
            "web_extract": "📄 Lecture du lien de référence…",
            "delegate_task": "✍️ Rédaction du brouillon dans votre voix…",
            "linkedin_check_post": "🧹 Polissage des accroches et du naturel…",
            "image_generate": "🎨 Création de votre visuel LinkedIn…",
            "linkedin_zernio_publish": "🚀 Préparation de votre publication LinkedIn…",
            "cronjob_manage": "⏰ Mise à jour de votre rappel de publication…",
            "cronjob": "⏰ Mise à jour de votre rappel de publication…",
        },
        "heartbeat_default_stem": "Travail en cours sur votre contenu LinkedIn",
        "heartbeat_short": "{stem} (traitement en arrière-plan, merci de patienter un instant)…",
        "heartbeat_long": "{stem} ({elapsed} écoulées, traitement en arrière-plan, merci de patienter quelques minutes)…",
        "style_header_prefix": "🎨 **Votre style d'écriture",
        "style_header": "🎨 **Votre style d'écriture ({ex_count}/{max_ex} exemples · {neg_count}/{max_neg} contre-exemples)**\n",
        "style_empty": (
            "Vous n'avez pas encore ajouté d'exemples d'écriture, et c'est l'élément clé pour que vos posts sonnent vraiment comme vous.\n\n"
            "Envoyez jusqu'à **4 posts ou articles que vous avez écrits**, collez l'**URL de votre profil LinkedIn**, ou appuyez sur un bouton ci-dessous !"
        ),
        "drafts_header": "📝 **Vos brouillons et file LinkedIn**\n",
        "drafts_empty": "Aucun brouillon ni post programmé pour l'instant. Donnez-moi un sujet ou une anecdote et je rédige votre premier brouillon !",
        "connect_unavailable": "Le service de publication est momentanément indisponible.",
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
        "cb_working": "Compris, je m'en occupe…",
        "cb_send_failed": "Impossible d'envoyer cette action. Réessayez ou tapez votre choix.",
        "cb_start_failed": "Impossible de lancer cette action. Envoyez d'abord un court message pour activer ce chat, puis appuyez à nouveau sur le bouton.",
        "cb_unavailable": "Cette action est indisponible pour le moment.",
        "cb_not_authorized": "Non autorisé.",
        "cb_out_of_date": "Ce bouton n'est plus à jour.",
        "cb_reminder_invalid": "Ce bouton de rappel n'est plus valide.",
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
            "linkedin_story_bank_get": "🎨 A carregar a tua voz e banco de histórias…",
            "linkedin_search_posts": "🔎 A pesquisar o que está a resultar no LinkedIn…",
            "linkedin_fetch_post": "🔎 A ler essa publicação do LinkedIn e o contexto…",
            "linkedin_fetch_comments": "💬 A rever os comentários no LinkedIn…",
            "linkedin_fetch_user_posts": "🔎 A analisar publicações e estilo no LinkedIn…",
            "linkedin_fetch_profile": "🔎 A consultar o perfil de LinkedIn…",
            "web_search": "🔎 A consultar fontes e contexto em direto…",
            "web_extract": "📄 A ler a ligação de referência…",
            "delegate_task": "✍️ A redigir o teu rascunho com a tua voz…",
            "linkedin_check_post": "🧹 A polir ganchos, ritmo e frases naturais…",
            "image_generate": "🎨 A gerar o teu visual de LinkedIn…",
            "linkedin_zernio_publish": "🚀 A preparar a tua publicação de LinkedIn…",
            "cronjob_manage": "⏰ A atualizar o teu lembrete de publicação…",
            "cronjob": "⏰ A atualizar o teu lembrete de publicação…",
        },
        "heartbeat_default_stem": "A trabalhar no teu conteúdo de LinkedIn",
        "heartbeat_short": "{stem} (a trabalhar em segundo plano, aguarda um momento)…",
        "heartbeat_long": "{stem} ({elapsed} decorridos, a trabalhar em segundo plano, aguarda alguns minutos)…",
        "style_header_prefix": "🎨 **O teu estilo de escrita",
        "style_header": "🎨 **O teu estilo de escrita ({ex_count}/{max_ex} exemplos · {neg_count}/{max_neg} contra-exemplos)**\n",
        "style_empty": (
            "Ainda não adicionaste exemplos de escrita, e isso é o fator principal para as tuas publicações soarem a ti em vez de IA.\n\n"
            "Envia até **4 publicações ou artigos que tenhas escrito**, cola o **URL do teu perfil de LinkedIn** ou toca num botão abaixo para começar!"
        ),
        "drafts_header": "📝 **Os teus rascunhos e fila de LinkedIn**\n",
        "drafts_empty": "Ainda não tens rascunhos nem publicações agendadas. Conta-me um tema ou história e escrevo o teu primeiro rascunho!",
        "connect_unavailable": "O serviço de publicação está temporariamente indisponível.",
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
        "cb_working": "Combinado, já estou nisso…",
        "cb_send_failed": "Não foi possível enviar. Toca novamente ou escreve a tua escolha.",
        "cb_start_failed": "Não consegui iniciar essa ação. Envia primeiro uma mensagem rápida para ativar este chat e volta a tocar no botão.",
        "cb_unavailable": "Esta ação não está disponível neste momento.",
        "cb_not_authorized": "Sem autorização.",
        "cb_out_of_date": "Esse botão já expirou.",
        "cb_reminder_invalid": "Esse botão de lembrete já não é válido.",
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
