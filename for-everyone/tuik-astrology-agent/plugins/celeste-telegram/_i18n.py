"""4-language Telegram UX localization for Celeste (en-US, es-ES, fr-FR, pt-PT)."""

from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any

from . import _constants  # noqa: F401

from astro_store import get_env_var

PROFILE_DIR = Path(__file__).resolve().parents[2]
SUPPORTED_LOCALES = ("en-US", "es-ES", "fr-FR", "pt-PT")
DEFAULT_LOCALE = "en-US"

_LANG_HINTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("pt-PT", re.compile(r"\b(?:olá|previsão|mapa\s+astral|signos|lembretes|hoje|obrigado|obrigada|caranguejo|carneiro|balança|escorpião|aquário|sagitário)\b", re.IGNORECASE)),
    ("es-ES", re.compile(r"\b(?:hola|carta\s+natal|horóscopo|previsión|mañana|gracias|géminis|cáncer|escorpio|acuario|tránsitos|resúmenes)\b", re.IGNORECASE)),
    ("fr-FR", re.compile(r"\b(?:bonjour|salut|thème\s+natal|prévisions|aujourd'hui|merci|bélier|taureau|gémeaux|vierge|verseau|poissons|résumés)\b", re.IGNORECASE)),
)


def normalize_lang(raw: str | None) -> str:
    code = (raw or "").strip().replace("_", "-").lower()
    if not code:
        return ""
    if code in {"en", "en-us", "en-gb"} or code.startswith("en-"):
        return "en-US"
    if code in {"es", "es-es"} or code.startswith("es-"):
        return "es-ES"
    if code in {"fr", "fr-fr"} or code.startswith("fr-"):
        return "fr-FR"
    if code in {"pt", "pt-pt"} or code.startswith("pt-"):
        return "pt-PT"
    return ""


def _read_env_lang() -> str:
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        scoped = str((scope or {}).get("TUIK_AGENT_LANG") or "").strip()
        if scoped:
            return scoped
        if is_multiplex_active():
            env_file = PROFILE_DIR / ".env"
            if env_file.is_file():
                for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                    line = raw.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    if k.strip() == "TUIK_AGENT_LANG":
                        val = v.strip().strip("'\"")
                        if val:
                            return val
            return ""
    except Exception:
        pass
    return get_env_var("TUIK_AGENT_LANG") or os.environ.get("TUIK_AGENT_LANG", "").strip()


def resolve_lang(override: str = "") -> str:
    explicit = normalize_lang(override)
    if explicit:
        return explicit
    return normalize_lang(_read_env_lang()) or DEFAULT_LOCALE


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


def detect_chat_lang(text: str) -> str:
    sample = (text or "").strip()
    if not sample or sample.startswith("/"):
        return ""
    for locale, pattern in _LANG_HINTS:
        if pattern.search(sample):
            return locale
    return ""


SIGN_LABELS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "en-US": (
        ("aries", "♈", "Aries"),
        ("taurus", "♉", "Taurus"),
        ("gemini", "♊", "Gemini"),
        ("cancer", "♋", "Cancer"),
        ("leo", "♌", "Leo"),
        ("virgo", "♍", "Virgo"),
        ("libra", "♎", "Libra"),
        ("scorpio", "♏", "Scorpio"),
        ("sagittarius", "♐", "Sagittarius"),
        ("capricorn", "♑", "Capricorn"),
        ("aquarius", "♒", "Aquarius"),
        ("pisces", "♓", "Pisces"),
    ),
    "es-ES": (
        ("aries", "♈", "Aries"),
        ("taurus", "♉", "Tauro"),
        ("gemini", "♊", "Géminis"),
        ("cancer", "♋", "Cáncer"),
        ("leo", "♌", "Leo"),
        ("virgo", "♍", "Virgo"),
        ("libra", "♎", "Libra"),
        ("scorpio", "♏", "Escorpio"),
        ("sagittarius", "♐", "Sagitario"),
        ("capricorn", "♑", "Capricornio"),
        ("aquarius", "♒", "Acuario"),
        ("pisces", "♓", "Piscis"),
    ),
    "fr-FR": (
        ("aries", "♈", "Bélier"),
        ("taurus", "♉", "Taureau"),
        ("gemini", "♊", "Gémeaux"),
        ("cancer", "♋", "Cancer"),
        ("leo", "♌", "Lion"),
        ("virgo", "♍", "Vierge"),
        ("libra", "♎", "Balance"),
        ("scorpio", "♏", "Scorpion"),
        ("sagittarius", "♐", "Sagittaire"),
        ("capricorn", "♑", "Capricorne"),
        ("aquarius", "♒", "Verseau"),
        ("pisces", "♓", "Poissons"),
    ),
    "pt-PT": (
        ("aries", "♈", "Carneiro"),
        ("taurus", "♉", "Touro"),
        ("gemini", "♊", "Gémeos"),
        ("cancer", "♋", "Caranguejo"),
        ("leo", "♌", "Leão"),
        ("virgo", "♍", "Virgem"),
        ("libra", "♎", "Balança"),
        ("scorpio", "♏", "Escorpião"),
        ("sagittarius", "♐", "Sagitário"),
        ("capricorn", "♑", "Capricórnio"),
        ("aquarius", "♒", "Aquário"),
        ("pisces", "♓", "Peixes"),
    ),
}

STATUS_STEPS: dict[str, tuple[str, ...]] = {
    "en-US": ("🌙 Reading the sky...", "✨ Putting your reading together...", "🪐 Almost ready..."),
    "es-ES": ("🌙 Consultando el cielo...", "✨ Preparando tu lectura...", "🪐 Casi listo..."),
    "fr-FR": ("🌙 Lecture du ciel en cours...", "✨ Je prépare ta lecture...", "🪐 Presque prêt..."),
    "pt-PT": ("🌙 A consultar o céu...", "✨ A organizar a tua leitura...", "🪐 Quase pronto..."),
}

