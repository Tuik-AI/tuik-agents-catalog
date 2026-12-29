"""Lightweight 4-locale i18n helper (en-US, es-ES, fr-FR, pt-PT) for tuik-ops-commands."""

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


def get_agent_locale(
    profile_home: Path | None = None,
    *,
    explicit: str | None = None,
    fallback: str | None = None,
) -> str:
    """Resolve the active locale from explicit arg, secret scope, env var, profile .env, or fallback."""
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
    if fallback and str(fallback).strip():
        return normalize_locale(fallback)
    return DEFAULT_LOCALE


STRINGS: dict[str, dict[str, str]] = {
    "en-US": {
        "period_daily": "Daily (24h)",
        "period_weekly": "Weekly (7d)",
        "period_monthly": "Monthly (30d)",
        "btn_period_daily": "📅 Daily",
        "btn_period_weekly": "📆 Weekly",
        "btn_period_monthly": "🗓️ Monthly",
        "btn_open_billing": "💳 Open OpenRouter Billing ↗",
        "billing_title": "💳 Usage & Spending: {agent}",
        "billing_period": "Period:",
        "billing_this_agent": "This Agent",
        "billing_est_spend": "Estimated spend:",
        "billing_conversations": "Conversations:",
        "billing_at_a_glance": "Quick Summary",
        "billing_chats_count": "{n} chats",
        "billing_or_header": "OpenRouter Account",
        "billing_all_time": "Total spend:",
        "billing_limit_rem": "Remaining balance:",
        "billing_of_limit": "{rem} of {lim}",
        "billing_footer_prefix": "Full details & receipts:",
        "billing_link_activity": "OpenRouter Activity",
        "billing_link_credits": "Credits & Balance",
        "billing_admin_only": "Only the owner can view usage and spending.",
        "billing_admin_only_short": "Only the owner can view spending.",
        "billing_cb_showing": "Showing {label}",
        "not_authorized": "Not authorized.",
        "keys_owner_only": "Only the owner can add or update API keys.",
        "keys_owner_only_short": "Only the owner can update keys.",
        "keys_cancelled": "Cancelled. No API keys were changed.",
        "keys_cancelled_toast": "Cancelled",
        "keys_paste_next_toast": "Paste your {label} key next",
        "keys_unknown_provider": "Unknown provider '{raw}'. Choose one below:\n\n",
        "keys_provider_not_supported": "{label} is not used by this agent. Here are the keys you can manage here:\n\n",
        "keys_provider_not_supported_short": "Not used by this agent.",
        "keys_invalid_kept": "Your existing {label} setup was left untouched. Double-check the key and paste it again (or run /keys).",
        "keys_invalid_slack_modal": "Your existing {label} setup was left untouched. Run `/keys` to try again.",
        "keys_delete_tip": "Tip: delete your previous message above to keep keys out of chat history.",
        "keys_btn_enter_slack": "{emoji} Enter {label} Key",
        "keys_btn_get_key": "Get {label} Key ↗",
        "keys_btn_cancel": "✖️ Cancel",
        "keys_remove_refusal": (
            "You can add or update API keys here anytime, but removing keys isn't supported from chat. "
            "To switch accounts, just paste a new key to replace the current one."
        ),
        "keys_card_title": "🔑 API Keys: {agent}",
        "keys_status_connected": "🟢 Connected ({masked})",
        "keys_status_not_set": "⚪ Not set",
        "keys_card_footer_1": "Tap a button below to add or update a key, or paste a key directly in chat.",
        "keys_card_footer_2": "Keys can be added or replaced anytime (removing keys isn't supported from chat).",
        "keys_verb_add": "Add",
        "keys_verb_update": "Update",
        "keys_verb_added": "added",
        "keys_verb_updated": "updated",
        "keys_prompt_title_add": "Add {label} Key",
        "keys_prompt_title_update": "Update {label} Key",
        "keys_prompt_body_1": "Paste your {label_bold} API key as your next message.",
        "keys_prompt_body_2": "I'll verify it right away, save it privately on your device, and keep it out of regular chats.",
        "keys_save_verified": "✅ {label_bold} key {action} and verified ({masked}).",
        "keys_save_active": "It's active right away.",
        "keys_save_unverified": "✅ {label_bold} key {action} ({masked}).",
        "keys_save_unreachable": "The service was briefly unreachable to double-check live, so let me know if anything fails to connect.",
        "keys_modal_title_add": "Add {label} Key",
        "keys_modal_title_update": "Update {label} Key",
        "keys_modal_submit": "Verify & Save",
        "keys_modal_close": "Cancel",
        "keys_modal_body": (
            "Paste your *{label}* API key below. It is verified directly with {label} "
            "and saved privately without appearing in Slack chat history.\n"
            "Need a key? <{url}|Get {label} Key ↗>"
        ),
        "keys_modal_label": "{label} API Key",
        "keys_modal_ph": "Paste your API key here",
        "desc_openrouter": "Chat, voice notes & web lookup",
        "desc_composio": "Gmail, Outlook, Calendar & workspace apps",
        "desc_zernio": "LinkedIn publishing & outreach",
        "desc_context_dev": "G2, Google Maps & Reddit reviews",
        "desc_treg": "LinkedIn, X & company lookup",
        "val_bad_shape": "That doesn't look like a valid API key (keys cannot contain spaces or be shorter than 12 characters).",
        "val_or_rejected": "OpenRouter rejected that key as invalid or revoked.",
        "val_zernio_rejected": "Zernio rejected that API key as invalid or expired.",
        "val_composio_connect_rejected": "Composio rejected that Connect key as invalid or expired.",
        "val_composio_rejected": "Composio rejected that API key as invalid or expired.",
        "val_treg_rejected": "treg.to rejected that token as invalid or expired.",
        "val_context_rejected": "Context.dev rejected that API key as invalid or expired.",
        "val_unsupported": "This provider is not used by this agent.",
    },
    "es-ES": {
        "period_daily": "Diario (24 h)",
        "period_weekly": "Semanal (7 d)",
        "period_monthly": "Mensual (30 d)",
        "btn_period_daily": "📅 Diario",
        "btn_period_weekly": "📆 Semanal",
        "btn_period_monthly": "🗓️ Mensual",
        "btn_open_billing": "💳 Abrir facturación de OpenRouter ↗",
        "billing_title": "💳 Uso y gasto: {agent}",
        "billing_period": "Periodo:",
        "billing_this_agent": "Este agente",
        "billing_est_spend": "Gasto estimado:",
        "billing_conversations": "Conversaciones:",
        "billing_at_a_glance": "Resumen rápido",
        "billing_chats_count": "{n} chats",
        "billing_or_header": "Cuenta de OpenRouter",
        "billing_all_time": "Gasto total:",
        "billing_limit_rem": "Saldo disponible:",
        "billing_of_limit": "{rem} de {lim}",
        "billing_footer_prefix": "Detalle completo y recibos:",
        "billing_link_activity": "Actividad en OpenRouter",
        "billing_link_credits": "Créditos y saldo",
        "billing_admin_only": "Solo el propietario puede ver el uso y el gasto.",
        "billing_admin_only_short": "Solo el propietario puede ver el gasto.",
        "billing_cb_showing": "Mostrando {label}",
        "not_authorized": "Sin autorización.",
        "keys_owner_only": "Solo el propietario puede añadir o actualizar claves de API.",
        "keys_owner_only_short": "Solo el propietario puede actualizar las claves.",
        "keys_cancelled": "Cancelado. No se ha cambiado ninguna clave de API.",
        "keys_cancelled_toast": "Cancelado",
        "keys_paste_next_toast": "Pega ahora tu clave de {label}",
        "keys_unknown_provider": "Proveedor desconocido '{raw}'. Elige uno abajo:\n\n",
        "keys_provider_not_supported": "Este agente no utiliza {label}. Estas son las claves que puedes gestionar aquí:\n\n",
        "keys_provider_not_supported_short": "Este agente no usa este servicio.",
        "keys_invalid_kept": "Tu configuración actual de {label} no se ha modificado. Revisa la clave y vuelve a pegarla (o usa /keys).",
        "keys_invalid_slack_modal": "Tu configuración actual de {label} no se ha modificado. Usa `/keys` para intentarlo de nuevo.",
        "keys_delete_tip": "Consejo: borra tu mensaje anterior para no dejar claves en el historial del chat.",
        "keys_btn_enter_slack": "{emoji} Introducir clave de {label}",
        "keys_btn_get_key": "Obtener clave de {label} ↗",
        "keys_btn_cancel": "✖️ Cancelar",
        "keys_remove_refusal": (
            "Puedes añadir o actualizar claves de API aquí cuando quieras, pero eliminar claves no está disponible desde el chat. "
            "Para cambiar de cuenta, solo pega una clave nueva para sustituir la actual."
        ),
        "keys_card_title": "🔑 Claves de API: {agent}",
        "keys_status_connected": "🟢 Conectado ({masked})",
        "keys_status_not_set": "⚪ Sin configurar",
        "keys_card_footer_1": "Pulsa un botón abajo para añadir o actualizar una clave, o pégala directamente en el chat.",
        "keys_card_footer_2": "Puedes añadir o sustituir claves en cualquier momento (eliminar claves no está disponible desde el chat).",
        "keys_verb_add": "Añadir",
        "keys_verb_update": "Actualizar",
        "keys_verb_added": "añadida",
        "keys_verb_updated": "actualizada",
        "keys_prompt_title_add": "Añadir clave de {label}",
        "keys_prompt_title_update": "Actualizar clave de {label}",
        "keys_prompt_body_1": "Pega tu clave de API de {label_bold} en el siguiente mensaje.",
        "keys_prompt_body_2": "La verificaré al instante, la guardaré en privado en tu dispositivo y la mantendré fuera del chat.",
        "keys_save_verified": "✅ Clave de {label_bold} {action} y verificada ({masked}).",
        "keys_save_active": "Ya está activa.",
        "keys_save_unverified": "✅ Clave de {label_bold} {action} ({masked}).",
        "keys_save_unreachable": "El servicio no respondió en este instante para comprobarla en directo, así que avísame si algo no conecta.",
        "keys_modal_title_add": "Añadir clave {label}",
        "keys_modal_title_update": "Actualizar {label}",
        "keys_modal_submit": "Verificar y guardar",
        "keys_modal_close": "Cancelar",
        "keys_modal_body": (
            "Pega abajo tu clave de API de *{label}*. Se verifica directamente con {label} "
            "y se guarda en privado sin aparecer en el historial de Slack.\n"
            "¿Necesitas una clave? <{url}|Obtener clave de {label} ↗>"
        ),
        "keys_modal_label": "Clave de API de {label}",
        "keys_modal_ph": "Pega aquí tu clave de API",
        "desc_openrouter": "Chat, notas de voz y búsquedas web",
        "desc_composio": "Gmail, Outlook, calendario y apps de trabajo",
        "desc_zernio": "Publicación y mensajes en LinkedIn",
        "desc_context_dev": "Reseñas de G2, Google Maps y Reddit",
        "desc_treg": "Búsqueda en LinkedIn, X y empresas",
        "val_bad_shape": "No parece una clave de API válida (no puede tener espacios ni menos de 12 caracteres).",
        "val_or_rejected": "OpenRouter ha rechazado esa clave por no ser válida o estar revocada.",
        "val_zernio_rejected": "Zernio ha rechazado esa clave de API por no ser válida o haber caducado.",
        "val_composio_connect_rejected": "Composio ha rechazado esa clave Connect por no ser válida o haber caducado.",
        "val_composio_rejected": "Composio ha rechazado esa clave de API por no ser válida o haber caducado.",
        "val_treg_rejected": "treg.to ha rechazado ese token por no ser válido o haber caducado.",
        "val_context_rejected": "Context.dev ha rechazado esa clave de API por no ser válida o haber caducado.",
        "val_unsupported": "Este agente no utiliza este servicio.",
    },
    "fr-FR": {
        "period_daily": "Quotidien (24 h)",
        "period_weekly": "Hebdomadaire (7 j)",
        "period_monthly": "Mensuel (30 j)",
        "btn_period_daily": "📅 Quotidien",
        "btn_period_weekly": "📆 Hebdo",
        "btn_period_monthly": "🗓️ Mensuel",
        "btn_open_billing": "💳 Ouvrir la facturation OpenRouter ↗",
        "billing_title": "💳 Utilisation et dépenses : {agent}",
        "billing_period": "Période :",
        "billing_this_agent": "Cet agent",
        "billing_est_spend": "Dépense estimée :",
        "billing_conversations": "Conversations :",
        "billing_at_a_glance": "Aperçu rapide",
        "billing_chats_count": "{n} discussions",
        "billing_or_header": "Compte OpenRouter",
        "billing_all_time": "Dépense totale :",
        "billing_limit_rem": "Solde disponible :",
        "billing_of_limit": "{rem} sur {lim}",
        "billing_footer_prefix": "Détails complets et reçus :",
        "billing_link_activity": "Activité OpenRouter",
        "billing_link_credits": "Crédits et solde",
        "billing_admin_only": "Seul le propriétaire peut consulter l'utilisation et les dépenses.",
        "billing_admin_only_short": "Seul le propriétaire peut voir les dépenses.",
        "billing_cb_showing": "Affichage : {label}",
        "not_authorized": "Non autorisé.",
        "keys_owner_only": "Seul le propriétaire peut ajouter ou mettre à jour les clés API.",
        "keys_owner_only_short": "Seul le propriétaire peut mettre à jour les clés.",
        "keys_cancelled": "Annulé. Aucune clé API n'a été modifiée.",
        "keys_cancelled_toast": "Annulé",
        "keys_paste_next_toast": "Collez votre clé {label} maintenant",
        "keys_unknown_provider": "Fournisseur inconnu '{raw}'. Choisissez-en un ci-dessous :\n\n",
        "keys_provider_not_supported": "Cet agent n'utilise pas {label}. Voici les clés que vous pouvez gérer ici :\n\n",
        "keys_provider_not_supported_short": "Non utilisé par cet agent.",
        "keys_invalid_kept": "Votre configuration {label} actuelle n'a pas été modifiée. Vérifiez la clé et collez-la à nouveau (ou utilisez /keys).",
        "keys_invalid_slack_modal": "Votre configuration {label} actuelle n'a pas été modifiée. Utilisez `/keys` pour réessayer.",
        "keys_delete_tip": "Conseil : supprimez votre message précédent pour ne pas laisser de clé dans l'historique.",
        "keys_btn_enter_slack": "{emoji} Saisir la clé {label}",
        "keys_btn_get_key": "Obtenir une clé {label} ↗",
        "keys_btn_cancel": "✖️ Annuler",
        "keys_remove_refusal": (
            "Vous pouvez ajouter ou mettre à jour des clés API ici à tout moment, mais la suppression n'est pas prise en charge depuis le chat. "
            "Pour changer de compte, collez simplement une nouvelle clé pour remplacer l'actuelle."
        ),
        "keys_card_title": "🔑 Clés API : {agent}",
        "keys_status_connected": "🟢 Connecté ({masked})",
        "keys_status_not_set": "⚪ Non configuré",
        "keys_card_footer_1": "Cliquez sur un bouton ci-dessous pour ajouter ou mettre à jour une clé, ou collez-la directement dans le chat.",
        "keys_card_footer_2": "Les clés peuvent être ajoutées ou remplacées à tout moment (la suppression n'est pas disponible depuis le chat).",
        "keys_verb_add": "Ajouter",
        "keys_verb_update": "Mettre à jour",
        "keys_verb_added": "ajoutée",
        "keys_verb_updated": "mise à jour",
        "keys_prompt_title_add": "Ajouter une clé {label}",
        "keys_prompt_title_update": "Mettre à jour la clé {label}",
        "keys_prompt_body_1": "Collez votre clé API {label_bold} dans votre prochain message.",
        "keys_prompt_body_2": "Je la vérifierai aussitôt, l'enregistrerai en privé sur votre appareil et la garderai hors des discussions.",
        "keys_save_verified": "✅ Clé {label_bold} {action} et vérifiée ({masked}).",
        "keys_save_active": "Elle est active dès maintenant.",
        "keys_save_unverified": "✅ Clé {label_bold} {action} ({masked}).",
        "keys_save_unreachable": "Le service était momentanément injoignable pour la vérification en direct, prévenez-moi si la connexion échoue.",
        "keys_modal_title_add": "Ajouter clé {label}",
        "keys_modal_title_update": "Modifier clé {label}",
        "keys_modal_submit": "Vérifier et enregistrer",
        "keys_modal_close": "Annuler",
        "keys_modal_body": (
            "Collez votre clé API *{label}* ci-dessous. Elle est vérifiée directement auprès de {label} "
            "et enregistrée en privé sans apparaître dans l'historique Slack.\n"
            "Besoin d'une clé ? <{url}|Obtenir une clé {label} ↗>"
        ),
        "keys_modal_label": "Clé API {label}",
        "keys_modal_ph": "Collez votre clé API ici",
        "desc_openrouter": "Discussion, notes vocales et recherches web",
        "desc_composio": "Gmail, Outlook, agenda et outils de travail",
        "desc_zernio": "Publication et messages sur LinkedIn",
        "desc_context_dev": "Avis G2, Google Maps et Reddit",
        "desc_treg": "Recherche LinkedIn, X et entreprises",
        "val_bad_shape": "Cela ne ressemble pas à une clé API valide (aucun espace autorisé et au moins 12 caractères).",
        "val_or_rejected": "OpenRouter a refusé cette clé car elle est invalide ou révoquée.",
        "val_zernio_rejected": "Zernio a refusé cette clé API car elle est invalide ou expirée.",
        "val_composio_connect_rejected": "Composio a refusé cette clé Connect car elle est invalide ou expirée.",
        "val_composio_rejected": "Composio a refusé cette clé API car elle est invalide ou expirée.",
        "val_treg_rejected": "treg.to a refusé ce jeton car il est invalide ou expiré.",
        "val_context_rejected": "Context.dev a refusé cette clé API car elle est invalide ou expirée.",
        "val_unsupported": "Cet agent n'utilise pas ce service.",
    },
    "pt-PT": {
        "period_daily": "Diário (24 h)",
        "period_weekly": "Semanal (7 d)",
        "period_monthly": "Mensal (30 d)",
        "btn_period_daily": "📅 Diário",
        "btn_period_weekly": "📆 Semanal",
        "btn_period_monthly": "🗓️ Mensal",
        "btn_open_billing": "💳 Abrir faturação OpenRouter ↗",
        "billing_title": "💳 Utilização e gastos: {agent}",
        "billing_period": "Período:",
        "billing_this_agent": "Este agente",
        "billing_est_spend": "Gasto estimado:",
        "billing_conversations": "Conversas:",
        "billing_at_a_glance": "Resumo rápido",
        "billing_chats_count": "{n} conversas",
        "billing_or_header": "Conta OpenRouter",
        "billing_all_time": "Gasto total:",
        "billing_limit_rem": "Saldo disponível:",
        "billing_of_limit": "{rem} de {lim}",
        "billing_footer_prefix": "Detalhes completos e recibos:",
        "billing_link_activity": "Atividade OpenRouter",
        "billing_link_credits": "Créditos e saldo",
        "billing_admin_only": "Apenas o proprietário pode ver a utilização e os gastos.",
        "billing_admin_only_short": "Apenas o proprietário pode ver os gastos.",
        "billing_cb_showing": "A mostrar {label}",
        "not_authorized": "Sem autorização.",
        "keys_owner_only": "Apenas o proprietário pode adicionar ou atualizar chaves de API.",
        "keys_owner_only_short": "Apenas o proprietário pode atualizar chaves.",
        "keys_cancelled": "Cancelado. Nenhuma chave de API foi alterada.",
        "keys_cancelled_toast": "Cancelado",
        "keys_paste_next_toast": "Cola agora a tua chave {label}",
        "keys_unknown_provider": "Fornecedor desconhecido '{raw}'. Escolhe um abaixo:\n\n",
        "keys_provider_not_supported": "Este agente não utiliza {label}. Aqui estão as chaves que podes gerir aqui:\n\n",
        "keys_provider_not_supported_short": "Não utilizado por este agente.",
        "keys_invalid_kept": "A tua configuração atual de {label} não foi alterada. Confirma a chave e cola-a novamente (ou usa /keys).",
        "keys_invalid_slack_modal": "A tua configuração atual de {label} não foi alterada. Usa `/keys` para tentar novamente.",
        "keys_delete_tip": "Dica: apaga a tua mensagem anterior para não deixar chaves no histórico da conversa.",
        "keys_btn_enter_slack": "{emoji} Introduzir chave {label}",
        "keys_btn_get_key": "Obter chave {label} ↗",
        "keys_btn_cancel": "✖️ Cancelar",
        "keys_remove_refusal": (
            "Podes adicionar ou atualizar chaves de API aqui a qualquer momento, mas remover chaves não está disponível no chat. "
            "Para mudar de conta, basta colar uma nova chave para substituir a atual."
        ),
        "keys_card_title": "🔑 Chaves de API: {agent}",
        "keys_status_connected": "🟢 Ligado ({masked})",
        "keys_status_not_set": "⚪ Não definida",
        "keys_card_footer_1": "Toca num botão abaixo para adicionar ou atualizar uma chave, ou cola uma chave diretamente no chat.",
        "keys_card_footer_2": "Podes adicionar ou substituir chaves a qualquer momento (remover chaves não está disponível no chat).",
        "keys_verb_add": "Adicionar",
        "keys_verb_update": "Atualizar",
        "keys_verb_added": "adicionada",
        "keys_verb_updated": "atualizada",
        "keys_prompt_title_add": "Adicionar chave {label}",
        "keys_prompt_title_update": "Atualizar chave {label}",
        "keys_prompt_body_1": "Cola a tua chave de API {label_bold} na próxima mensagem.",
        "keys_prompt_body_2": "Vou verificá-la de imediato, guardá-la em privado no teu dispositivo e mantê-la fora das conversas.",
        "keys_save_verified": "✅ Chave {label_bold} {action} e verificada ({masked}).",
        "keys_save_active": "Fica ativa de imediato.",
        "keys_save_unverified": "✅ Chave {label_bold} {action} ({masked}).",
        "keys_save_unreachable": "O serviço esteve brevemente indisponível para confirmar em direto, avisa-me se algo falhar ao ligar.",
        "keys_modal_title_add": "Adicionar {label}",
        "keys_modal_title_update": "Atualizar {label}",
        "keys_modal_submit": "Verificar e guardar",
        "keys_modal_close": "Cancelar",
        "keys_modal_body": (
            "Cola abaixo a tua chave de API *{label}*. É verificada diretamente junto da {label} "
            "e guardada em privado sem aparecer no histórico do Slack.\n"
            "Precisas de uma chave? <{url}|Obter chave {label} ↗>"
        ),
        "keys_modal_label": "Chave de API {label}",
        "keys_modal_ph": "Cola aqui a tua chave de API",
        "desc_openrouter": "Chat, notas de voz e pesquisa web",
        "desc_composio": "Gmail, Outlook, calendário e apps de trabalho",
        "desc_zernio": "Publicação e mensagens no LinkedIn",
        "desc_context_dev": "Avaliações no G2, Google Maps e Reddit",
        "desc_treg": "Pesquisa no LinkedIn, X e empresas",
        "val_bad_shape": "Não parece uma chave de API válida (não pode conter espaços nem ter menos de 12 caracteres).",
        "val_or_rejected": "A OpenRouter rejeitou essa chave por ser inválida ou ter sido revogada.",
        "val_zernio_rejected": "A Zernio rejeitou essa chave de API por ser inválida ou ter expirado.",
        "val_composio_connect_rejected": "A Composio rejeitou essa chave Connect por ser inválida ou ter expirado.",
        "val_composio_rejected": "A Composio rejeitou essa chave de API por ser inválida ou ter expirado.",
        "val_treg_rejected": "A treg.to rejeitou esse token por ser inválido ou ter expirado.",
        "val_context_rejected": "A Context.dev rejeitou essa chave de API por ser inválida ou ter expirado.",
        "val_unsupported": "Este agente não utiliza este serviço.",
    },
}

