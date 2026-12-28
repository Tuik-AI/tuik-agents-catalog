"""4-language i18n helper for tuik-ops-commands (/credits and /keys)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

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


def get_agent_lang(profile_home: Path | None = None) -> str:
    """Resolve active agent language from scoped env, process env, or profile .env."""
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

    home = profile_home or Path(__file__).resolve().parents[2]
    file_val = _read_dotenv_lang(home / ".env")
    if file_val:
        return normalize_lang(file_val)

    env_val = os.environ.get("TUIK_AGENT_LANG", "").strip()
    return normalize_lang(env_val) if env_val else DEFAULT_LANG


STRINGS: dict[str, dict[str, str]] = {
    "en-US": {
        "period_daily": "Daily (24h)",
        "period_weekly": "Weekly (7d)",
        "period_monthly": "Monthly (30d)",
        "btn_daily": "📅 Daily",
        "btn_weekly": "📆 Weekly",
        "btn_monthly": "🗓️ Monthly",
        "btn_open_or_billing": "💳 Open OpenRouter Billing ↗",
        "billing_title": "Billing & Usage: {name}",
        "billing_period": "Period:",
        "billing_this_agent": "This Agent (Tracked)",
        "billing_est_spend": "Estimated spend:",
        "billing_conversations": "Conversations:",
        "billing_model_calls": "Model calls:",
        "billing_tokens": "Tokens:",
        "billing_in": "in",
        "billing_out": "out",
        "billing_cached": "cached",
        "billing_glance": "At a Glance (This Agent)",
        "billing_chats": "chats",
        "billing_or_section": "OpenRouter Account / Key (Official)",
        "billing_or_alltime": "All-time key spend:",
        "billing_or_remaining": "Key limit remaining:",
        "billing_footer": "Full breakdown & invoices:",
        "billing_or_activity": "OpenRouter Activity",
        "billing_or_credits": "Credits & Limits",
        "billing_admin_only": "Only the workspace owner can view billing and spend.",
        "billing_showing": "Showing {period}",
        "not_authorized": "Not authorized.",
        "keys_admin_only": "Only the workspace owner can add or update API keys.",
        "keys_owner_only_cb": "Only the owner can update keys.",
        "keys_cancelled_cb": "Cancelled",
        "keys_cancelled_msg": "Cancelled, no API keys were changed.",
        "keys_paste_next_cb": "Paste your {label} key next",
        "keys_unknown_provider": "Unknown provider '{raw}'. Choose one below:\n\n",
        "keys_invalid_tail": "Your existing {label} setup was left untouched. Double-check the key and paste it again (or run /keys).",
        "keys_invalid_tail_slack": "Your existing {label} setup was left untouched. Run `/keys` to try again.",
        "keys_delete_tip": "Tip: delete your previous message above to keep keys out of chat history.",
        "keys_remove_refusal": (
            "You can add or update API keys here anytime, but removing keys isn't supported from chat. "
            "To switch accounts, just paste a new key to replace the current one."
        ),
        "keys_card_title": "🔑 API Keys & Integrations: {name}",
        "keys_status_connected": "🟢 Connected ({masked})",
        "keys_status_not_set": "⚪ Not set",
        "keys_card_footer_1": "Tap a button below to add or update any key, or paste a key directly in chat.",
        "keys_card_footer_2": "Keys can be added or replaced anytime (removing keys isn't supported from chat).",
        "keys_verb_add": "Add",
        "keys_verb_update": "Update",
        "keys_btn_get": "Get Key ↗",
        "keys_btn_get_label": "Get {label} Key ↗",
        "keys_btn_enter_label": "Enter {label} Key",
        "keys_btn_cancel": "✖️ Cancel",
        "keys_prompt_title_add": "Add {label} Key",
        "keys_prompt_title_update": "Update {label} Key",
        "keys_prompt_body_1": "Paste your {label_bold} API key as your next message.",
        "keys_prompt_body_2": "I'll verify it right away, save it securely, and never share it with the AI model.",
        "keys_action_added": "added",
        "keys_action_updated": "updated",
        "keys_saved_valid_head": "✅ {label_bold} key {action} and verified ({masked}).",
        "keys_saved_valid_tail": "It's active right away.",
        "keys_saved_unverified_head": "✅ {label_bold} key {action} ({masked}).",
        "keys_saved_unverified_tail": "The provider was briefly unreachable to verify live, so let me know if you hit an auth error.",
        "keys_saved_delete_tip": "Tip: delete your previous message above to keep the key out of chat history.",
        "keys_modal_submit": "Verify & Save",
        "keys_modal_close": "Cancel",
        "keys_modal_body": (
            "Paste your *{label}* API key below. It is verified directly with {label} "
            "and saved privately without appearing in Slack chat history.\n"
            "Need a key? <{url}|Get {label} Key ↗>"
        ),
        "keys_modal_input_label": "{label} API Key",
        "keys_modal_placeholder": "Paste your API key here",
        "desc_openrouter": "AI model credits & chat",
        "desc_composio": "Gmail, Outlook, CRM & Google Workspace",
        "desc_zernio": "LinkedIn, Instagram & X DMs + posting",
        "desc_context_dev": "G2, Google Maps & Reddit reviews",
        "desc_treg": "B2B lead/company sourcing & email lookup",
        "val_bad_shape": "That doesn't look like a valid API key (keys cannot contain spaces or be shorter than 12 characters).",
        "val_openrouter_rejected": "OpenRouter rejected that key as invalid or revoked.",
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
        "btn_daily": "📅 Diario",
        "btn_weekly": "📆 Semanal",
        "btn_monthly": "🗓️ Mensual",
        "btn_open_or_billing": "💳 Abrir facturación de OpenRouter ↗",
        "billing_title": "Facturación y consumo: {name}",
        "billing_period": "Periodo:",
        "billing_this_agent": "Este agente (registrado)",
        "billing_est_spend": "Gasto estimado:",
        "billing_conversations": "Conversaciones:",
        "billing_model_calls": "Llamadas al modelo:",
        "billing_tokens": "Tokens:",
        "billing_in": "entrada",
        "billing_out": "salida",
        "billing_cached": "en caché",
        "billing_glance": "Resumen rápido (este agente)",
        "billing_chats": "chats",
        "billing_or_section": "Cuenta / clave de OpenRouter (oficial)",
        "billing_or_alltime": "Gasto total de la clave:",
        "billing_or_remaining": "Límite restante de la clave:",
        "billing_footer": "Desglose completo y facturas:",
        "billing_or_activity": "Actividad de OpenRouter",
        "billing_or_credits": "Créditos y límites",
        "billing_admin_only": "Solo el propietario del espacio de trabajo puede ver la facturación y el consumo.",
        "billing_showing": "Mostrando {period}",
        "not_authorized": "No autorizado.",
        "keys_admin_only": "Solo el propietario del espacio de trabajo puede añadir o actualizar claves API.",
        "keys_owner_only_cb": "Solo el propietario puede actualizar claves.",
        "keys_cancelled_cb": "Cancelado",
        "keys_cancelled_msg": "Cancelado, no se modificó ninguna clave API.",
        "keys_paste_next_cb": "Pega tu clave de {label} a continuación",
        "keys_unknown_provider": "Proveedor desconocido '{raw}'. Elige uno abajo:\n\n",
        "keys_invalid_tail": "Tu configuración actual de {label} no se ha tocado. Revisa la clave y pégala otra vez (o usa /keys).",
        "keys_invalid_tail_slack": "Tu configuración actual de {label} no se ha tocado. Ejecuta `/keys` para intentarlo de nuevo.",
        "keys_delete_tip": "Consejo: borra tu mensaje anterior para no dejar claves en el historial del chat.",
        "keys_remove_refusal": (
            "Puedes añadir o actualizar claves API aquí en cualquier momento, pero no se permite borrarlas desde el chat. "
            "Para cambiar de cuenta, pega una clave nueva para sustituir la actual."
        ),
        "keys_card_title": "🔑 Claves API e integraciones: {name}",
        "keys_status_connected": "🟢 Conectada ({masked})",
        "keys_status_not_set": "⚪ Sin configurar",
        "keys_card_footer_1": "Pulsa un botón abajo para añadir o actualizar cualquier clave, o pégala directamente en el chat.",
        "keys_card_footer_2": "Puedes añadir o sustituir claves en cualquier momento (no se permite borrarlas desde el chat).",
        "keys_verb_add": "Añadir",
        "keys_verb_update": "Actualizar",
        "keys_btn_get": "Obtener clave ↗",
        "keys_btn_get_label": "Obtener clave de {label} ↗",
        "keys_btn_enter_label": "Introducir clave de {label}",
        "keys_btn_cancel": "✖️ Cancelar",
        "keys_prompt_title_add": "Añadir clave de {label}",
        "keys_prompt_title_update": "Actualizar clave de {label}",
        "keys_prompt_body_1": "Pega tu clave API de {label_bold} en tu siguiente mensaje.",
        "keys_prompt_body_2": "La verificaré al instante, la guardaré de forma segura y nunca la compartiré con el modelo de IA.",
        "keys_action_added": "añadida",
        "keys_action_updated": "actualizada",
        "keys_saved_valid_head": "✅ Clave de {label_bold} {action} y verificada ({masked}).",
        "keys_saved_valid_tail": "Ya está activa.",
        "keys_saved_unverified_head": "✅ Clave de {label_bold} {action} ({masked}).",
        "keys_saved_unverified_tail": "El proveedor no respondió temporalmente para verificarla en directo, avísame si ves algún error de acceso.",
        "keys_saved_delete_tip": "Consejo: borra tu mensaje anterior para no dejar la clave en el historial del chat.",
        "keys_modal_submit": "Verificar y guardar",
        "keys_modal_close": "Cancelar",
        "keys_modal_body": (
            "Pega abajo tu clave API de *{label}*. Se verifica directamente con {label} "
            "y se guarda en privado sin aparecer en el historial de Slack.\n"
            "¿Necesitas una clave? <{url}|Obtener clave de {label} ↗>"
        ),
        "keys_modal_input_label": "Clave API de {label}",
        "keys_modal_placeholder": "Pega tu clave API aquí",
        "desc_openrouter": "Créditos de modelos de IA y chat",
        "desc_composio": "Gmail, Outlook, CRM y Google Workspace",
        "desc_zernio": "Mensajes y publicaciones en LinkedIn, Instagram y X",
        "desc_context_dev": "Reseñas de G2, Google Maps y Reddit",
        "desc_treg": "Búsqueda de leads/empresas B2B y correos",
        "val_bad_shape": "Eso no parece una clave API válida (no puede contener espacios ni tener menos de 12 caracteres).",
        "val_openrouter_rejected": "OpenRouter rechazó esa clave por ser inválida o estar revocada.",
        "val_zernio_rejected": "Zernio rechazó esa clave API por ser inválida o haber caducado.",
        "val_composio_connect_rejected": "Composio rechazó esa clave Connect por ser inválida o haber caducado.",
        "val_composio_rejected": "Composio rechazó esa clave API por ser inválida o haber caducado.",
        "val_treg_rejected": "treg.to rechazó ese token por ser inválido o haber caducado.",
        "val_context_rejected": "Context.dev rechazó esa clave API por ser inválida o haber caducado.",
        "val_unsupported": "Proveedor no compatible.",
    },
    "fr-FR": {
        "period_daily": "Quotidien (24 h)",
        "period_weekly": "Hebdomadaire (7 j)",
        "period_monthly": "Mensuel (30 j)",
        "btn_daily": "📅 Jour",
        "btn_weekly": "📆 Semaine",
        "btn_monthly": "🗓️ Mois",
        "btn_open_or_billing": "💳 Ouvrir la facturation OpenRouter ↗",
        "billing_title": "Facturation et consommation : {name}",
        "billing_period": "Période :",
        "billing_this_agent": "Cet agent (suivi local)",
        "billing_est_spend": "Coût estimé :",
        "billing_conversations": "Conversations :",
        "billing_model_calls": "Appels au modèle :",
        "billing_tokens": "Jetons :",
        "billing_in": "entrée",
        "billing_out": "sortie",
        "billing_cached": "en cache",
        "billing_glance": "En un coup d'œil (cet agent)",
        "billing_chats": "discussions",
        "billing_or_section": "Compte / clé OpenRouter (officiel)",
        "billing_or_alltime": "Dépense totale de la clé :",
        "billing_or_remaining": "Plafond restant de la clé :",
        "billing_footer": "Détails complets et factures :",
        "billing_or_activity": "Activité OpenRouter",
        "billing_or_credits": "Crédits et plafonds",
        "billing_admin_only": "Seul le propriétaire de l'espace de travail peut consulter la facturation et la consommation.",
        "billing_showing": "Affichage : {period}",
        "not_authorized": "Non autorisé.",
        "keys_admin_only": "Seul le propriétaire de l'espace de travail peut ajouter ou modifier des clés API.",
        "keys_owner_only_cb": "Seul le propriétaire peut modifier les clés.",
        "keys_cancelled_cb": "Annulé",
        "keys_cancelled_msg": "Annulé, aucune clé API n'a été modifiée.",
        "keys_paste_next_cb": "Collez votre clé {label} maintenant",
        "keys_unknown_provider": "Fournisseur inconnu '{raw}'. Choisissez-en un ci-dessous :\n\n",
        "keys_invalid_tail": "Votre configuration {label} existante est restée intacte. Vérifiez la clé et collez-la à nouveau (ou lancez /keys).",
        "keys_invalid_tail_slack": "Votre configuration {label} existante est restée intacte. Lancez `/keys` pour réessayer.",
        "keys_delete_tip": "Conseil : supprimez votre message précédent pour éviter de garder la clé dans l'historique.",
        "keys_remove_refusal": (
            "Vous pouvez ajouter ou mettre à jour des clés API ici à tout moment, mais la suppression depuis le chat n'est pas prise en charge. "
            "Pour changer de compte, collez simplement une nouvelle clé pour remplacer l'actuelle."
        ),
        "keys_card_title": "🔑 Clés API et intégrations : {name}",
        "keys_status_connected": "🟢 Connectée ({masked})",
        "keys_status_not_set": "⚪ Non définie",
        "keys_card_footer_1": "Appuyez sur un bouton ci-dessous pour ajouter ou modifier une clé, ou collez-la directement dans le chat.",
        "keys_card_footer_2": "Les clés peuvent être ajoutées ou remplacées à tout moment (la suppression depuis le chat n'est pas prise en charge).",
        "keys_verb_add": "Ajouter",
        "keys_verb_update": "Mettre à jour",
        "keys_btn_get": "Obtenir la clé ↗",
        "keys_btn_get_label": "Obtenir la clé {label} ↗",
        "keys_btn_enter_label": "Saisir la clé {label}",
        "keys_btn_cancel": "✖️ Annuler",
        "keys_prompt_title_add": "Ajouter une clé {label}",
        "keys_prompt_title_update": "Mettre à jour la clé {label}",
        "keys_prompt_body_1": "Collez votre clé API {label_bold} dans votre prochain message.",
        "keys_prompt_body_2": "Je la vérifie immédiatement, l'enregistre en sécurité et ne la partage jamais avec le modèle d'IA.",
        "keys_action_added": "ajoutée",
        "keys_action_updated": "mise à jour",
        "keys_saved_valid_head": "✅ Clé {label_bold} {action} et vérifiée ({masked}).",
        "keys_saved_valid_tail": "Elle est active immédiatement.",
        "keys_saved_unverified_head": "✅ Clé {label_bold} {action} ({masked}).",
        "keys_saved_unverified_tail": "Le fournisseur était momentanément injoignable pour la vérification en direct, prévenez-moi en cas d'erreur d'accès.",
        "keys_saved_delete_tip": "Conseil : supprimez votre message précédent pour éviter de garder la clé dans l'historique.",
        "keys_modal_submit": "Vérifier et enregistrer",
        "keys_modal_close": "Annuler",
        "keys_modal_body": (
            "Collez votre clé API *{label}* ci-dessous. Elle est vérifiée directement auprès de {label} "
            "et enregistrée en privé sans apparaître dans l'historique Slack.\n"
            "Besoin d'une clé ? <{url}|Obtenir une clé {label} ↗>"
        ),
        "keys_modal_input_label": "Clé API {label}",
        "keys_modal_placeholder": "Collez votre clé API ici",
        "desc_openrouter": "Crédits de modèles IA et chat",
        "desc_composio": "Gmail, Outlook, CRM et Google Workspace",
        "desc_zernio": "Messages privés et publications LinkedIn, Instagram et X",
        "desc_context_dev": "Avis G2, Google Maps et Reddit",
        "desc_treg": "Prospection B2B et recherche d'e-mails",
        "val_bad_shape": "Cela ne ressemble pas à une clé API valide (sans espace et au moins 12 caractères).",
        "val_openrouter_rejected": "OpenRouter a rejeté cette clé (invalide ou révoquée).",
        "val_zernio_rejected": "Zernio a rejeté cette clé API (invalide ou expirée).",
        "val_composio_connect_rejected": "Composio a rejeté cette clé Connect (invalide ou expirée).",
        "val_composio_rejected": "Composio a rejeté cette clé API (invalide ou expirée).",
        "val_treg_rejected": "treg.to a rejeté ce jeton (invalide ou expiré).",
        "val_context_rejected": "Context.dev a rejeté cette clé API (invalide ou expirée).",
        "val_unsupported": "Fournisseur non pris en charge.",
    },
    "pt-PT": {
        "period_daily": "Diário (24 h)",
        "period_weekly": "Semanal (7 d)",
        "period_monthly": "Mensal (30 d)",
        "btn_daily": "📅 Diário",
        "btn_weekly": "📆 Semanal",
        "btn_monthly": "🗓️ Mensal",
        "btn_open_or_billing": "💳 Abrir faturação OpenRouter ↗",
        "billing_title": "Faturação e consumo: {name}",
        "billing_period": "Período:",
        "billing_this_agent": "Este agente (registado)",
        "billing_est_spend": "Custo estimado:",
        "billing_conversations": "Conversas:",
        "billing_model_calls": "Chamadas ao modelo:",
        "billing_tokens": "Tokens:",
        "billing_in": "entrada",
        "billing_out": "saída",
        "billing_cached": "em cache",
        "billing_glance": "Resumo rápido (este agente)",
        "billing_chats": "conversas",
        "billing_or_section": "Conta / chave OpenRouter (oficial)",
        "billing_or_alltime": "Gasto total da chave:",
        "billing_or_remaining": "Limite restante da chave:",
        "billing_footer": "Detalhe completo e faturas:",
        "billing_or_activity": "Atividade OpenRouter",
        "billing_or_credits": "Créditos e limites",
        "billing_admin_only": "Apenas o proprietário do espaço de trabalho pode ver a faturação e o consumo.",
        "billing_showing": "A mostrar {period}",
        "not_authorized": "Sem autorização.",
        "keys_admin_only": "Apenas o proprietário do espaço de trabalho pode adicionar ou atualizar chaves API.",
        "keys_owner_only_cb": "Apenas o proprietário pode atualizar chaves.",
        "keys_cancelled_cb": "Cancelado",
        "keys_cancelled_msg": "Cancelado, nenhuma chave API foi alterada.",
        "keys_paste_next_cb": "Cola a tua chave {label} a seguir",
        "keys_unknown_provider": "Fornecedor desconhecido '{raw}'. Escolhe um abaixo:\n\n",
        "keys_invalid_tail": "A tua configuração atual de {label} ficou intacta. Confirma a chave e cola-a novamente (ou usa /keys).",
        "keys_invalid_tail_slack": "A tua configuração atual de {label} ficou intacta. Executa `/keys` para tentar novamente.",
        "keys_delete_tip": "Dica: apaga a tua mensagem anterior para não deixar chaves no histórico do chat.",
        "keys_remove_refusal": (
            "Podes adicionar ou atualizar chaves API aqui a qualquer momento, mas não é possível removê-las a partir do chat. "
            "Para mudar de conta, basta colares uma nova chave para substituir a atual."
        ),
        "keys_card_title": "🔑 Chaves API e integrações: {name}",
        "keys_status_connected": "🟢 Ligada ({masked})",
        "keys_status_not_set": "⚪ Por definir",
        "keys_card_footer_1": "Toca num botão abaixo para adicionar ou atualizar qualquer chave, ou cola uma chave diretamente no chat.",
        "keys_card_footer_2": "As chaves podem ser adicionadas ou substituídas a qualquer momento (não é possível removê-las pelo chat).",
        "keys_verb_add": "Adicionar",
        "keys_verb_update": "Atualizar",
        "keys_btn_get": "Obter chave ↗",
        "keys_btn_get_label": "Obter chave {label} ↗",
        "keys_btn_enter_label": "Introduzir chave {label}",
        "keys_btn_cancel": "✖️ Cancelar",
        "keys_prompt_title_add": "Adicionar chave {label}",
        "keys_prompt_title_update": "Atualizar chave {label}",
        "keys_prompt_body_1": "Cola a tua chave API de {label_bold} na mensagem seguinte.",
        "keys_prompt_body_2": "Vou validá-la de imediato, guardá-la em segurança e nunca a partilhar com o modelo de IA.",
        "keys_action_added": "adicionada",
        "keys_action_updated": "atualizada",
        "keys_saved_valid_head": "✅ Chave de {label_bold} {action} e verificada ({masked}).",
        "keys_saved_valid_tail": "Já está ativa.",
        "keys_saved_unverified_head": "✅ Chave de {label_bold} {action} ({masked}).",
        "keys_saved_unverified_tail": "O fornecedor esteve temporariamente indisponível para validação em direto, avisa-me se surgir algum erro de acesso.",
        "keys_saved_delete_tip": "Dica: apaga a tua mensagem anterior para não deixar a chave no histórico do chat.",
        "keys_modal_submit": "Verificar e guardar",
        "keys_modal_close": "Cancelar",
        "keys_modal_body": (
            "Cola abaixo a tua chave API de *{label}*. É verificada diretamente com {label} "
            "e guardada em privado sem aparecer no histórico do Slack.\n"
            "Precisas de uma chave? <{url}|Obter chave {label} ↗>"
        ),
        "keys_modal_input_label": "Chave API {label}",
        "keys_modal_placeholder": "Cola aqui a tua chave API",
        "desc_openrouter": "Créditos de modelos de IA e chat",
        "desc_composio": "Gmail, Outlook, CRM e Google Workspace",
        "desc_zernio": "Mensagens e publicações no LinkedIn, Instagram e X",
        "desc_context_dev": "Avaliações no G2, Google Maps e Reddit",
        "desc_treg": "Prospeção B2B e pesquisa de e-mails",
        "val_bad_shape": "Isso não parece uma chave API válida (as chaves não podem ter espaços nem menos de 12 caracteres).",
        "val_openrouter_rejected": "A OpenRouter rejeitou essa chave por ser inválida ou ter sido revogada.",
        "val_zernio_rejected": "A Zernio rejeitou essa chave API por ser inválida ou ter expirado.",
        "val_composio_connect_rejected": "A Composio rejeitou essa chave Connect por ser inválida ou ter expirado.",
        "val_composio_rejected": "A Composio rejeitou essa chave API por ser inválida ou ter expirado.",
        "val_treg_rejected": "A treg.to rejeitou esse token por ser inválido ou ter expirado.",
        "val_context_rejected": "A Context.dev rejeitou essa chave API por ser inválida ou ter expirado.",
        "val_unsupported": "Fornecedor não suportado.",
    },
}


def t(key: str, lang: str | None = None, *, profile_home: Path | None = None, **kwargs: Any) -> str:
    resolved = normalize_lang(lang) if lang else get_agent_lang(profile_home)
    bucket = STRINGS.get(resolved) or STRINGS[DEFAULT_LANG]
    template = bucket.get(key) or STRINGS[DEFAULT_LANG].get(key, "")
    return template.format(**kwargs) if kwargs else template