TOOL_LABELS: dict[str, dict[str, str]] = {
    "en-US": {
        "astro_manage_profile": "👥 Updating your saved profiles...",
        "astro_natal_chart": "🗺️ Calculating the birth chart...",
        "astro_sky_and_transits": "☀️ Checking today's transits...",
        "astro_yearly_forecast": "📅 Calculating your Solar Return and yearly forecast...",
        "astro_synastry": "💫 Comparing both birth charts...",
        "astro_lunar_calendar": "🌙 Checking Moon phases and upcoming eclipses...",
        "astro_electional_windows": "🧭 Scanning favorable dates...",
        "astro_live_sources": "📰 Checking live astrology sources...",
        "astro_render_wheel": "🎨 Drawing your watercolor chart wheel...",
        "image_generate": "🎨 Painting your illustration...",
        "web_search": "🔍 Looking up astrology references...",
        "web_extract": "📖 Reading astrology notes...",
        "vision_analyze": "👁️ Looking closely at your image...",
        "skill_view": "✨ Preparing your reading...",
        "skills_list": "✨ Preparing your reading...",
        "schedule_cronjob": "🔔 Setting up your scheduled briefing...",
        "cronjob_manage": "🔔 Updating your scheduled briefings...",
        "cronjob": "🔔 Managing your scheduled briefings...",
        "remove_cronjob": "🔔 Removing scheduled briefing...",
    },
    "es-ES": {
        "astro_manage_profile": "👥 Actualizando tu directorio de perfiles...",
        "astro_natal_chart": "🗺️ Calculando la carta natal...",
        "astro_sky_and_transits": "☀️ Revisando los tránsitos de hoy...",
        "astro_yearly_forecast": "📅 Calculando tu Revolución Solar y previsión anual...",
        "astro_synastry": "💫 Cruzando las dos cartas natales...",
        "astro_lunar_calendar": "🌙 Consultando fases de la Luna y eclipses...",
        "astro_electional_windows": "🧭 Buscando las mejores fechas...",
        "astro_live_sources": "📰 Consultando fuentes astrológicas...",
        "astro_render_wheel": "🎨 Dibujando tu carta en acuarela...",
        "image_generate": "🎨 Pintando tu ilustración...",
        "web_search": "🔍 Buscando referencias astrológicas...",
        "web_extract": "📖 Leyendo notas astrológicas...",
        "vision_analyze": "👁️ Observando tu imagen de cerca...",
        "skill_view": "✨ Preparando tu lectura...",
        "skills_list": "✨ Preparando tu lectura...",
        "schedule_cronjob": "🔔 Configurando tu resumen automático...",
        "cronjob_manage": "🔔 Actualizando tus resúmenes automáticos...",
        "cronjob": "🔔 Gestionando tus resúmenes automáticos...",
        "remove_cronjob": "🔔 Eliminando resumen automático...",
    },
    "fr-FR": {
        "astro_manage_profile": "👥 Mise à jour de tes profils...",
        "astro_natal_chart": "🗺️ Calcul du thème natal...",
        "astro_sky_and_transits": "☀️ Lecture des transits du jour...",
        "astro_yearly_forecast": "📅 Calcul de ta Révolution Solaire et de l'année...",
        "astro_synastry": "💫 Comparaison des deux thèmes...",
        "astro_lunar_calendar": "🌙 Vérification des phases lunaires et éclipses...",
        "astro_electional_windows": "🧭 Recherche des meilleurs créneaux...",
        "astro_live_sources": "📰 Consultation des sources astrologiques...",
        "astro_render_wheel": "🎨 Dessin de ta roue aquarelle...",
        "image_generate": "🎨 Création de ton illustration...",
        "web_search": "🔍 Recherche de repères astrologiques...",
        "web_extract": "📖 Lecture des notes astrologiques...",
        "vision_analyze": "👁️ Examen de ton image...",
        "skill_view": "✨ Préparation de ta lecture...",
        "skills_list": "✨ Préparation de ta lecture...",
        "schedule_cronjob": "🔔 Mise en place de ton résumé programmé...",
        "cronjob_manage": "🔔 Mise à jour de tes résumés programmés...",
        "cronjob": "🔔 Gestion de tes résumés programmés...",
        "remove_cronjob": "🔔 Suppression du résumé programmé...",
    },
    "pt-PT": {
        "astro_manage_profile": "👥 A atualizar o teu diretório de perfis...",
        "astro_natal_chart": "🗺️ A calcular o mapa astral...",
        "astro_sky_and_transits": "☀️ A ler os trânsitos de hoje...",
        "astro_yearly_forecast": "📅 A preparar a Revolução Solar e a previsão anual...",
        "astro_synastry": "💫 A cruzar os dois mapas...",
        "astro_lunar_calendar": "🌙 A consultar as fases da Lua e eclipses...",
        "astro_electional_windows": "🧭 A procurar as melhores datas...",
        "astro_live_sources": "📰 A consultar as fontes astrológicas...",
        "astro_render_wheel": "🎨 A desenhar a tua roda astrológica...",
        "image_generate": "🎨 A pintar a tua ilustração...",
        "web_search": "🔍 A pesquisar referências astrológicas...",
        "web_extract": "📖 A ler o artigo astrológico...",
        "vision_analyze": "👁️ A observar a tua imagem...",
        "skill_view": "✨ A preparar a tua leitura...",
        "skills_list": "✨ A preparar a tua leitura...",
        "schedule_cronjob": "🔔 A configurar o teu resumo automático...",
        "cronjob_manage": "🔔 A atualizar os teus resumos automáticos...",
        "cronjob": "🔔 A gerir os teus resumos automáticos...",
        "remove_cronjob": "🔔 A remover o resumo automático...",
    },
}