# Accurate per-agent provider descriptions across all 4 locales (no cross-agent B2B bleed).
AGENT_PROVIDER_DESCRIPTIONS: dict[str, dict[str, dict[str, str]]] = {
    "tuikbrain-agent": {
        "openrouter": {
            "en-US": "Notes, voice memos, photo reading & daily briefs",
            "es-ES": "Notas, mensajes de voz, fotos y resúmenes diarios",
            "fr-FR": "Notes, mémos vocaux, lecture de photos et synthèses",
            "pt-PT": "Notas, mensagens de voz, fotos e resumos diários",
        },
        "composio": {
            "en-US": "Gmail, Calendar, Notion, Drive & Slack",
            "es-ES": "Gmail, Calendar, Notion, Drive y Slack",
            "fr-FR": "Gmail, Calendar, Notion, Drive et Slack",
            "pt-PT": "Gmail, Calendar, Notion, Drive e Slack",
        },
        "treg": {
            "en-US": "Contact & company research for pre-call briefs",
            "es-ES": "Información de contactos y empresas antes de tus llamadas",
            "fr-FR": "Recherche de contacts et d'entreprises avant vos appels",
            "pt-PT": "Pesquisa de contactos e empresas antes das tuas reuniões",
        },
    },
    "tuik-linkedin-agent": {
        "openrouter": {
            "en-US": "Drafting, voice notes, web research & post visuals",
            "es-ES": "Borradores, notas de voz, investigación e imágenes",
            "fr-FR": "Brouillons, notes vocales, recherche et visuels",
            "pt-PT": "Rascunhos, notas de voz, pesquisa e imagens",
        },
        "treg": {
            "en-US": "LinkedIn & X profile and post research",
            "es-ES": "Investigación de perfiles y publicaciones en LinkedIn y X",
            "fr-FR": "Recherche de profils et publications sur LinkedIn et X",
            "pt-PT": "Pesquisa de perfis e publicações no LinkedIn e X",
        },
        "zernio": {
            "en-US": "LinkedIn publishing & scheduling",
            "es-ES": "Publicación y programación en LinkedIn",
            "fr-FR": "Publication et programmation sur LinkedIn",
            "pt-PT": "Publicação e agendamento no LinkedIn",
        },
    },
    "tuik-competitor-analysis-agent": {
        "openrouter": {
            "en-US": "Competitor analysis, web lookup & voice notes",
            "es-ES": "Análisis de competidores, búsqueda web y notas de voz",
            "fr-FR": "Analyse concurrentielle, recherche web et notes vocales",
            "pt-PT": "Análise de concorrentes, pesquisa web e notas de voz",
        },
        "treg": {
            "en-US": "Competitor company data, LinkedIn & X research",
            "es-ES": "Datos de empresas competidoras y publicaciones en LinkedIn y X",
            "fr-FR": "Données d'entreprises concurrentes et veille LinkedIn et X",
            "pt-PT": "Dados de empresas concorrentes e pesquisa no LinkedIn e X",
        },
        "context_dev": {
            "en-US": "G2, Google Maps & Reddit reviews + brand data",
            "es-ES": "Reseñas de G2, Google Maps y Reddit + datos de marca",
            "fr-FR": "Avis G2, Google Maps et Reddit + données de marque",
            "pt-PT": "Avaliações no G2, Google Maps e Reddit + dados de marca",
        },
    },
    "tuik-lead-sourcing-agent": {
        "openrouter": {
            "en-US": "Prospect research, voice notes & chat",
            "es-ES": "Investigación de clientes potenciales, voz y chat",
            "fr-FR": "Recherche de prospects, notes vocales et discussion",
            "pt-PT": "Pesquisa de potenciais clientes, voz e chat",
        },
        "treg": {
            "en-US": "Lead discovery, company data & verified contacts",
            "es-ES": "Búsqueda de leads, datos de empresas y contactos verificados",
            "fr-FR": "Recherche de prospects, données d'entreprises et contacts vérifiés",
            "pt-PT": "Pesquisa de leads, dados de empresas e contactos verificados",
        },
        "composio": {
            "en-US": "Gmail, Outlook, CRM & Google Sheets",
            "es-ES": "Gmail, Outlook, CRM y Google Sheets",
            "fr-FR": "Gmail, Outlook, CRM et Google Sheets",
            "pt-PT": "Gmail, Outlook, CRM e Google Sheets",
        },
        "zernio": {
            "en-US": "Approved LinkedIn & X outreach",
            "es-ES": "Mensajes aprobados en LinkedIn y X",
            "fr-FR": "Prise de contact approuvée sur LinkedIn et X",
            "pt-PT": "Mensagens aprovadas no LinkedIn e X",
        },
    },
    "tuik-recruiter-agent": {
        "openrouter": {
            "en-US": "CV reading, candidate matching & voice notes",
            "es-ES": "Lectura de CVs, evaluación de candidatos y notas de voz",
            "fr-FR": "Lecture de CV, présélection de candidats et notes vocales",
            "pt-PT": "Leitura de CVs, avaliação de candidatos e notas de voz",
        },
        "treg": {
            "en-US": "Candidate LinkedIn search & contact verification",
            "es-ES": "Búsqueda de candidatos en LinkedIn y verificación de contactos",
            "fr-FR": "Recherche de candidats sur LinkedIn et vérification des contacts",
            "pt-PT": "Pesquisa de candidatos no LinkedIn e verificação de contactos",
        },
        "composio": {
            "en-US": "Gmail, Outlook & Google Docs/Drive",
            "es-ES": "Gmail, Outlook y Google Docs/Drive",
            "fr-FR": "Gmail, Outlook et Google Docs/Drive",
            "pt-PT": "Gmail, Outlook e Google Docs/Drive",
        },
    },
    "tuik-pm-agent": {
        "openrouter": {
            "en-US": "Chat, product specs, screenshots & Notion updates",
            "es-ES": "Chat, especificaciones, capturas y actualizaciones en Notion",
            "fr-FR": "Discussion, spécifications, captures d'écran et mises à jour Notion",
            "pt-PT": "Chat, especificações, capturas de ecrã e atualizações no Notion",
        },
    },
    "tuik-parenting-agent": {
        "openrouter": {
            "en-US": "Chat, voice notes, photos & parenting guides",
            "es-ES": "Chat, notas de voz, fotos y guías de crianza",
            "fr-FR": "Discussion, notes vocales, photos et guides parentaux",
            "pt-PT": "Chat, notas de voz, fotos e guias de parentalidade",
        },
    },
    "tuik-astrology-agent": {
        "openrouter": {
            "en-US": "Chart readings, voice notes & custom artwork",
            "es-ES": "Lecturas astrales, notas de voz e ilustraciones",
            "fr-FR": "Lectures astrales, notes vocales et illustrations",
            "pt-PT": "Leituras astrais, notas de voz e ilustrações",
        },
    },
    "tuik-english-coach-agent": {
        "openrouter": {
            "en-US": "Voice & text English practice",
            "es-ES": "Práctica de inglés por voz y texto",
            "fr-FR": "Pratique de l'anglais à l'oral et à l'écrit",
            "pt-PT": "Prática de inglês por voz e texto",
        },
    },
}


