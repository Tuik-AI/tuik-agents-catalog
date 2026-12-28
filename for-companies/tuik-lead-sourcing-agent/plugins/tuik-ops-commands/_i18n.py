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


def get_agent_locale(profile_home: Path | None = None, *, explicit: str | None = None) -> str:
    """Resolve the active locale from explicit arg, secret scope, env var, or profile .env."""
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
        "period_daily": "Daily (24h)",
        "period_weekly": "Weekly (7d)",
        "period_monthly": "Monthly (30d)",
        "btn_period_daily": "📅 Daily",
        "btn_period_weekly": "📆 Weekly",
        "btn_period_monthly": "🗓️ Monthly",
        "btn_open_billing": "💳 Open OpenRouter Billing ↗",
        "billing_title": "Billing & Usage: {agent}",
        "billing_period": "Period:",
        "billing_this_agent": "This Agent (Tracked)",
        "billing_est_spend": "Estimated spend:",
        "billing_conversations": "Conversations:",
        "billing_model_calls": "Model calls:",
        "billing_tokens": "Tokens:",
        "billing_tokens_in": "in",
        "billing_tokens_out": "out",
        "billing_tokens_cached": " ({count} cached)",
        "billing_at_a_glance": "At a Glance (This Agent)",
        "billing_chats_count": "{n} chats",
        "billing_or_header": "OpenRouter Account / Key (Official)",
        "billing_all_time": "All-time key spend:",
        "billing_limit_rem": "Key limit remaining:",
        "billing_footer_prefix": "Full breakdown & invoices:",
        "billing_link_activity": "OpenRouter Activity",
        "billing_link_credits": "Credits & Limits",
        "billing_admin_only": "Only the workspace owner can view billing and spend.",
        "billing_cb_showing": "Showing {label}",
        "not_authorized": "Not authorized.",
        "keys_owner_only": "Only the workspace owner can add or update API keys.",
        "keys_owner_only_short": "Only the owner can update keys.",
        "keys_cancelled": "Cancelled, no API keys were changed.",
        "keys_cancelled_toast": "Cancelled",
        "keys_paste_next_toast": "Paste your {label} key next",
        "keys_unknown_provider": "Unknown provider '{raw}'. Choose one below:\n\n",
        "keys_invalid_kept": "Your existing {label} setup was left untouched. Double-check the key and paste it again (or run /keys).",
        "keys_invalid_slack_modal": "Your existing {label} setup was left untouched. Run `/keys` to try again.",
        "keys_delete_tip": "Tip: delete your previous message above to keep keys out of chat history.",
        "keys_btn_enter_slack": "{emoji} Enter {label} Key",
        "keys_btn_get_key": "Get {label} Key ↗",
        "keys_btn_get_key_short": "Get Key ↗",
        "keys_btn_cancel": "✖️ Cancel",
        "keys_remove_refusal": (
            "You can add or update API keys here anytime, but removing keys isn't supported from chat. "
            "To switch accounts, just paste a new key to replace the current one."
        ),
        "keys_card_title": "🔑 API Keys & Integrations: {agent}",
        "keys_status_connected": "🟢 Connected ({masked})",
        "keys_status_not_set": "⚪ Not set",
        "keys_card_footer_1": "Tap a button below to add or update any key, or paste a key directly in chat.",
        "keys_card_footer_2": "Keys can be added or replaced anytime (removing keys isn't supported from chat).",
        "keys_verb_add": "Add",
        "keys_verb_update": "Update",
        "keys_verb_added": "added",
        "keys_verb_updated": "updated",
        "keys_prompt_title_add": "Add {label} Key",
        "keys_prompt_title_update": "Update {label} Key",
        "keys_prompt_body_1": "Paste your {label_bold} API key as your next message.",
        "keys_prompt_body_2": "I'll verify it right away, save it securely, and never share it with the AI model.",
        "keys_save_verified": "✅ {label_bold} key {action} and verified ({masked}).",
        "keys_save_active": "It's active right away.",
        "keys_save_unverified": "✅ {label_bold} key {action} ({masked}).",
        "keys_save_unreachable": "The provider was briefly unreachable to verify live, so let me know if you hit an auth error.",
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
        "desc_openrouter": "AI model credits & chat",
        "desc_composio": "Gmail, Outlook, CRM & Google Workspace",
        "desc_zernio": "LinkedIn, Instagram & X DMs + posting",
        "desc_context_dev": "G2, Google Maps & Reddit reviews",
        "desc_treg": "B2B lead/company sourcing & email lookup",
        "val_bad_shape": "That doesn't look like a valid API key (keys cannot contain spaces or be shorter than 12 characters).",
        "val_or_rejected": "OpenRouter rejected that key as invalid or revoked.",
        "val_zernio_rejected": "Zernio rejected that API key as invalid or expired.",
        "val_composio_connect_rejected": "Composio rejected that Connect key as invalid or expired.",
        "val_composio_rejected": "Composio rejected that API key as invalid or expired.",
        "val_treg_rejected": "treg.to rejected that token as invalid or expired.",
        "val_context_rejected": "Context.dev rejected that API key as invalid or expired.",
        "val_unsupported": "Unsupported provider.",
    },
    "es-ES": {
        "period_daily": "Diario (24 h)",
        "period_weekly": "Semanal (7 d)",
        "period_monthly": "Mensual (30 d)",
        "btn_period_daily": "📅 Diario",
        "btn_period_weekly": "📆 Semanal",
        "btn_period_monthly": "🗓️ Mensual",
        "btn_open_billing": "💳 Abrir facturación de OpenRouter ↗",
        "billing_title": "Facturación y uso: {agent}",
        "billing_period": "Periodo:",
        "billing_this_agent": "Este agente (registrado)",
        "billing_est_spend": "Gasto estimado:",
        "billing_conversations": "Conversaciones:",
        "billing_model_calls": "Llamadas al modelo:",
        "billing_tokens": "Tokens:",
        "billing_tokens_in": "entrada",
        "billing_tokens_out": "salida",
        "billing_tokens_cached": " ({count} en caché)",
        "billing_at_a_glance": "Resumen rápido (este agente)",
        "billing_chats_count": "{n} chats",
        "billing_or_header": "Cuenta / clave de OpenRouter (oficial)",
        "billing_all_time": "Gasto total de la clave:",
        "billing_limit_rem": "Límite restante de la clave:",
        "billing_footer_prefix": "Desglose completo y facturas:",
        "billing_link_activity": "Actividad de OpenRouter",
        "billing_link_credits": "Créditos y límites",
        "billing_admin_only": "Solo el propietario del espacio de trabajo puede ver la facturación y el gasto.",
        "billing_cb_showing": "Mostrando {label}",
        "not_authorized": "Sin autorización.",
        "keys_owner_only": "Solo el propietario del espacio de trabajo puede añadir o actualizar claves de API.",
        "keys_owner_only_short": "Solo el propietario puede actualizar las claves.",
        "keys_cancelled": "Cancelado, no se ha cambiado ninguna clave de API.",
        "keys_cancelled_toast": "Cancelado",
        "keys_paste_next_toast": "Pega ahora tu clave de {label}",
        "keys_unknown_provider": "Proveedor desconocido '{raw}'. Elige uno abajo:\n\n",
        "keys_invalid_kept": "Tu configuración actual de {label} no se ha modificado. Revisa la clave y vuelve a pegarla (o usa /keys).",
        "keys_invalid_slack_modal": "Tu configuración actual de {label} no se ha modificado. Usa `/keys` para intentarlo de nuevo.",
        "keys_delete_tip": "Consejo: borra tu mensaje anterior para no dejar claves en el historial del chat.",
        "keys_btn_enter_slack": "{emoji} Introducir clave de {label}",
        "keys_btn_get_key": "Obtener clave de {label} ↗",
        "keys_btn_get_key_short": "Obtener clave ↗",
        "keys_btn_cancel": "✖️ Cancelar",
        "keys_remove_refusal": (
            "Puedes añadir o actualizar claves de API aquí cuando quieras, pero eliminar claves no está disponible desde el chat. "
            "Para cambiar de cuenta, solo pega una clave nueva para sustituir la actual."
        ),
        "keys_card_title": "🔑 Claves de API e integraciones: {agent}",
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
        "keys_prompt_body_2": "La verificaré al momento, la guardaré de forma segura y nunca la compartiré con el modelo de IA.",
        "keys_save_verified": "✅ Clave de {label_bold} {action} y verificada ({masked}).",
        "keys_save_active": "Ya está activa.",
        "keys_save_unverified": "✅ Clave de {label_bold} {action} ({masked}).",
        "keys_save_unreachable": "El proveedor no respondió en este instante para verificarla en directo, así que avísame si ves un error de acceso.",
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
        "desc_openrouter": "Créditos de modelos IA y chat",
        "desc_composio": "Gmail, Outlook, CRM y Google Workspace",
        "desc_zernio": "Mensajes directos y publicaciones en LinkedIn, Instagram y X",
        "desc_context_dev": "Reseñas de G2, Google Maps y Reddit",
        "desc_treg": "Búsqueda B2B de leads/empresas y verificación de correos",
        "val_bad_shape": "No parece una clave de API válida (no puede tener espacios ni menos de 12 caracteres).",
        "val_or_rejected": "OpenRouter ha rechazado esa clave por no ser válida o estar revocada.",
        "val_zernio_rejected": "Zernio ha rechazado esa clave de API por no ser válida o haber caducado.",
        "val_composio_connect_rejected": "Composio ha rechazado esa clave Connect por no ser válida o haber caducado.",
        "val_composio_rejected": "Composio ha rechazado esa clave de API por no ser válida o haber caducado.",
        "val_treg_rejected": "treg.to ha rechazado ese token por no ser válido o haber caducado.",
        "val_context_rejected": "Context.dev ha rechazado esa clave de API por no ser válida o haber caducado.",
        "val_unsupported": "Proveedor no compatible.",
    },
    "fr-FR": {
        "period_daily": "Quotidien (24 h)",
        "period_weekly": "Hebdomadaire (7 j)",
        "period_monthly": "Mensuel (30 j)",
        "btn_period_daily": "📅 Quotidien",
        "btn_period_weekly": "📆 Hebdo",
        "btn_period_monthly": "🗓️ Mensuel",
        "btn_open_billing": "💳 Ouvrir la facturation OpenRouter ↗",
        "billing_title": "Facturation et utilisation : {agent}",
        "billing_period": "Période :",
        "billing_this_agent": "Cet agent (suivi)",
        "billing_est_spend": "Dépense estimée :",
        "billing_conversations": "Conversations :",
        "billing_model_calls": "Appels au modèle :",
        "billing_tokens": "Jetons :",
        "billing_tokens_in": "entrée",
        "billing_tokens_out": "sortie",
        "billing_tokens_cached": " ({count} en cache)",
        "billing_at_a_glance": "Aperçu rapide (cet agent)",
        "billing_chats_count": "{n} discussions",
        "billing_or_header": "Compte / clé OpenRouter (officiel)",
        "billing_all_time": "Dépense totale de la clé :",
        "billing_limit_rem": "Limite restante de la clé :",
        "billing_footer_prefix": "Détail complet et factures :",
        "billing_link_activity": "Activité OpenRouter",
        "billing_link_credits": "Crédits et limites",
        "billing_admin_only": "Seul le propriétaire de l'espace de travail peut consulter la facturation et les dépenses.",
        "billing_cb_showing": "Affichage : {label}",
        "not_authorized": "Non autorisé.",
        "keys_owner_only": "Seul le propriétaire de l'espace de travail peut ajouter ou mettre à jour les clés API.",
        "keys_owner_only_short": "Seul le propriétaire peut mettre à jour les clés.",
        "keys_cancelled": "Annulé, aucune clé API n'a été modifiée.",
        "keys_cancelled_toast": "Annulé",
        "keys_paste_next_toast": "Collez votre clé {label} maintenant",
        "keys_unknown_provider": "Fournisseur inconnu '{raw}'. Choisissez-en un ci-dessous :\n\n",
        "keys_invalid_kept": "Votre configuration {label} actuelle n'a pas été modifiée. Vérifiez la clé et collez-la à nouveau (ou utilisez /keys).",
        "keys_invalid_slack_modal": "Votre configuration {label} actuelle n'a pas été modifiée. Utilisez `/keys` pour réessayer.",
        "keys_delete_tip": "Conseil : supprimez votre message précédent pour ne pas laisser de clé dans l'historique.",
        "keys_btn_enter_slack": "{emoji} Saisir la clé {label}",
        "keys_btn_get_key": "Obtenir une clé {label} ↗",
        "keys_btn_get_key_short": "Obtenir ↗",
        "keys_btn_cancel": "✖️ Annuler",
        "keys_remove_refusal": (
            "Vous pouvez ajouter ou mettre à jour des clés API ici à tout moment, mais la suppression n'est pas prise en charge depuis le chat. "
            "Pour changer de compte, collez simplement une nouvelle clé pour remplacer l'actuelle."
        ),
        "keys_card_title": "🔑 Clés API et intégrations : {agent}",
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
        "keys_prompt_body_2": "Je la vérifierai immédiatement, l'enregistrerai en sécurité et ne la partagerai jamais avec le modèle IA.",
        "keys_save_verified": "✅ Clé {label_bold} {action} et vérifiée ({masked}).",
        "keys_save_active": "Elle est active dès maintenant.",
        "keys_save_unverified": "✅ Clé {label_bold} {action} ({masked}).",
        "keys_save_unreachable": "Le fournisseur était momentanément injoignable pour la vérification en direct, prévenez-moi en cas d'erreur d'accès.",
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
        "desc_openrouter": "Crédits de modèles IA et discussion",
        "desc_composio": "Gmail, Outlook, CRM et Google Workspace",
        "desc_zernio": "Messages privés et publications LinkedIn, Instagram et X",
        "desc_context_dev": "Avis G2, Google Maps et Reddit",
        "desc_treg": "Prospection B2B et vérification d'e-mails professionnels",
        "val_bad_shape": "Cela ne ressemble pas à une clé API valide (aucun espace autorisé et au moins 12 caractères).",
        "val_or_rejected": "OpenRouter a refusé cette clé car elle est invalide ou révoquée.",
        "val_zernio_rejected": "Zernio a refusé cette clé API car elle est invalide ou expirée.",
        "val_composio_connect_rejected": "Composio a refusé cette clé Connect car elle est invalide ou expirée.",
        "val_composio_rejected": "Composio a refusé cette clé API car elle est invalide ou expirée.",
        "val_treg_rejected": "treg.to a refusé ce jeton car il est invalide ou expiré.",
        "val_context_rejected": "Context.dev a refusé cette clé API car elle est invalide ou expirée.",
        "val_unsupported": "Fournisseur non pris en charge.",
    },
    "pt-PT": {
        "period_daily": "Diário (24 h)",
        "period_weekly": "Semanal (7 d)",
        "period_monthly": "Mensal (30 d)",
        "btn_period_daily": "📅 Diário",
        "btn_period_weekly": "📆 Semanal",
        "btn_period_monthly": "🗓️ Mensal",
        "btn_open_billing": "💳 Abrir faturação OpenRouter ↗",
        "billing_title": "Faturação e utilização: {agent}",
        "billing_period": "Período:",
        "billing_this_agent": "Este agente (registado)",
        "billing_est_spend": "Gasto estimado:",
        "billing_conversations": "Conversas:",
        "billing_model_calls": "Chamadas ao modelo:",
        "billing_tokens": "Tokens:",
        "billing_tokens_in": "entrada",
        "billing_tokens_out": "saída",
        "billing_tokens_cached": " ({count} em cache)",
        "billing_at_a_glance": "Resumo rápido (este agente)",
        "billing_chats_count": "{n} conversas",
        "billing_or_header": "Conta / chave OpenRouter (oficial)",
        "billing_all_time": "Gasto total da chave:",
        "billing_limit_rem": "Limite restante da chave:",
        "billing_footer_prefix": "Detalhe completo e faturas:",
        "billing_link_activity": "Atividade OpenRouter",
        "billing_link_credits": "Créditos e limites",
        "billing_admin_only": "Apenas o proprietário do espaço de trabalho pode ver a faturação e os gastos.",
        "billing_cb_showing": "A mostrar {label}",
        "not_authorized": "Sem autorização.",
        "keys_owner_only": "Apenas o proprietário do espaço de trabalho pode adicionar ou atualizar chaves de API.",
        "keys_owner_only_short": "Apenas o proprietário pode atualizar chaves.",
        "keys_cancelled": "Cancelado, nenhuma chave de API foi alterada.",
        "keys_cancelled_toast": "Cancelado",
        "keys_paste_next_toast": "Cola agora a tua chave {label}",
        "keys_unknown_provider": "Fornecedor desconhecido '{raw}'. Escolhe um abaixo:\n\n",
        "keys_invalid_kept": "A tua configuração atual de {label} não foi alterada. Confirma a chave e cola-a novamente (ou usa /keys).",
        "keys_invalid_slack_modal": "A tua configuração atual de {label} não foi alterada. Usa `/keys` para tentar novamente.",
        "keys_delete_tip": "Dica: apaga a tua mensagem anterior para não deixar chaves no histórico da conversa.",
        "keys_btn_enter_slack": "{emoji} Introduzir chave {label}",
        "keys_btn_get_key": "Obter chave {label} ↗",
        "keys_btn_get_key_short": "Obter chave ↗",
        "keys_btn_cancel": "✖️ Cancelar",
        "keys_remove_refusal": (
            "Podes adicionar ou atualizar chaves de API aqui a qualquer momento, mas remover chaves não está disponível no chat. "
            "Para mudar de conta, basta colar uma nova chave para substituir a atual."
        ),
        "keys_card_title": "🔑 Chaves de API e integrações: {agent}",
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
        "keys_prompt_body_2": "Vou verificá-la de imediato, guardá-la em segurança e nunca a partilhar com o modelo de IA.",
        "keys_save_verified": "✅ Chave {label_bold} {action} e verificada ({masked}).",
        "keys_save_active": "Fica ativa de imediato.",
        "keys_save_unverified": "✅ Chave {label_bold} {action} ({masked}).",
        "keys_save_unreachable": "O fornecedor esteve brevemente indisponível para verificação em direto, avisa-me se surgir algum erro de autenticação.",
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
        "desc_openrouter": "Créditos de modelos de IA e chat",
        "desc_composio": "Gmail, Outlook, CRM e Google Workspace",
        "desc_zernio": "Mensagens diretas e publicações no LinkedIn, Instagram e X",
        "desc_context_dev": "Avaliações no G2, Google Maps e Reddit",
        "desc_treg": "Prospeção B2B de leads/empresas e verificação de e-mails",
        "val_bad_shape": "Não parece uma chave de API válida (não pode conter espaços nem ter menos de 12 caracteres).",
        "val_or_rejected": "A OpenRouter rejeitou essa chave por ser inválida ou ter sido revogada.",
        "val_zernio_rejected": "A Zernio rejeitou essa chave de API por ser inválida ou ter expirado.",
        "val_composio_connect_rejected": "A Composio rejeitou essa chave Connect por ser inválida ou ter expirado.",
        "val_composio_rejected": "A Composio rejeitou essa chave de API por ser inválida ou ter expirado.",
        "val_treg_rejected": "A treg.to rejeitou esse token por ser inválido ou ter expirado.",
        "val_context_rejected": "A Context.dev rejeitou essa chave de API por ser inválida ou ter expirado.",
        "val_unsupported": "Fornecedor não suportado.",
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
