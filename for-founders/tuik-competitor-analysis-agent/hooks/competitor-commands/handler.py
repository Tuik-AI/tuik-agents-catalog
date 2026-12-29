"""Per-profile gateway command hook for tuik-competitor-analysis-agent.

Replaces /help and /commands with a clean Competitor Analysis guide and blocks internal
framework slash commands from surfacing in end-user chats.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

PROFILE_DIR = Path(__file__).resolve().parents[2]

COMMAND_MENU: tuple[tuple[str, str], ...] = (
    ("new", "Start a fresh conversation"),
    ("brands", "View, add, or switch your active brand (up to 3 slots)"),
    ("competitors", "See or update tracked competitors for your active brand"),
    ("teardown", "Run a pricing, messaging, and website tools breakdown"),
    ("reviews", "Pull customer praise, complaints, and switching reasons"),
    ("marketing", "Inspect LinkedIn and X posts, paid ads, and growth channels"),
    ("swot", "Generate a SWOT battlecard and 2x2 positioning chart"),
    ("reminders", "Manage your scheduled competitor watch briefings (up to 5)"),
    ("credits", "View daily, weekly, or monthly spend and OpenRouter billing (alias: /billing)"),
    ("keys", "View, add, or update your provider API keys"),
)

_LOCALIZED_HELP: dict[str, str] = {
    "en-US": (
        "🎯 *Competitor Analysis Agent Commands*\n\n"
        + "\n".join(f"• /{cmd}: {desc}" for cmd, desc in COMMAND_MENU)
        + "\n\nOr just chat naturally anytime. Share your brand, name a competitor, or ask for a teardown."
    ),
    "es-ES": (
        "🎯 *Comandos del Agente de Análisis de Competencia*\n\n"
        "• /new: Empezar una conversación nueva\n"
        "• /brands: Ver, añadir o cambiar tu marca activa (hasta 3 espacios)\n"
        "• /competitors: Ver o actualizar los competidores de tu marca activa\n"
        "• /teardown: Analizar precios, propuesta de valor y herramientas web\n"
        "• /reviews: Recopilar elogios, quejas y motivos de cambio de clientes\n"
        "• /marketing: Revisar posts de LinkedIn y X, anuncios pagos y canales\n"
        "• /swot: Crear análisis DAFO y gráfico de posicionamiento 2x2\n"
        "• /reminders: Gestionar tus informes programados de competencia (hasta 5)\n"
        "• /credits: Ver gasto diario, semanal o mensual y facturación de OpenRouter (alias: /billing)\n"
        "• /keys: Ver, añadir o actualizar tus claves API de proveedores\n\n"
        "También puedes escribir con naturalidad en cualquier momento. Indica tu marca, un competidor o pide un análisis."
    ),
    "fr-FR": (
        "🎯 *Commandes de l'Agent d'Analyse Concurrentielle*\n\n"
        "• /new : Démarrer une nouvelle conversation\n"
        "• /brands : Voir, ajouter ou changer votre marque active (jusqu'à 3 emplacements)\n"
        "• /competitors : Voir ou mettre à jour les concurrents suivis pour votre marque active\n"
        "• /teardown : Analyser les tarifs, le positionnement et les outils du site\n"
        "• /reviews : Recueillir les avis positifs, critiques et raisons de changement\n"
        "• /marketing : Examiner les posts LinkedIn et X, publicités et canaux d'acquisition\n"
        "• /swot : Générer une analyse SWOT et un graphique de positionnement 2x2\n"
        "• /reminders : Gérer vos briefings programmés de veille concurrentielle (jusqu'à 5)\n"
        "• /credits : Voir vos dépenses quotidiennes, hebdomadaires ou mensuelles et votre facturation OpenRouter (alias : /billing)\n"
        "• /keys : Voir, ajouter ou mettre à jour vos clés API de fournisseurs\n\n"
        "Vous pouvez aussi écrire naturellement à tout moment. Indiquez votre marque, un concurrent ou demandez une analyse."
    ),
    "pt-PT": (
        "🎯 *Comandos do Agente de Análise da Concorrência*\n\n"
        "• /new: Começar uma conversa nova\n"
        "• /brands: Ver, adicionar ou mudar a tua marca ativa (até 3 espaços)\n"
        "• /competitors: Ver ou atualizar os concorrentes acompanhados para a tua marca ativa\n"
        "• /teardown: Analisar preços, proposta de valor e ferramentas do site\n"
        "• /reviews: Recolher elogios, queixas e motivos de mudança de clientes\n"
        "• /marketing: Inspecionar posts no LinkedIn e X, anúncios pagos e canais\n"
        "• /swot: Gerar análise SWOT e gráfico de posicionamento 2x2\n"
        "• /reminders: Gerir os teus resumos programados de vigilância (até 5)\n"
        "• /credits: Ver gastos diários, semanais ou mensais e faturação OpenRouter (alias: /billing)\n"
        "• /keys: Ver, adicionar ou atualizar as tuas chaves API de fornecedores\n\n"
        "Também podes conversar naturalmente a qualquer momento. Partilha a tua marca, indica um concorrente ou pede uma análise."
    ),
}

_LOCALIZED_UNKNOWN: dict[str, str] = {
    "en-US": "That command isn't used here. Send /help to see your Competitor Analysis commands.",
    "es-ES": "Ese comando no se usa aquí. Envía /help para ver tus comandos de Análisis de Competencia.",
    "fr-FR": "Cette commande n'est pas utilisée ici. Envoyez /help pour voir vos commandes d'Analyse Concurrentielle.",
    "pt-PT": "Esse comando não é usado aqui. Envia /help para veres os teus comandos de Análise da Concorrência.",
}

HELP_MESSAGE = _LOCALIZED_HELP["en-US"]

ALLOWED_PASSTHROUGH = {
    *{cmd for cmd, _ in COMMAND_MENU},
    "brand",
    "focus",
    "matrix",
    "billing",
    "keys",
    "key",
    "apikey",
    "apikeys",
    "reset",
    "stop",
    "start",
}


def _resolve_lang() -> str:
    raw = os.environ.get("TUIK_AGENT_LANG", "").strip()
    if not raw:
        env_file = PROFILE_DIR / ".env"
        if env_file.is_file():
            try:
                for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                    s = line.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k, v = s.split("=", 1)
                    if k.strip() == "TUIK_AGENT_LANG":
                        raw = v.strip().strip('"').strip("'")
                        if raw:
                            break
            except OSError:
                pass
    prefix = raw.replace("_", "-").split("-", 1)[0].lower()
    return {"en": "en-US", "es": "es-ES", "fr": "fr-FR", "pt": "pt-PT"}.get(prefix, "en-US")


async def handle(_event_type: str, context: dict[str, Any]) -> dict[str, Any] | None:
    cmd = str(context.get("command") or "").strip().lower()
    lang = _resolve_lang()
    if cmd in {"help", "commands"}:
        return {"decision": "handled", "message": _LOCALIZED_HELP.get(lang, HELP_MESSAGE)}
    if cmd and cmd not in ALLOWED_PASSTHROUGH:
        return {
            "decision": "handled",
            "message": _LOCALIZED_UNKNOWN.get(lang, _LOCALIZED_UNKNOWN["en-US"]),
        }
    return None