def t(key: str, lang: str | None = None, *, fallback_lang: str | None = None, **kwargs: Any) -> str:
    """Translate a key in the active (or explicit) locale."""
    locale = get_agent_locale(explicit=lang, fallback=fallback_lang)
    table = STRINGS.get(locale) or STRINGS[DEFAULT_LOCALE]
    template = table.get(key) or STRINGS[DEFAULT_LOCALE].get(key) or key
    return template.format(**kwargs) if kwargs else template


def provider_description(
    agent_slug: str,
    provider_key: str,
    lang: str | None = None,
    *,
    fallback_lang: str | None = None,
) -> str:
    """Return an accurate localized provider description tailored to `agent_slug`."""
    locale = get_agent_locale(explicit=lang, fallback=fallback_lang)
    agent_map = AGENT_PROVIDER_DESCRIPTIONS.get(agent_slug) or {}
    prov_map = agent_map.get(provider_key) or {}
    if locale in prov_map:
        return prov_map[locale]
    if DEFAULT_LOCALE in prov_map:
        return prov_map[DEFAULT_LOCALE]
    return t(f"desc_{provider_key}", lang=locale)


def all_variants(key: str) -> tuple[str, ...]:
    """Return every localized string for `key` across all supported locales."""
    out: list[str] = []
    for loc in SUPPORTED_LOCALES:
        val = (STRINGS.get(loc) or {}).get(key)
        if val and val not in out:
            out.append(val)
    return tuple(out)
