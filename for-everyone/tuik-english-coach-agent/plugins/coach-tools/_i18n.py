"""4-language Telegram UX localization for English Coach Agent (en-US, es-ES, fr-FR, pt-PT)."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

PROFILE_DIR = Path(__file__).resolve().parents[2]
SUPPORTED_LOCALES = ("en-US", "es-ES", "fr-FR", "pt-PT")
DEFAULT_LOCALE = "en-US"


def _read_env_lang() -> str:
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        scoped = str((scope or {}).get("TUIK_AGENT_LANG") or "").strip()
        if scoped:
            return scoped
        multiplex = bool(is_multiplex_active())
    except Exception:
        multiplex = False

    if not multiplex:
        env_val = os.environ.get("TUIK_AGENT_LANG", "").strip()
        if env_val:
            return env_val

    env_file = PROFILE_DIR / ".env"
    if env_file.is_file():
        with contextlib.suppress(OSError):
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


def resolve_lang(override: str = "") -> str:
    explicit = normalize_lang(override)
    if explicit:
        return explicit
    return normalize_lang(_read_env_lang()) or DEFAULT_LOCALE


STATUS_STEPS: dict[str, tuple[str, ...]] = {
    "en-US": ("💭 Reading your message...", "✍️ Preparing your English reply...", "🌟 Almost ready..."),
    "es-ES": ("💭 Leyendo tu mensaje...", "✍️ Preparando tu respuesta en inglés...", "🌟 Casi listo..."),
    "fr-FR": ("💭 Lecture de ton message...", "✍️ Je prépare ta réponse en anglais...", "🌟 Presque prêt..."),
    "pt-PT": ("💭 A ler a tua mensagem...", "✍️ A preparar a tua resposta em inglês...", "🌟 Quase pronto..."),
}

TOOL_LABELS: dict[str, dict[str, str]] = {
    "en-US": {
        "coach_profile": "📘 Checking your learning profile...",
        "lingua_add": "📝 Saving to your word deck...",
        "lingua_due": "🧠 Checking your review words...",
        "lingua_grade": "✅ Updating your word progress...",
        "lingua_list": "📚 Looking at your saved words...",
        "lingua_remove": "📚 Updating your saved words...",
        "lingua_stats": "📊 Checking your progress...",
        "text_to_speech": "🗣️ Recording a voice note...",
        "skill_view": "📘 Preparing your lesson...",
        "session_search": "💭 Checking our recent lessons...",
    },
    "es-ES": {
        "coach_profile": "📘 Revisando tu perfil de aprendizaje...",
        "lingua_add": "📝 Guardando en tu mazo de vocabulario...",
        "lingua_due": "🧠 Revisando tus palabras de repaso...",
        "lingua_grade": "✅ Actualizando tu progreso...",
        "lingua_list": "📚 Viendo tus palabras guardadas...",
        "lingua_remove": "📚 Actualizando tus palabras guardadas...",
        "lingua_stats": "📊 Revisando tu progreso...",
        "text_to_speech": "🗣️ Grabando una nota de voz...",
        "skill_view": "📘 Preparando tu lección...",
        "session_search": "💭 Revisando nuestras lecciones recientes...",
    },
    "fr-FR": {
        "coach_profile": "📘 Vérification de ton profil...",
        "lingua_add": "📝 Ajout à ton carnet de vocabulaire...",
        "lingua_due": "🧠 Vérification de tes mots à réviser...",
        "lingua_grade": "✅ Mise à jour de ta progression...",
        "lingua_list": "📚 Consultation de tes mots enregistrés...",
        "lingua_remove": "📚 Mise à jour de tes mots enregistrés...",
        "lingua_stats": "📊 Consultation de tes progrès...",
        "text_to_speech": "🗣️ Enregistrement d'une note vocale...",
        "skill_view": "📘 Préparation de ta leçon...",
        "session_search": "💭 Vérification de nos dernières leçons...",
    },
    "pt-PT": {
        "coach_profile": "📘 A ver o teu perfil de aprendizagem...",
        "lingua_add": "📝 A guardar no teu baralho de vocabulário...",
        "lingua_due": "🧠 A verificar as palavras para rever...",
        "lingua_grade": "✅ A atualizar o teu progresso...",
        "lingua_list": "📚 A ver as tuas palavras guardadas...",
        "lingua_remove": "📚 A atualizar as tuas palavras guardadas...",
        "lingua_stats": "📊 A ver o teu progresso...",
        "text_to_speech": "🗣️ A gravar uma nota de voz...",
        "skill_view": "📘 A preparar a tua lição...",
        "session_search": "💭 A rever as nossas lições recentes...",
    },
}

STRINGS: dict[str, dict[str, str]] = {
    "en-US": {
        "welcome_fresh": (
            "👋 **Welcome to Your English Coach!** 🌟\n\n"
            "Write to me or send a voice note anytime. Practice stays in English matched to your level, and you can ask for grammar explanations in English, Spanish, French, or Portuguese anytime.\n\n"
            "Pick British or American English below, or jump straight into a quick start:"
        ),
        "welcome_back": (
            "👋 Welcome back, **{name}**! 🌟\n\n"
            "You're set to **{dialect_label}** at **{level_str}**.\n"
            "Send a message or voice note anytime, or pick a quick start below:"
        ),
        "help": (
            "👋 **How to Use Your English Coach**\n\n"
            "Send a text or a voice note anytime. Practice stays in English matched to your level, and grammar tips can also be explained in `en-US`, `es-ES`, `fr-FR`, or `pt-PT`.\n\n"
            "**Commands**\n"
            "• `/level`: See or change your level (A1 to C2, or write \"test me\")\n"
            "• `/dialect`: Choose British or American English\n"
            "• `/practice`: Practise a short conversation\n"
            "• `/quiz`: Take a 5-question quiz\n"
            "• `/words`: Learn 5 useful words or phrases\n"
            "• `/progress`: See your saved settings and recurring mistakes\n"
            "• `/credits`: Check your usage and remaining credits\n"
            "• `/keys`: Update your OpenRouter API key\n"
            "• `/new`: Start a fresh conversation"
        ),
        "new_head": "✨ **Started a fresh conversation!**",
        "new_topic": "📝 **Topic:** {title}",
        "new_greet": "Welcome back, **{name}**! ",
        "new_body": "{greeting}Your saved English choice, level, and notes are still here. Send a message or voice note whenever you're ready.",
        "stop": "Stopped the current reply. Send a message or voice note whenever you're ready.",
        "deflection": "I'm your English Coach, here to help you practise and improve your English.",
        "snag": "I hit a small snag finishing that reply. Please send your message once more.",
        "credits_out": (
            "⚠️ **Your AI credits ran out**\n\n"
            "Your OpenRouter balance needs a quick top-up before I can continue our lesson.\n"
            "→ [Top up AI credits on OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Your saved English preference and level are safe. Just message me again once topped up!"
        ),
        "cb_unauthorized": "Not authorized.",
        "cb_got_it": "Got it!",
        "cb_undelivered": "I couldn't start that just now. Please send it as a message instead.",
        "heartbeat_short": "just a moment",
        "heartbeat_long": "elapsed, still working",
        "btn_uk": "🇬🇧 British English",
        "btn_us": "🇺🇸 American English",
        "btn_test_level": "🎯 Test My Level",
        "btn_practice": "🗣️ Quick Practice",
        "btn_quiz": "📝 5-Question Quiz",
        "btn_words": "📚 5 New Words",
        "btn_progress": "📊 My Progress",
    },
    "es-ES": {
        "welcome_fresh": (
            "👋 **¡Te doy la bienvenida a tu English Coach!** 🌟\n\n"
            "Escríbeme o envía una nota de voz cuando quieras. Practicaremos en inglés adaptado a tu nivel, y puedo explicarte dudas de gramática o correcciones en español cuando lo necesites.\n\n"
            "Elige inglés británico o americano abajo, o empieza directamente:"
        ),
        "welcome_back": (
            "👋 ¡Qué bueno volver a verte, **{name}**! 🌟\n\n"
            "Tienes configurado **{dialect_label}** en nivel **{level_str}**.\n"
            "Envía un mensaje o una nota de voz cuando quieras, o elige un acceso rápido abajo:"
        ),
        "help": (
            "👋 **Cómo usar tu English Coach**\n\n"
            "Envía un texto o una nota de voz cuando quieras. Practicamos en inglés según tu nivel, y puedes pedir explicaciones en español (`es-ES`), inglés (`en-US`), francés (`fr-FR`) o portugués (`pt-PT`).\n\n"
            "**Comandos**\n"
            "• `/level`: Ver o cambiar tu nivel (A1 a C2, o escribe \"test me\")\n"
            "• `/dialect`: Elegir inglés británico o americano\n"
            "• `/practice`: Practicar una conversación breve\n"
            "• `/quiz`: Hacer un test de 5 preguntas\n"
            "• `/words`: Aprender 5 palabras o expresiones útiles\n"
            "• `/progress`: Ver tus ajustes y errores frecuentes\n"
            "• `/credits`: Ver tu consumo y saldo restante\n"
            "• `/keys`: Actualizar tu clave de OpenRouter\n"
            "• `/new`: Empezar una conversación nueva"
        ),
        "new_head": "✨ **¡Empezamos una conversación nueva!**",
        "new_topic": "📝 **Tema:** {title}",
        "new_greet": "¡Qué bueno verte de nuevo, **{name}**! ",
        "new_body": "{greeting}Tu variedad de inglés, tu nivel y tus notas siguen guardados. Escríbeme o envía una nota de voz cuando quieras.",
        "stop": "He detenido la respuesta actual. Escríbeme o manda una nota de voz cuando quieras seguir.",
        "deflection": "Soy tu English Coach, aquí para ayudarte a practicar y mejorar tu inglés.",
        "snag": "Tuve un pequeño tropiezo al terminar la respuesta. Por favor, envíame tu mensaje otra vez.",
        "credits_out": (
            "⚠️ **Se han acabado tus créditos de IA**\n\n"
            "Tu saldo de OpenRouter necesita una recarga rápida para continuar nuestra clase.\n"
            "→ [Recargar créditos en OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Tu nivel y tus notas siguen a salvo. Escríbeme en cuanto recargues."
        ),
        "cb_unauthorized": "Sin permiso.",
        "cb_got_it": "¡Marchando!",
        "cb_undelivered": "No pude iniciar eso ahora mismo. Escríbeme directamente en el chat.",
        "heartbeat_short": "un momento",
        "heartbeat_long": "en curso, terminando",
        "btn_uk": "🇬🇧 Inglés británico",
        "btn_us": "🇺🇸 Inglés americano",
        "btn_test_level": "🎯 Probar mi nivel",
        "btn_practice": "🗣️ Práctica rápida",
        "btn_quiz": "📝 Test de 5 preguntas",
        "btn_words": "📚 5 palabras nuevas",
        "btn_progress": "📊 Mi progreso",
    },
    "fr-FR": {
        "welcome_fresh": (
            "👋 **Bienvenue sur ton English Coach !** 🌟\n\n"
            "Écris-moi ou envoie une note vocale quand tu veux. On pratique en anglais adapté à ton niveau, et je peux expliquer la grammaire ou les corrections en français si besoin.\n\n"
            "Choisis l'anglais britannique ou américain ci-dessous, ou lance-toi directement :"
        ),
        "welcome_back": (
            "👋 Ravi de te revoir, **{name}** ! 🌟\n\n"
            "Ton profil est réglé sur **{dialect_label}** au niveau **{level_str}**.\n"
            "Envoie un message ou une note vocale quand tu veux, ou choisis un raccourci ci-dessous :"
        ),
        "help": (
            "👋 **Comment utiliser ton English Coach**\n\n"
            "Envoie un texte ou une note vocale quand tu veux. La pratique reste en anglais à ton niveau, et les explications fonctionnent aussi en français (`fr-FR`), anglais (`en-US`), espagnol (`es-ES`) ou portugais (`pt-PT`).\n\n"
            "**Commandes**\n"
            "• `/level` : Voir ou changer ton niveau (A1 à C2, ou écris \"test me\")\n"
            "• `/dialect` : Choisir l'anglais britannique ou américain\n"
            "• `/practice` : Pratiquer une courte conversation\n"
            "• `/quiz` : Faire un quiz de 5 questions\n"
            "• `/words` : Apprendre 5 mots ou expressions utiles\n"
            "• `/progress` : Voir ton profil et tes erreurs récurrentes\n"
            "• `/credits` : Vérifier ta consommation et ton solde\n"
            "• `/keys` : Mettre à jour ta clé API OpenRouter\n"
            "• `/new` : Démarrer une nouvelle conversation"
        ),
        "new_head": "✨ **Nouvelle conversation lancée !**",
        "new_topic": "📝 **Sujet :** {title}",
        "new_greet": "Ravi de te revoir, **{name}** ! ",
        "new_body": "{greeting}Ton choix d'anglais, ton niveau et tes notes sont toujours enregistrés. Envoie un message ou une note vocale quand tu es prêt.",
        "stop": "Réponse en cours arrêtée. Envoie un message ou une note vocale quand tu veux reprendre.",
        "deflection": "Je suis ton English Coach, ici pour t'aider à pratiquer et progresser en anglais.",
        "snag": "J'ai eu un petit souci pour terminer ma réponse. Peux-tu renvoyer ton message ?",
        "credits_out": (
            "⚠️ **Tes crédits IA sont épuisés**\n\n"
            "Ton solde OpenRouter a besoin d'une petite recharge pour continuer nos séances.\n"
            "→ [Recharger mes crédits sur OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "Ton niveau et ton carnet restent en sécurité. Écris-moi dès que c'est rechargé !"
        ),
        "cb_unauthorized": "Non autorisé.",
        "cb_got_it": "C'est parti !",
        "cb_undelivered": "Je n'ai pas pu lancer cela à l'instant. Écris-le moi directement ici.",
        "heartbeat_short": "un petit instant",
        "heartbeat_long": "écoulé, toujours en cours",
        "btn_uk": "🇬🇧 Anglais britannique",
        "btn_us": "🇺🇸 Anglais américain",
        "btn_test_level": "🎯 Tester mon niveau",
        "btn_practice": "🗣️ Pratique rapide",
        "btn_quiz": "📝 Quiz 5 questions",
        "btn_words": "📚 5 nouveaux mots",
        "btn_progress": "📊 Mes progrès",
    },
    "pt-PT": {
        "welcome_fresh": (
            "👋 **Bem-vindo ao teu English Coach!** 🌟\n\n"
            "Escreve-me ou manda uma nota de voz sempre que quiseres. A prática mantém-se em inglês ao teu nível, e posso explicar gramática ou correções em português europeu sempre que precisares.\n\n"
            "Escolhe inglês britânico ou americano abaixo, ou começa já:"
        ),
        "welcome_back": (
            "👋 Que bom ver-te de volta, **{name}**! 🌟\n\n"
            "Estás configurado em **{dialect_label}** no nível **{level_str}**.\n"
            "Envia uma mensagem ou nota de voz quando quiseres, ou escolhe um atalho abaixo:"
        ),
        "help": (
            "👋 **Como usar o teu English Coach**\n\n"
            "Envia texto ou uma nota de voz sempre que quiseres. A prática decorre em inglês ao teu nível, e as explicações também funcionam em português europeu (`pt-PT`), inglês (`en-US`), espanhol (`es-ES`) ou francês (`fr-FR`).\n\n"
            "**Comandos**\n"
            "• `/level`: Ver ou mudar o teu nível (A1 a C2, ou escreve \"test me\")\n"
            "• `/dialect`: Escolher inglês britânico ou americano\n"
            "• `/practice`: Praticar uma conversa curta\n"
            "• `/quiz`: Fazer um teste de 5 perguntas\n"
            "• `/words`: Aprender 5 palavras ou expressões úteis\n"
            "• `/progress`: Ver o teu perfil e erros frequentes\n"
            "• `/credits`: Ver o teu consumo e saldo restante\n"
            "• `/keys`: Atualizar a tua chave API do OpenRouter\n"
            "• `/new`: Começar uma conversa nova"
        ),
        "new_head": "✨ **Nova conversa iniciada!**",
        "new_topic": "📝 **Tema:** {title}",
        "new_greet": "Que bom ver-te de volta, **{name}**! ",
        "new_body": "{greeting}A tua variedade de inglês, o teu nível e as tuas notas continuam guardados. Manda uma mensagem ou nota de voz quando estiveres pronto.",
        "stop": "Resposta atual parada. Envia uma mensagem ou nota de voz sempre que quiseres continuar.",
        "deflection": "Sou o teu English Coach, aqui para te ajudar a praticar e melhorar o teu inglês.",
        "snag": "Tive um pequeno contratempo ao terminar essa resposta. Podes enviar a mensagem outra vez?",
        "credits_out": (
            "⚠️ **Os teus créditos de IA acabaram**\n\n"
            "O teu saldo no OpenRouter precisa de um carregamento rápido para continuarmos a lição.\n"
            "→ [Carregar créditos no OpenRouter](https://openrouter.ai/settings/credits)\n\n"
            "O teu nível e as tuas notas continuam seguros. Manda mensagem assim que recarregares!"
        ),
        "cb_unauthorized": "Sem permissão.",
        "cb_got_it": "Já vou!",
        "cb_undelivered": "Não consegui iniciar esse pedido agora. Escreve-me diretamente no chat.",
        "heartbeat_short": "só mais um instante",
        "heartbeat_long": "ainda a finalizar",
        "btn_uk": "🇬🇧 Inglês britânico",
        "btn_us": "🇺🇸 Inglês americano",
        "btn_test_level": "🎯 Testar o meu nível",
        "btn_practice": "🗣️ Prática rápida",
        "btn_quiz": "📝 Teste de 5 perguntas",
        "btn_words": "📚 5 palavras novas",
        "btn_progress": "📊 O meu progresso",
    },
}


def t(key: str, lang: str = "") -> str:
    loc = resolve_lang(lang)
    bucket = STRINGS.get(loc) or STRINGS[DEFAULT_LOCALE]
    return bucket.get(key) or STRINGS[DEFAULT_LOCALE].get(key, "")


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