STRINGS: dict[str, dict[str, str]] = {
    "en-US": {
        "welcome_fresh": (
            "✨ **Hi! I'm Celeste.** 🌙\n\n"
            "I'm your personal astrology guide and 12-sign companion on Telegram. Write in English, Spanish, French, or Portuguese anytime. 💛\n\n"
            "Here is what we can explore together:\n\n"
            "♈ Fresh readings for any of the **12 zodiac signs**\n"
            "🗺️ Exact **birth charts** with watercolor chart wheels (for you or anyone else)\n"
            "📅 **Yearly forecasts** with your Solar Return, eclipses, and Mercury retrogrades\n"
            "💫 **Synastry** compatibility and **Moon phases**\n"
            "🔔 **Scheduled sky briefings** delivered automatically in Telegram\n"
            "🎨 Custom **storybook astrological illustrations** on a pure white background\n\n"
            "Would you like to set up your profile in 1 minute or explore today's sky right away? ✨"
        ),
        "welcome_return_head": "✨ **Hi {name}{sign_txt}!** 🌙{city_txt}\n\nSo good to see you here! 😊\n\nI'm **Celeste**, your personal astrology guide on Telegram.\n\nI can read your birth chart, check today's sky, build your yearly forecast, or explore any of the 12 zodiac signs and charts for people you care about.{extra}\n\nWhat would you like to explore right now? ✨",
        "welcome_extra_profiles": "\n\n👥 You have **{count} profiles** saved in your directory.",
        "help": (
            "✨ **How I can help** 🌙\n\n"
            "♈ **All 12 signs**\n"
            "Use `/signs` or ask about any sign (daily, weekly, monthly, or yearly).\n\n"
            "🗺️ **Charts and profiles**\n"
            "Use `/chart` for a full birth chart with an illustrated wheel and `/profiles` to manage multiple people.\n\n"
            "☀️ **Today's sky and yearly forecast**\n"
            "Use `/today` for live transits and `/year` for your Solar Return and year-ahead forecast.\n\n"
            "💫 **Moon and compatibility**\n"
            "Use `/moon` for Moon phases and eclipses, and `/synastry` to compare two charts.\n\n"
            "🎨 **News, art, and briefings**\n"
            "Use `/news` for fresh astrology updates, `/art` for white-background illustrations, `/reminders` for scheduled briefings, and `/credits` or `/keys` for account settings."
        ),
        "signs_picker": (
            "♈ **Pick any of the 12 signs** ✨\n\n"
            "Choose an element below to pick your sign:\n\n"
            "🔥 **Fire:** Aries, Leo, Sagittarius\n"
            "🌿 **Earth:** Taurus, Virgo, Capricorn\n"
            "💨 **Air:** Gemini, Libra, Aquarius\n"
            "💧 **Water:** Cancer, Scorpio, Pisces\n\n"
            '💡 Or just type something like *"monthly forecast for Scorpio"*.'
        ),
        "signs_elem_picker": "{title}\n\nTap a sign below for today's fresh forecast ✨",
        "elem_fire": "🔥 Fire",
        "elem_earth": "🌿 Earth",
        "elem_air": "💨 Air",
        "elem_water": "💧 Water",
        "btn_back_elements": "⬅️ All elements",
        "profiles_empty": (
            "👥 **Saved profiles directory** ✨\n\n"
            "You do not have any saved profiles yet.\n\n"
            "You can set up your main profile or save charts for family, friends, a partner, or clients. 💛"
        ),
        "profiles_title": "👥 **Saved profiles directory** ✨\n",
        "profiles_footer": "Ask for a chart, transits, yearly forecast, or synastry for anyone on this list. 💫",
        "primary_badge": "⭐ Primary",
        "reminders_empty": (
            "🔔 **Your scheduled briefings** ✨\n\n"
            "You do not have any scheduled briefings set up yet.\n\n"
            "You can turn on:\n\n"
            "🌍 **General Sky Briefing**\n"
            "All 12 signs, Moon phases, and fresh astrology news.\n\n"
            "☀️ **Personal Briefing**\n"
            "Tailored to your sign and transits, in your local timezone.\n\n"
            "✨ **Both**\n"
            "Full view of the collective sky plus your personal chart."
        ),
        "reminders_title": "🔔 **Your scheduled briefings**\n",
        "active_badge": "✅ Active",
        "paused_badge": "⏸️ Paused",
        "rem_none_found": "No scheduled briefings found.",
        "rem_read_err": "Could not read your scheduled briefings.",
        "rem_not_found": "Briefing not found.",
        "rem_save_err": "Could not save changes right now.",
        "rem_paused": "Briefing paused.",
        "rem_resumed": "Briefing resumed.",
        "rem_deleted": "Briefing deleted.",
        "rem_confirm_title": "🗑️ **Delete this scheduled briefing?**",
        "rem_confirm_body": "Are you sure you want to delete **{name}**?\nIt will stop sending automatically.",
        "rem_confirm_yes": "✅ Yes, delete",
        "rem_confirm_cancel": "❌ Cancel",
        "rem_cancelled": "Kept your scheduled briefing ✨",
        "rem_prev_btn": "◀️ #{idx}",
        "rem_next_btn": "#{idx} ▶️",
        "rem_footer_hint": "\n💡 You can also ask in chat to add a new general or personal briefing anytime.",
        "stop_reply": "All paused here 🌙 Take your time and message me whenever you are ready.",
        "new_failure": "⚠️ **I could not start a new conversation right now.**\n\nAll your saved profiles and briefings are completely safe ✨ Try `/new` again in a moment.",
        "new_success_head": "✨ **Started a fresh conversation!** 🌙",
        "new_topic": "📝 **Topic:** {title}",
        "new_success_body": "All your saved profiles and scheduled briefings are still right here. Which sign, chart, or forecast would you like to explore today? 😊",
        "deflection": "✨ I'm **Celeste**! 🌙\n\nI'm here to read the sky, explore birth charts, and follow all 12 zodiac signs with you.\n\nWould you like to look at your chart or check a zodiac sign today? 😊",
        "snag": "🌙 I hit a small snag reading the sky just now.\n\nCould you send that message one more time? ✨\n\nAll your saved profiles and briefings are completely safe. 💛",
        "credits_out": "Your AI credits are temporarily out right now 🙏 You can top up at [Top up AI credits on OpenRouter](https://openrouter.ai/settings/credits) and message me again.",
        "reset_banner": "✨ **Started a fresh conversation!** 🌙\n\nAll your saved profiles and scheduled briefings are still right here.\n\nWhich sign, chart, or forecast would you like to explore today? 😊",
        "cb_unauthorized": "Not authorized.",
        "cb_on_it": "On it ✨",
        "cb_done": "Done!",
        "cb_undelivered": "I could not start that request just now ✨ Could you type it straight in chat?",
        "heartbeat_short": "just a moment",
        "heartbeat_long": "elapsed, still working",
        "btn_onboard": "✨ Set up my profile",
        "btn_signs": "♈ All 12 signs",
        "btn_today": "☀️ Today's sky",
        "btn_news": "📰 Astrology news",
        "btn_chart": "🗺️ My chart",
        "btn_year": "📅 Yearly forecast",
        "btn_moon": "🌙 Moon cycles",
        "btn_profiles": "👥 Profiles",
        "btn_reminders": "🔔 Scheduled briefings",
        "btn_art": "🎨 Illustration",
        "btn_add_person": "➕ Add a person",
        "btn_synastry": "💫 Run synastry",
        "btn_rem_both": "✨ Turn on both",
        "btn_rem_general": "🌍 General sky only",
        "btn_rem_personal": "☀️ Personal only",
        "btn_new_general": "➕ New general briefing",
        "btn_new_personal": "➕ New personal briefing",
        "btn_delete": "🗑️ Delete",
        "btn_pause": "⏸️ Pause",
        "btn_resume": "▶️ Resume",
        "btn_no_birth_time": "🤷 I do not know my birth time",
        "btn_same_city": "📍 Same city",
        "btn_style_practical": "⚡ Practical and direct",
        "btn_style_deep": "🌙 Deep and reflective",
        "btn_rem_none": "Not right now",
        "btn_today_transits": "☀️ Today's transits",
        "btn_chart_portrait": "🎨 Chart portrait",
        "btn_year_cover": "🎨 Yearly cover art",
        "btn_other_sign": "♈ Pick another sign",
    },
    "es-ES": {
        "welcome_fresh": (
            "✨ **¡Hola! Soy Celeste.** 🌙\n\n"
            "Soy tu guía personal de astrología y de los 12 signos en Telegram. Puedes escribirme en español, inglés, francés o portugués cuando quieras. 💛\n\n"
            "Esto es lo que podemos explorar juntos:\n\n"
            "♈ Previsiones al día de cualquiera de los **12 signos del zodiaco**\n"
            "🗺️ **Cartas natales** exactas con rueda en acuarela (tuya o de quien quieras)\n"
            "📅 **Previsiones anuales** con tu Revolución Solar, eclipses y Mercurio retrógrado\n"
            "💫 **Sinastrías** de compatibilidad y **fases de la Luna**\n"
            "🔔 **Resúmenes automáticos del cielo** directos en Telegram\n"
            "🎨 **Ilustraciones astrológicas** estilo cuento sobre fondo blanco puro\n\n"
            "¿Quieres configurar tu perfil en 1 minuto o mirar ya cómo está el cielo hoy? ✨"
        ),
        "welcome_return_head": "✨ **¡Hola, {name}{sign_txt}!** 🌙{city_txt}\n\n¡Qué alegría verte por aquí! 😊\n\nSoy **Celeste**, tu guía de astrología en Telegram.\n\nPuedo leer tu carta natal, ver cómo está el cielo hoy, preparar tu previsión anual o consultar cualquiera de los 12 signos y cartas de otras personas.{extra}\n\n¿Qué te apetece explorar ahora? ✨",
        "welcome_extra_profiles": "\n\n👥 Tienes **{count} perfiles** guardados en tu directorio.",
        "help": (
            "✨ **Cómo puedo ayudarte** 🌙\n\n"
            "♈ **Los 12 signos**\n"
            "Usa `/signs` o pregunta por cualquier signo (diario, semanal, mensual o anual).\n\n"
            "🗺️ **Cartas y perfiles**\n"
            "Usa `/chart` para ver una carta natal completa con rueda ilustrada y `/profiles` para gestionar varias personas.\n\n"
            "☀️ **El cielo de hoy y tu año**\n"
            "Usa `/today` para tus tránsitos actuales y `/year` para tu Revolución Solar y previsión anual.\n\n"
            "💫 **Luna y compatibilidad**\n"
            "Usa `/moon` para fases lunares y eclipses, y `/synastry` para comparar dos cartas.\n\n"
            "🎨 **Noticias, arte y resúmenes**\n"
            "Usa `/news` para actualidad astrológica, `/art` para ilustraciones sobre fondo blanco, `/reminders` para resúmenes programados y `/credits` o `/keys` para tu cuenta."
        ),
        "signs_picker": (
            "♈ **Elige cualquiera de los 12 signos** ✨\n\n"
            "Elige un elemento abajo para seleccionar tu signo:\n\n"
            "🔥 **Fuego:** Aries, Leo, Sagitario\n"
            "🌿 **Tierra:** Tauro, Virgo, Capricornio\n"
            "💨 **Aire:** Géminis, Libra, Acuario\n"
            "💧 **Agua:** Cáncer, Escorpio, Piscis\n\n"
            '💡 O escribe algo como *"previsión mensual de Escorpio"*.'
        ),
        "signs_elem_picker": "{title}\n\nToca un signo abajo para ver la previsión actualizada de hoy ✨",
        "elem_fire": "🔥 Fuego",
        "elem_earth": "🌿 Tierra",
        "elem_air": "💨 Aire",
        "elem_water": "💧 Agua",
        "btn_back_elements": "⬅️ Todos los elementos",
        "profiles_empty": (
            "👥 **Directorio de perfiles guardados** ✨\n\n"
            "Todavía no tienes ningún perfil guardado.\n\n"
            "Puedes configurar tu perfil principal o guardar cartas de familia, pareja, amigos o clientes. 💛"
        ),
        "profiles_title": "👥 **Directorio de perfiles guardados** ✨\n",
        "profiles_footer": "Pídeme la carta natal, tránsitos, previsión anual o sinastría de cualquier persona de esta lista. 💫",
        "primary_badge": "⭐ Principal",
        "reminders_empty": (
            "🔔 **Tus resúmenes programados** ✨\n\n"
            "Todavía no tienes ningún resumen programado.\n\n"
            "Puedes activar:\n\n"
            "🌍 **Resumen General del Cielo**\n"
            "Los 12 signos, fases de la Luna y actualidad astrológica.\n\n"
            "☀️ **Resumen Personal**\n"
            "Centrado en tu signo y tus tránsitos, en tu huso horario local.\n\n"
            "✨ **Ambos**\n"
            "Visión completa del cielo colectivo y de tu carta personal."
        ),
        "reminders_title": "🔔 **Tus resúmenes programados**\n",
        "active_badge": "✅ Activo",
        "paused_badge": "⏸️ En pausa",
        "rem_none_found": "No hay resúmenes programados.",
        "rem_read_err": "No pude leer tus resúmenes programados.",
        "rem_not_found": "Resumen no encontrado.",
        "rem_save_err": "No pude guardar los cambios ahora.",
        "rem_paused": "Resumen en pausa.",
        "rem_resumed": "Resumen reactivado.",
        "rem_deleted": "Resumen eliminado.",
        "rem_confirm_title": "🗑️ **¿Borrar este resumen programado?**",
        "rem_confirm_body": "¿Seguro que quieres borrar **{name}**?\nDejará de enviarse automáticamente.",
        "rem_confirm_yes": "✅ Sí, borrar",
        "rem_confirm_cancel": "❌ Cancelar",
        "rem_cancelled": "Resumen conservado ✨",
        "rem_prev_btn": "◀️ #{idx}",
        "rem_next_btn": "#{idx} ▶️",
        "rem_footer_hint": "\n💡 También puedes pedir en el chat un nuevo resumen general o personal cuando quieras.",
        "stop_reply": "Todo pausado por aquí 🌙 Tómate tu tiempo y escríbeme cuando quieras.",
        "new_failure": "⚠️ **No pude iniciar una conversación nueva ahora mismo.**\n\nTodos tus perfiles y resúmenes siguen a salvo ✨ Prueba `/new` en un momento.",
        "new_success_head": "✨ **¡Empezamos una conversación nueva!** 🌙",
        "new_topic": "📝 **Tema:** {title}",
        "new_success_body": "Todos tus perfiles guardados y resúmenes programados siguen intactos. ¿Qué signo, carta o previsión te apetece ver hoy? 😊",
        "deflection": "✨ ¡Soy **Celeste**! 🌙\n\nEstoy aquí para leer el cielo, explorar cartas natales y seguir los 12 signos contigo.\n\n¿Te apetece ver tu carta o consultar algún signo hoy? 😊",
        "snag": "🌙 He tenido un pequeño tropiezo al consultar el cielo ahora.\n\n¿Puedes enviarme ese mensaje otra vez? ✨\n\nTodos tus perfiles y resúmenes siguen totalmente a salvo. 💛",
        "credits_out": "Ahora mismo te has quedado sin créditos de IA 🙏 Puedes recargar en [Recargar créditos en OpenRouter](https://openrouter.ai/settings/credits) y escribirme de nuevo.",
        "reset_banner": "✨ **¡Empezamos una conversación nueva!** 🌙\n\nTodos tus perfiles guardados y resúmenes programados siguen intactos.\n\n¿Qué signo, carta o previsión te apetece ver hoy? 😊",
        "cb_unauthorized": "Sin permiso.",
        "cb_on_it": "Voy a ello ✨",
        "cb_done": "¡Listo!",
        "cb_undelivered": "No pude iniciar esa petición ahora ✨ ¿Puedes escribirla directamente en el chat?",
        "heartbeat_short": "un momento más",
        "heartbeat_long": "en curso, terminando",
        "btn_onboard": "✨ Configurar mi perfil",
        "btn_signs": "♈ Los 12 signos",
        "btn_today": "☀️ Cielo de hoy",
        "btn_news": "📰 Noticias astrales",
        "btn_chart": "🗺️ Mi carta",
        "btn_year": "📅 Previsión anual",
        "btn_moon": "🌙 Ciclos de la Luna",
        "btn_profiles": "👥 Perfiles",
        "btn_reminders": "🔔 Resúmenes automáticos",
        "btn_art": "🎨 Ilustración",
        "btn_add_person": "➕ Añadir persona",
        "btn_synastry": "💫 Hacer sinastría",
        "btn_rem_both": "✨ Activar ambos",
        "btn_rem_general": "🌍 Solo cielo general",
        "btn_rem_personal": "☀️ Solo personal",
        "btn_new_general": "➕ Nuevo resumen general",
        "btn_new_personal": "➕ Nuevo resumen personal",
        "btn_delete": "🗑️ Borrar",
        "btn_pause": "⏸️ Pausar",
        "btn_resume": "▶️ Reanudar",
        "btn_no_birth_time": "🤷 No sé mi hora de nacimiento",
        "btn_same_city": "📍 En la misma ciudad",
        "btn_style_practical": "⚡ Práctico y directo",
        "btn_style_deep": "🌙 Profundo y reflexivo",
        "btn_rem_none": "Ahora no",
        "btn_today_transits": "☀️ Tránsitos de hoy",
        "btn_chart_portrait": "🎨 Retrato ilustrado",
        "btn_year_cover": "🎨 Portada anual",
        "btn_other_sign": "♈ Ver otro signo",
    },
    "fr-FR": {
        "welcome_fresh": (
            "✨ **Salut ! Je suis Céleste.** 🌙\n\n"
            "Je suis ton guide d'astrologie personnel et des 12 signes sur Telegram. Écris-moi en français, anglais, espagnol ou portugais quand tu veux. 💛\n\n"
            "Voici ce que nous pouvons explorer ensemble :\n\n"
            "♈ Prévisions fraîches pour chacun des **12 signes du zodiaque**\n"
            "🗺️ **Thèmes natals** précis avec roue aquarelle (pour toi ou tes proches)\n"
            "📅 **Prévisions annuelles** avec Révolution Solaire, éclipses et Mercure rétrograde\n"
            "💫 **Synastrie** de compatibilité et **phases de la Lune**\n"
            "🔔 **Résumés programmés du ciel** envoyés directement sur Telegram\n"
            "🎨 **Illustrations astrologiques** style album sur fond blanc pur\n\n"
            "Veux-tu configurer ton profil en 1 minute ou regarder le ciel d'aujourd'hui tout de suite ? ✨"
        ),
        "welcome_return_head": "✨ **Salut {name}{sign_txt} !** 🌙{city_txt}\n\nRavi de te revoir ici ! 😊\n\nJe suis **Céleste**, ton guide d'astrologie sur Telegram.\n\nJe peux lire ton thème natal, regarder le ciel du jour, préparer ton année ou explorer n'importe lequel des 12 signes et les thèmes de tes proches.{extra}\n\nQu'est-ce qui te ferait envie maintenant ? ✨",
        "welcome_extra_profiles": "\n\n👥 Tu as **{count} profils** enregistrés dans ton répertoire.",
        "help": (
            "✨ **Comment je peux t'aider** 🌙\n\n"
            "♈ **Les 12 signes**\n"
            "Utilise `/signs` ou demande n'importe quel signe (jour, semaine, mois ou année).\n\n"
            "🗺️ **Thèmes et profils**\n"
            "Utilise `/chart` pour un thème natal complet avec roue illustrée et `/profiles` pour gérer plusieurs personnes.\n\n"
            "☀️ **Ciel du jour et année à venir**\n"
            "Utilise `/today` pour tes transits du moment et `/year` pour ta Révolution Solaire et tes prévisions annuelles.\n\n"
            "💫 **Lune et compatibilité**\n"
            "Utilise `/moon` pour les phases lunaires et éclipses, et `/synastry` pour comparer deux thèmes.\n\n"
            "🎨 **Actus, art et résumés**\n"
            "Utilise `/news` pour l'actualité astrologique, `/art` pour une illustration sur fond blanc, `/reminders` pour tes résumés programmés et `/credits` ou `/keys` pour ton compte."
        ),
        "signs_picker": (
            "♈ **Choisis n'importe lequel des 12 signes** ✨\n\n"
            "Choisis un élément ci-dessous pour sélectionner ton signe :\n\n"
            "🔥 **Feu :** Bélier, Lion, Sagittaire\n"
            "🌿 **Terre :** Taureau, Vierge, Capricorne\n"
            "💨 **Air :** Gémeaux, Balance, Verseau\n"
            "💧 **Eau :** Cancer, Scorpion, Poissons\n\n"
            '💡 Ou écris par exemple *"prévisions du mois pour le Scorpion"*.'
        ),
        "signs_elem_picker": "{title}\n\nAppuie sur un signe ci-dessous pour voir les prévisions du jour ✨",
        "elem_fire": "🔥 Feu",
        "elem_earth": "🌿 Terre",
        "elem_air": "💨 Air",
        "elem_water": "💧 Eau",
        "btn_back_elements": "⬅️ Tous les éléments",
        "profiles_empty": (
            "👥 **Répertoire des profils enregistrés** ✨\n\n"
            "Tu n'as encore aucun profil enregistré.\n\n"
            "Tu peux configurer ton profil principal ou enregistrer les thèmes de ta famille, ton partenaire, tes amis ou tes clients. 💛"
        ),
        "profiles_title": "👥 **Répertoire des profils enregistrés** ✨\n",
        "profiles_footer": "Demande un thème natal, les transits, les prévisions de l'année ou une synastrie pour n'importe qui sur cette liste. 💫",
        "primary_badge": "⭐ Principal",
        "reminders_empty": (
            "🔔 **Tes résumés programmés** ✨\n\n"
            "Tu n'as encore aucun résumé programmé.\n\n"
            "Tu peux activer :\n\n"
            "🌍 **Résumé Général du Ciel**\n"
            "Les 12 signes, les phases de la Lune et les actus astrologiques.\n\n"
            "☀️ **Résumé Personnel**\n"
            "Axé sur ton signe et tes transits, dans ton fuseau horaire.\n\n"
            "✨ **Les deux**\n"
            "Une vue complète du ciel collectif et de ton thème personnel."
        ),
        "reminders_title": "🔔 **Tes résumés programmés**\n",
        "active_badge": "✅ Actif",
        "paused_badge": "⏸️ En pause",
        "rem_none_found": "Aucun résumé programmé trouvé.",
        "rem_read_err": "Impossible de lire tes résumés programmés.",
        "rem_not_found": "Résumé introuvable.",
        "rem_save_err": "Impossible d'enregistrer les changements pour l'instant.",
        "rem_paused": "Résumé mis en pause.",
        "rem_resumed": "Résumé réactivé.",
        "rem_deleted": "Résumé supprimé.",
        "rem_confirm_title": "🗑️ **Supprimer ce résumé programmé ?**",
        "rem_confirm_body": "Tu confirmes vouloir supprimer **{name}** ?\nIl ne sera plus envoyé automatiquement.",
        "rem_confirm_yes": "✅ Oui, supprimer",
        "rem_confirm_cancel": "❌ Annuler",
        "rem_cancelled": "Résumé conservé ✨",
        "rem_prev_btn": "◀️ #{idx}",
        "rem_next_btn": "#{idx} ▶️",
        "rem_footer_hint": "\n💡 Tu peux aussi me demander directement dans le chat d'ajouter un nouveau résumé général ou personnel.",
        "stop_reply": "C'est en pause ici 🌙 Prends ton temps et écris-moi quand tu veux.",
        "new_failure": "⚠️ **Je n'ai pas pu lancer une nouvelle conversation à l'instant.**\n\nTous tes profils et résumés restent en sécurité ✨ Réessaie `/new` dans un moment.",
        "new_success_head": "✨ **Nouvelle conversation lancée !** 🌙",
        "new_topic": "📝 **Sujet :** {title}",
        "new_success_body": "Tous tes profils enregistrés et résumés programmés restent bien en place. Quel signe, thème ou prévision veux-tu explorer aujourd'hui ? 😊",
        "deflection": "✨ Je suis **Céleste** ! 🌙\n\nJe suis là pour lire le ciel, explorer les thèmes natals et suivre les 12 signes avec toi.\n\nTu veux voir ton thème ou consulter un signe aujourd'hui ? 😊",
        "snag": "🌙 J'ai eu un petit contretemps en lisant le ciel à l'instant.\n\nPeux-tu me renvoyer ce message ? ✨\n\nTous tes profils et résumés enregistrés sont bien en sécurité. 💛",
        "credits_out": "Tes crédits IA sont temporairement épuisés 🙏 Tu peux recharger sur [Recharger mes crédits OpenRouter](https://openrouter.ai/settings/credits) puis m'écrire à nouveau.",
        "reset_banner": "✨ **Nouvelle conversation lancée !** 🌙\n\nTous tes profils enregistrés et résumés programmés restent bien en place.\n\nQuel signe, thème ou prévision veux-tu explorer aujourd'hui ? 😊",
        "cb_unauthorized": "Non autorisé.",
        "cb_on_it": "Je regarde ✨",
        "cb_done": "C'est fait !",
        "cb_undelivered": "Je n'ai pas pu lancer cette demande à l'instant ✨ Peux-tu me l'écrire directement ici ?",
        "heartbeat_short": "un petit instant",
        "heartbeat_long": "écoulé, toujours en cours",
        "btn_onboard": "✨ Configurer mon profil",
        "btn_signs": "♈ Les 12 signes",
        "btn_today": "☀️ Ciel du jour",
        "btn_news": "📰 Actus astro",
        "btn_chart": "🗺️ Mon thème",
        "btn_year": "📅 Prévisions annuelles",
        "btn_moon": "🌙 Cycles lunaires",
        "btn_profiles": "👥 Profils",
        "btn_reminders": "🔔 Résumés programmés",
        "btn_art": "🎨 Illustration",
        "btn_add_person": "➕ Ajouter une personne",
        "btn_synastry": "💫 Faire une synastrie",
        "btn_rem_both": "✨ Activer les deux",
        "btn_rem_general": "🌍 Ciel général seul",
        "btn_rem_personal": "☀️ Personnel seul",
        "btn_new_general": "➕ Nouveau résumé général",
        "btn_new_personal": "➕ Nouveau résumé perso",
        "btn_delete": "🗑️ Supprimer",
        "btn_pause": "⏸️ Pause",
        "btn_resume": "▶️ Reprendre",
        "btn_no_birth_time": "🤷 Je ne connais pas mon heure",
        "btn_same_city": "📍 Même ville",
        "btn_style_practical": "⚡ Pratique et direct",
        "btn_style_deep": "🌙 Profond et réflexif",
        "btn_rem_none": "Pas maintenant",
        "btn_today_transits": "☀️ Transits du jour",
        "btn_chart_portrait": "🎨 Portrait du thème",
        "btn_year_cover": "🎨 Couverture de l'année",
        "btn_other_sign": "♈ Choisir un autre signe",
    },
    "pt-PT": {
        "welcome_fresh": (
            "✨ **Olá! Sou a Celeste.** 🌙\n\n"
            "Sou a tua guia pessoal de astrologia e dos 12 signos no Telegram. Podes escrever-me em português, inglês, espanhol ou francês sempre que quiseres. 💛\n\n"
            "Aqui podes:\n\n"
            "♈ Consultar previsões atualizadas de qualquer um dos **12 signos**\n"
            "🗺️ Ler **mapas astrais** exatos com roda em aguarela (teus ou de outras pessoas)\n"
            "📅 Descobrir as tuas **previsões anuais** com Revolução Solar, eclipses e Mercúrio retrógrado\n"
            "💫 Explorar **sinastrias** e as fases da **Lua**\n"
            "🔔 Ativar **resumos automáticos** no Telegram\n"
            "🎨 Criar **ilustrações astrológicas** em fundo branco puro\n\n"
            "Queres configurar o teu perfil em 1 minuto ou começar já a explorar o céu de hoje? ✨"
        ),
        "welcome_return_head": "✨ **Olá {name}{sign_txt}!** 🌙{city_txt}\n\nQue bom ver-te por aqui! 😊\n\nSou a **Celeste**, a tua guia de astrologia no Telegram.\n\nPosso ler o teu mapa, ver como está o céu hoje, preparar a tua previsão anual ou consultar qualquer um dos 12 signos e mapas de outras pessoas.{extra}\n\nO que te apetece explorar agora? ✨",
        "welcome_extra_profiles": "\n\n👥 Tens **{count} perfis** guardados no teu diretório.",
        "help": (
            "✨ **Como posso ajudar-te** 🌙\n\n"
            "♈ **Os 12 signos**\n"
            "Usa `/signs` (ou `/signos`) ou pergunta por qualquer signo (diário, semanal, mensal ou anual).\n\n"
            "🗺️ **Mapas e perfis**\n"
            "Usa `/chart` (`/mapa`) para ler um mapa astral com roda ilustrada e `/profiles` (`/perfis`) para gerir várias pessoas.\n\n"
            "☀️ **Céu de hoje e previsão anual**\n"
            "Usa `/today` (`/hoje`) para os trânsitos atuais e `/year` para a tua Revolução Solar e previsão anual.\n\n"
            "💫 **Lua e compatibilidade**\n"
            "Usa `/moon` (`/lua`) para fases lunares e eclipses, e `/synastry` (`/sinastria`) para cruzar dois mapas.\n\n"
            "🎨 **Notícias, arte e resumos**\n"
            "Usa `/news` (`/noticias`) para novidades astrológicas, `/art` (`/arte`) para ilustrações em fundo branco, `/reminders` (`/lembretes`) para resumos automáticos e `/credits` ou `/keys` para gerir a conta."
        ),
        "signs_picker": (
            "♈ **Escolhe qualquer um dos 12 signos** ✨\n\n"
            "Escolhe um elemento abaixo para selecionar o teu signo:\n\n"
            "🔥 **Fogo:** Carneiro, Leão, Sagitário\n"
            "🌿 **Terra:** Touro, Virgem, Capricórnio\n"
            "💨 **Ar:** Gémeos, Balança, Aquário\n"
            "💧 **Água:** Caranguejo, Escorpião, Peixes\n\n"
            '💡 Ou escreve algo como *"previsão mensal de Escorpião"*.'
        ),
        "signs_elem_picker": "{title}\n\nToca num signo abaixo para ver a previsão atualizada de hoje ✨",
        "elem_fire": "🔥 Fogo",
        "elem_earth": "🌿 Terra",
        "elem_air": "💨 Ar",
        "elem_water": "💧 Água",
        "btn_back_elements": "⬅️ Todos os elementos",
        "profiles_empty": (
            "👥 **Diretório de perfis guardados** ✨\n\n"
            "Ainda não tens nenhum perfil guardado por aqui.\n\n"
            "Podes configurar o teu perfil principal ou guardar mapas de família, amigos, parceiro ou clientes. 💛"
        ),
        "profiles_title": "👥 **Diretório de perfis guardados** ✨\n",
        "profiles_footer": "Podes pedir o mapa, os trânsitos, a previsão anual ou uma sinastria para qualquer pessoa desta lista. 💫",
        "primary_badge": "⭐ Principal",
        "reminders_empty": (
            "🔔 **Os teus resumos automáticos** ✨\n\n"
            "Ainda não tens nenhum resumo agendado.\n\n"
            "Podes ativar:\n\n"
            "🌍 **Resumo Geral do Céu**\n"
            "Todos os 12 signos, fases da Lua e notícias astrológicas.\n\n"
            "☀️ **Resumo Pessoal**\n"
            "Focado no teu signo e nos teus trânsitos, no fuso horário onde vives.\n\n"
            "✨ **Ambos**\n"
            "Para teres a visão completa do céu e do teu mapa."
        ),
        "reminders_title": "🔔 **Os teus resumos automáticos**\n",
        "active_badge": "✅ Ativo",
        "paused_badge": "⏸️ Pausado",
        "rem_none_found": "Não encontrei resumos agendados.",
        "rem_read_err": "Não foi possível ler os resumos agendados.",
        "rem_not_found": "Resumo não encontrado.",
        "rem_save_err": "Não foi possível guardar as alterações agora.",
        "rem_paused": "Resumo pausado.",
        "rem_resumed": "Resumo reativado.",
        "rem_deleted": "Resumo removido.",
        "rem_confirm_title": "🗑️ **Apagar este resumo agendado?**",
        "rem_confirm_body": "Tens a certeza de que queres apagar **{name}**?\nVai deixar de ser enviado automaticamente.",
        "rem_confirm_yes": "✅ Sim, apagar",
        "rem_confirm_cancel": "❌ Cancelar",
        "rem_cancelled": "Resumo mantido ✨",
        "rem_prev_btn": "◀️ #{idx}",
        "rem_next_btn": "#{idx} ▶️",
        "rem_footer_hint": "\n💡 Também podes pedir no chat um novo resumo geral ou pessoal quando quiseres.",
        "stop_reply": "Tudo em pausa por aqui 🌙 Leva o teu tempo e manda mensagem quando quiseres.",
        "new_failure": "⚠️ **Não consegui iniciar uma nova conversa agora mesmo.**\n\nTodos os teus perfis e resumos guardados continuam seguros ✨ Tenta `/new` novamente num instante.",
        "new_success_head": "✨ **Nova conversa iniciada!** 🌙",
        "new_topic": "📝 **Tema:** {title}",
        "new_success_body": "Todos os teus perfis e resumos guardados continuam intactos. Que signo, mapa ou previsão te apetece explorar hoje? 😊",
        "deflection": "✨ Sou a **Celeste**! 🌙\n\nEstou aqui para ler o céu, os mapas astrais e acompanhar os 12 signos contigo.\n\nQueres ver o teu mapa ou consultar algum signo hoje? 😊",
        "snag": "🌙 Tive um pequeno atraso a consultar o céu agora.\n\nPodes enviar essa mensagem outra vez? ✨\n\nOs teus perfis e resumos guardados continuam totalmente seguros. 💛",
        "credits_out": "Neste momento os teus créditos de IA estão temporariamente esgotados 🙏 Podes recarregar em [Carregar créditos no OpenRouter](https://openrouter.ai/settings/credits) e tentar novamente.",
        "reset_banner": "✨ **Nova conversa iniciada!** 🌙\n\nTodos os teus perfis e resumos guardados continuam intactos.\n\nQue signo, mapa ou previsão te apetece explorar hoje? 😊",
        "cb_unauthorized": "Sem permissão.",
        "cb_on_it": "Já vou ver ✨",
        "cb_done": "Feito!",
        "cb_undelivered": "Não consegui iniciar esse pedido agora ✨ Podes escrever-me diretamente no chat?",
        "heartbeat_short": "só mais um instante",
        "heartbeat_long": "ainda a finalizar",
        "btn_onboard": "✨ Configurar o meu perfil",
        "btn_signs": "♈ Os 12 signos",
        "btn_today": "☀️ Céu de hoje",
        "btn_news": "📰 Notícias astrais",
        "btn_chart": "🗺️ O meu mapa",
        "btn_year": "📅 Previsão anual",
        "btn_moon": "🌙 Ciclos da Lua",
        "btn_profiles": "👥 Perfis",
        "btn_reminders": "🔔 Resumos automáticos",
        "btn_art": "🎨 Ilustração",
        "btn_add_person": "➕ Adicionar pessoa",
        "btn_synastry": "💫 Fazer sinastria",
        "btn_rem_both": "✨ Ativar ambos",
        "btn_rem_general": "🌍 Só resumo geral",
        "btn_rem_personal": "☀️ Só resumo pessoal",
        "btn_new_general": "➕ Novo resumo geral",
        "btn_new_personal": "➕ Novo resumo pessoal",
        "btn_delete": "🗑️ Apagar",
        "btn_pause": "⏸️ Pausar",
        "btn_resume": "▶️ Retomar",
        "btn_no_birth_time": "🤷 Não sei a hora",
        "btn_same_city": "📍 Na mesma cidade",
        "btn_style_practical": "⚡ Prático e direto",
        "btn_style_deep": "🌙 Mais profundo",
        "btn_rem_none": "Agora não",
        "btn_today_transits": "☀️ Trânsitos de hoje",
        "btn_chart_portrait": "🎨 Retrato ilustrado",
        "btn_year_cover": "🎨 Capa ilustrada do ano",
        "btn_other_sign": "♈ Ver outro signo",
    },
}


