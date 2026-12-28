"""Multilingual Telegram UI copy for Nina (en, es, pt-PT, pt, fr, de, it, nl)."""

from __future__ import annotations

from typing import Any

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
            "• `/milk`: Living breastmilk stash, expiry alerts, and 7-day FIFO PDFs\n"
            "• `/sleep`: Talk through tonight's sleep, naps, or night wakes\n"
            "• `/reminders`: View, pause, or delete up to 5 scheduled reminders\n"
            "• `/credits`: Check your AI usage and balance"
        ),
        "btn_sleep": "🌙 Sleep Help",
        "btn_solids": "🥑 Starting Solids",
        "btn_milk": "🍼 Pumped Milk",
        "btn_log": "📝 Daily Log",
        "btn_blw_pdf": "📄 30-Day BLW PDF",
        "btn_blw_cut": "🍓 Check Food Cut",
        "btn_blw_web": "🌐 Open BLW Web App",
        "btn_milk_add": "➕ Log Milk Bag",
        "btn_milk_pdf": "📄 7-Day FIFO PDF",
        "btn_milk_web": "🌐 Open MilkDrop App",
        "btn_handoff_pdf": "📄 Sitter Handoff PDF",
        "btn_visit_pdf": "🩺 Pediatric Visit PDF",
        "family_title": "💛 **Your Family Notes**",
        "log_title": "📝 **Recent Baby & Family Log**",
        "solids_title": "🥑 **BLW & First Foods Tracker**",
        "milk_title": "🍼 **MilkDrop Living Stash**",
        "rem_title": "⏰ **Your Parenting Reminders",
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
        "heartbeat_short": "working in the background, please wait a moment",
        "heartbeat_long": "elapsed, working in the background, please wait a few minutes",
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
            "• `/milk`: Tu banco de leche, caducidades y PDF FIFO de 7 días\n"
            "• `/sleep`: Hablar de sueño, siestas o despertares nocturnos\n"
            "• `/reminders`: Ver, pausar o borrar hasta 5 recordatorios\n"
            "• `/credits`: Ver tu consumo y saldo"
        ),
        "btn_sleep": "🌙 Sueño",
        "btn_solids": "🥑 BLW y Sólidos",
        "btn_milk": "🍼 Banco de Leche",
        "btn_log": "📝 Diario",
        "btn_blw_pdf": "📄 PDF Plan 30 Días",
        "btn_blw_cut": "🍓 Corte Seguro",
        "btn_blw_web": "🌐 App Web BLW",
        "btn_milk_add": "➕ Añadir Bolsa",
        "btn_milk_pdf": "📄 PDF FIFO 7 Días",
        "btn_milk_web": "🌐 App MilkDrop",
        "btn_handoff_pdf": "📄 PDF Cuidador",
        "btn_visit_pdf": "🩺 PDF Pediatra",
        "family_title": "💛 **Tus Notas Familiares**",
        "log_title": "📝 **Registro Diario Reciente**",
        "solids_title": "🥑 **Seguimiento BLW y Primeros Alimentos**",
        "milk_title": "🍼 **Tu Banco de Leche**",
        "rem_title": "⏰ **Tus Recordatorios",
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
        "heartbeat_short": "trabajando en ello, espera un momento",
        "heartbeat_long": "en curso, dame un par de minutos más",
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
            "• `/milk`: Stock de leite extraído, validades e PDF FIFO de 7 dias\n"
            "• `/sleep`: Falar sobre sono, sestas ou despertares noturnos\n"
            "• `/reminders`: Ver, pausar ou apagar até 5 lembretes\n"
            "• `/credits`: Ver consumo e saldo"
        ),
        "btn_sleep": "🌙 Sono",
        "btn_solids": "🥑 BLW e Sólidos",
        "btn_milk": "🍼 Stock de Leite",
        "btn_log": "📝 Diário",
        "btn_blw_pdf": "📄 PDF Plano 30 Dias",
        "btn_blw_cut": "🍓 Corte Seguro",
        "btn_blw_web": "🌐 App Web BLW",
        "btn_milk_add": "➕ Guardar Saco",
        "btn_milk_pdf": "📄 PDF FIFO 7 Dias",
        "btn_milk_web": "🌐 App MilkDrop",
        "btn_handoff_pdf": "📄 PDF Cuidador",
        "btn_visit_pdf": "🩺 PDF Pediatra",
        "family_title": "💛 **Notas da Tua Família**",
        "log_title": "📝 **Registo Diário Recente**",
        "solids_title": "🥑 **Acompanhamento BLW e Primeiros Alimentos**",
        "milk_title": "🍼 **Stock de Leite Extraído**",
        "rem_title": "⏰ **Os Teus Lembretes",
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
        "heartbeat_short": "a preparar tudo em segundo plano, só mais um instante",
        "heartbeat_long": "a decorrer, só mais um par de minutos",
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
            "• `/milk`: Estoque de leite, validades e PDF FIFO de 7 dias\n"
            "• `/sleep`: Conversar sobre sono, sonecas ou despertares noturnos\n"
            "• `/reminders`: Ver, pausar ou excluir até 5 lembretes\n"
            "• `/credits`: Ver consumo e saldo"
        ),
        "btn_sleep": "🌙 Sono",
        "btn_solids": "🥑 BLW e Sólidos",
        "btn_milk": "🍼 Estoque de Leite",
        "btn_log": "📝 Diário",
        "btn_blw_pdf": "📄 PDF Plano 30 Dias",
        "btn_blw_cut": "🍓 Corte Seguro",
        "btn_blw_web": "🌐 App Web BLW",
        "btn_milk_add": "➕ Registrar Saquinho",
        "btn_milk_pdf": "📄 PDF FIFO 7 Dias",
        "btn_milk_web": "🌐 App MilkDrop",
        "btn_handoff_pdf": "📄 PDF Cuidador",
        "btn_visit_pdf": "🩺 PDF Pediatra",
        "family_title": "💛 **Notas da Sua Família**",
        "log_title": "📝 **Diário Recente do Bebê**",
        "solids_title": "🥑 **Acompanhamento BLW e Primeiros Alimentos**",
        "milk_title": "🍼 **Seu Estoque de Leite**",
        "rem_title": "⏰ **Seus Lembretes",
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
            "• `/milk` : Stock de lait tiré, dates limites et PDF FIFO 7 jours\n"
            "• `/sleep` : Sommeil, siestes et réveils nocturnes\n"
            "• `/reminders` : Gérer jusqu'à 5 rappels\n"
            "• `/credits` : Voir ta consommation"
        ),
        "btn_sleep": "🌙 Sommeil",
        "btn_solids": "🥑 DME & Solides",
        "btn_milk": "🍼 Lait Tiré",
        "btn_log": "📝 Journal",
        "btn_blw_pdf": "📄 PDF Plan 30 Jours",
        "btn_blw_cut": "🍓 Découpe Sûre",
        "btn_blw_web": "🌐 App Web BLW",
        "btn_milk_add": "➕ Ajouter Sachet",
        "btn_milk_pdf": "📄 PDF FIFO 7 Jours",
        "btn_milk_web": "🌐 App MilkDrop",
        "btn_handoff_pdf": "📄 PDF Baby-sitter",
        "btn_visit_pdf": "🩺 PDF Pédiatre",
        "family_title": "💛 **Notes de ta Famille**",
        "log_title": "📝 **Journal Quotidien Récent**",
        "solids_title": "🥑 **Suivi DME & Premiers Aliments**",
        "milk_title": "🍼 **Ton Stock de Lait**",
        "rem_title": "⏰ **Tes Rappels",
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
        "heartbeat_short": "en cours en arrière-plan, un petit instant",
        "heartbeat_long": "écoulé, toujours en cours, encore un petit moment",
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
            "**Schnellbefehle:** `/new`, `/family`, `/log`, `/solids`, `/milk`, `/sleep`, `/reminders`, `/credits`"
        ),
        "btn_sleep": "🌙 Schlaf",
        "btn_solids": "🥑 Beikost & BLW",
        "btn_milk": "🍼 Milchvorrat",
        "btn_log": "📝 Tageslog",
        "btn_blw_pdf": "📄 30-Tage-PDF",
        "btn_blw_cut": "🍓 Schnitt-Check",
        "btn_blw_web": "🌐 BLW Web-App",
        "btn_milk_add": "➕ Beutel loggen",
        "btn_milk_pdf": "📄 7-Tage FIFO PDF",
        "btn_milk_web": "🌐 MilkDrop App",
        "btn_handoff_pdf": "📄 Babysitter-PDF",
        "btn_visit_pdf": "🩺 Kinderarzt-PDF",
        "family_title": "💛 **Deine Familiennotizen**",
        "log_title": "📝 **Aktuelles Tageslog**",
        "solids_title": "🥑 **BLW & Beikost-Tracker**",
        "milk_title": "🍼 **Dein Milchvorrat**",
        "rem_title": "⏰ **Deine Erinnerungen",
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
            "**Comandi rapidi:** `/new`, `/family`, `/log`, `/solids`, `/milk`, `/sleep`, `/reminders`, `/credits`"
        ),
        "btn_sleep": "🌙 Sonno",
        "btn_solids": "🥑 Svezzamento BLW",
        "btn_milk": "🍼 Scorta Latte",
        "btn_log": "📝 Diario",
        "btn_blw_pdf": "📄 PDF 30 Giorni",
        "btn_blw_cut": "🍓 Taglio Sicuro",
        "btn_blw_web": "🌐 App Web BLW",
        "btn_milk_add": "➕ Aggiungi Sacca",
        "btn_milk_pdf": "📄 PDF FIFO 7 Giorni",
        "btn_milk_web": "🌐 App MilkDrop",
        "btn_handoff_pdf": "📄 PDF Babysitter",
        "btn_visit_pdf": "🩺 PDF Pediatra",
        "family_title": "💛 **Note di Famiglia**",
        "log_title": "📝 **Diario Recente**",
        "solids_title": "🥑 **Tracker BLW e Primi Cibi**",
        "milk_title": "🍼 **Scorta di Latte Tirato**",
        "rem_title": "⏰ **I Tuoi Promemoria",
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
            "**Snelle commando's:** `/new`, `/family`, `/log`, `/solids`, `/milk`, `/sleep`, `/reminders`, `/credits`"
        ),
        "btn_sleep": "🌙 Slapen",
        "btn_solids": "🥑 Rapley & Hapjes",
        "btn_milk": "🍼 Melkvoorraad",
        "btn_log": "📝 Dagboek",
        "btn_blw_pdf": "📄 30-Dagen PDF",
        "btn_blw_cut": "🍓 Veilig Snijden",
        "btn_blw_web": "🌐 BLW Web-App",
        "btn_milk_add": "➕ Zakje Loggen",
        "btn_milk_pdf": "📄 7-Dagen FIFO PDF",
        "btn_milk_web": "🌐 MilkDrop App",
        "btn_handoff_pdf": "📄 Oppasblad PDF",
        "btn_visit_pdf": "🩺 Artsbezoek PDF",
        "family_title": "💛 **Jouw Gezinsnotities**",
        "log_title": "📝 **Recent Dagboek**",
        "solids_title": "🥑 **BLW & Eerste Hapjes Tracker**",
        "milk_title": "🍼 **Jouw Melkvoorraad**",
        "rem_title": "⏰ **Jouw Herinneringen",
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