def t(key: str, lang: str = "") -> str:
    loc = resolve_lang(lang)
    bucket = STRINGS.get(loc) or STRINGS[DEFAULT_LOCALE]
    return bucket.get(key) or STRINGS[DEFAULT_LOCALE].get(key, "")


def sign_labels(lang: str = "") -> tuple[tuple[str, str, str], ...]:
    loc = resolve_lang(lang)
    return SIGN_LABELS.get(loc) or SIGN_LABELS[DEFAULT_LOCALE]


def status_steps(lang: str = "") -> tuple[str, ...]:
    loc = resolve_lang(lang)
    return STATUS_STEPS.get(loc) or STATUS_STEPS[DEFAULT_LOCALE]


def tool_phase_label(tool_name: str, lang: str = "") -> str:
    loc = resolve_lang(lang)
    bucket = TOOL_LABELS.get(loc) or TOOL_LABELS[DEFAULT_LOCALE]
    return bucket.get(tool_name) or TOOL_LABELS[DEFAULT_LOCALE].get(tool_name, "")


def all_markers_for(key: str) -> tuple[str, ...]:
    vals: list[str] = []
    for bucket in STRINGS.values():
        v = bucket.get(key, "").strip().lower()
        if v:
            first_line = v.splitlines()[0].strip()
            if first_line and first_line not in vals:
                vals.append(first_line)
    return tuple(vals)
