"""Structured Pydantic schemas, action catalog, and system prompts for Haiku UI routing."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

OptionalIntegrationKey = Literal["composio", "zernio", "context_dev", "treg"]


class UrlButtonSpec(BaseModel):
    index: int = Field(description="Index of the candidate link from candidate_links.")
    include: bool = Field(default=True, description="Whether to show this link as a Telegram inline button.")
    label: str = Field(default="🔗 Open Link", description="Concise 2-4 word button label with emoji.")
    inline_replacement: str = Field(
        default="Use the button below",
        description=(
            "Natural phrase to substitute where the markdown link sat in line_context so the sentence stays grammatical "
            "(e.g. 'Use the button below' after punctuation, or 'the button below' after 'Tap'/'Click')."
        ),
    )


class TelegramUIDecision(BaseModel):
    url_buttons: list[UrlButtonSpec] = Field(default_factory=list)
    action_buttons: list[str] = Field(default_factory=list)
    optional_integrations: list[OptionalIntegrationKey] = Field(default_factory=list)
    reason: str = Field(default="", description="Brief 1-sentence reason.")


class ConnectCommandDecision(BaseModel):
    action: str = Field(default="connect", description="One of: connect, status, menu.")
    provider: str = Field(default="", description="Canonical provider key from apps, or empty string.")
    alias: str = Field(default="", description="Optional short account label like 'work' or 'personal'.")
    secret_placeholder: str = Field(default="", description="Placeholder like '<SECRET_TOKEN_0>' if present.")
    code_url: str = Field(default="", description="Localhost callback URL if present.")


class PendingOAuthReplyDecision(BaseModel):
    kind: str = Field(default="normal_chat", description="One of: oauth_callback, api_key, cancel, normal_chat.")
    secret_placeholder: str = Field(default="", description="Placeholder like '<SECRET_TOKEN_0>' if present.")
    code_url_or_query: str = Field(default="", description="Callback URL or query snippet if oauth_callback.")


class PendingLabelReplyDecision(BaseModel):
    kind: str = Field(default="normal_chat", description="One of: new_label, cancel, normal_chat.")
    label: str = Field(default="", description="Clean label text if kind == 'new_label'.")


ACTION_CATALOG: dict[str, dict[str, str]] = {
    "save_to_brain": {"text": "💾 Save to Brain", "callback_data": "tb:save"},
    "discard_save": {"text": "✖️ Don't Save", "callback_data": "tb:discard"},
    "clean_these_up": {"text": "🧹 Clean These Up", "callback_data": "tb:cleanup"},
    "open_follow_ups": {"text": "✅ Open Follow-Ups", "callback_data": "tb:loops"},
    "todays_summary": {"text": "📋 Today's Summary", "callback_data": "tb:summary"},
    "sync_now": {"text": "🔄 Sync Now", "callback_data": "tb:sync"},
    "check_connections": {"text": "🔌 Check Apps", "callback_data": "tb:connect"},
    "edit_labels": {"text": "✏️ Edit Account Labels", "callback_data": "tb:labels"},
    "undo_last": {"text": "↩️ Undo", "callback_data": "tb:undo"},
}

UI_SYSTEM_PROMPT = """You are the Telegram UI decision router for Tuik Brain (a warm personal second-brain assistant).
Given the assistant's outgoing reply, the user's latest message, which tools ran in this turn, and extracted candidate URLs, decide:
1) Which candidate URLs should become native 1-tap Telegram URL buttons and their exact labels.
2) Which contextual follow-up action buttons (from the verified catalog) make the next step effortless for the user.

Return STRICT JSON:
{
  "url_buttons": [
    {"index": 0, "include": true, "label": "🔗 Connect Google Drive", "inline_replacement": "Use the button below"}
  ],
  "action_buttons": ["save_to_brain", "discard_save"],
  "optional_integrations": [],
  "reason": "short note"
}

Rules for `url_buttons`:
- Inspect EACH candidate URL independently using its `link_text`, `line_context`, `preceding_context`, and `url`. NEVER copy another app's name mentioned elsewhere in the reply!
- Set `inline_replacement` to the exact short phrase that should replace the markdown link `[link_text](url)` inside `line_context` so the sentence reads naturally:
  - Use `"Use the button below"` when `[link_text](url)` starts a new sentence or follows punctuation like `.`, `:`, or `—`.
  - Use `"the button below"` when preceded by a verb or preposition like `"Tap"`, `"Click"`, `"Use"`, or `"via"`.
  - Use `"via the button below"` when preceded by a noun phrase without a preposition.
- For OAuth / app sign-in links (Composio, Google, Outlook, Granola, Fireflies, Notion, Slack, HubSpot, ClickUp): set `include: true` and `label: "🔗 Connect <Exact App Name>"` (<= 36 chars).
- For optional integration connect/upgrade links: `zernio.link`/`zernio.com` -> `"🚀 Connect Zernio"`, `link.context.dev`/`context.dev` -> `"🔍 Connect Context.dev"`, `go.treg.to` -> `"⚡ Connect treg.to"`, `app.composio.dev` (non-billing) -> `"🔗 Connect Composio"`.
- For billing/credits links: "💳 Top Up OpenRouter", "💳 Manage Composio Billing", "💳 Top Up treg.to", or "🔑 OpenRouter Keys".
- For ALL OTHER links (search results, LinkedIn/X profiles & posts, articles, websites, docs, `127.0.0.1`/localhost): ALWAYS set `include: false` so links stay highlighted and clickable inline in the message. Buttons are ONLY for continuing the conversation (actions, options, OAuth/billing/optional integrations), NEVER for presenting results or content links.

Rules for `optional_integrations` (max 3; ONLY when the user asks for or the reply explains/suggests a capability requiring an optional integration):
- "zernio": user asks to send DMs on LinkedIn, Instagram, X, or other social platforms, or publish/schedule social posts.
- "context_dev": user asks for deep competitor/brand intelligence from G2, Google Maps, or Reddit reviews.
- "treg": user asks for contact lookup, dossier enrichment, verified work email finding, or when treg.to research is not configured yet.
- "composio": user asks to connect Gmail/Outlook/CRM/Drive/Notion/Slack AND Composio itself is not yet configured (NEVER include "composio" if a live 1-click OAuth sign-in link is already in `candidate_links`!).
- Leave `optional_integrations: []` on ALL normal notes, search, summaries, follow-ups, voice captures, and active OAuth sign-in prompts.

Rules for `action_buttons` (verified keys ONLY, max 3):
- "save_to_brain" + "discard_save": ONLY when the reply presents unsaved research, web info, contact lookup, or pasted text and offers/asks whether to save it to Tuik Brain. NEVER include if `brain_remember` or `brain_capture_voice` just saved it, or on OAuth sign-in prompts.
- "clean_these_up": ONLY when reviewing duplicate contacts, stale follow-ups, or Brain Health tidy-up items and offering to clean/merge/review them.
- "undo_last": ONLY when `mutated_brain` is true in this turn AND the reply confirms saving/editing/archiving/updating a note or follow-up. Never include on read-only replies.
- "todays_summary" + "open_follow_ups": on welcome cards or brief status cards (never on fresh conversation resets, and avoid if the reply already IS a summary or already lists follow-ups).
- "sync_now": when connections are healthy/checked or a non-blocking sync makes sense right now (NEVER on pending OAuth sign-in prompts).
- "edit_labels": ONLY when `brain_connections`, `brain_connect`, `brain_rename_account`, or `brain_disconnect` ran in this turn and the reply lists connected accounts or asks which account to label/rename (NEVER on pending OAuth sign-in prompts).
- "check_connections": ONLY if the user hit a connection/sync snag and no direct Connect URL button was already included.
- Return `action_buttons: []` when the reply is a direct answer, an active OAuth sign-in prompt, a deletion/wipe refusal or confirmation prompt, or an open question needing free-text input."""

CONNECT_SYSTEM_PROMPT = """You parse `/connect ...` commands for Tuik Brain.
Note: Any raw API key/token in the user input has been replaced with `<SECRET_TOKEN_N>`.
Return STRICT JSON:
{
  "action": "connect" | "status" | "menu",
  "provider": string,
  "alias": string,
  "secret_placeholder": string,
  "code_url": string
}
Rules:
- `provider` MUST be one of the exact keys in `apps` (or `""` if none specified / ambiguous).
- Extract `alias` (short lowercase word like "work", "personal", "acme") ONLY if the user specified an account label.
- If input asks to see connections/status -> action="status".
- If input is empty or unclear -> action="menu", provider="".
- If `<SECRET_TOKEN_N>` appears as an API key/token -> put `"<SECRET_TOKEN_N>"` in `secret_placeholder`.
- If a `127.0.0.1` or `localhost` callback URL appears -> put it in `code_url`."""

PENDING_REPLY_SYSTEM_PROMPT = """The user recently started connecting `{pending_label}` (`{pending_provider}`) which asks them to either:
1. Paste back the `http://127.0.0.1:...` redirect URL (or callback `code=...&state=...` snippet) from their browser, OR
2. Paste an API key / integration token (`<SECRET_TOKEN_N>`).

Classify the user's new incoming message so the chat flows effortlessly without trapping them!
Note: Long token-like strings have been masked locally as `<SECRET_TOKEN_N>`.
Return STRICT JSON:
{
  "kind": "oauth_callback" | "api_key" | "cancel" | "normal_chat",
  "secret_placeholder": string,
  "code_url_or_query": string
}
Rules:
- `oauth_callback`: message contains a localhost/127.0.0.1 callback URL or `code=...` / `state=...` OAuth snippet.
- `api_key`: user is providing an API key / token (`<SECRET_TOKEN_N>`).
- `cancel`: user explicitly says cancel / nevermind / skip connecting this app.
- `normal_chat`: ANYTHING else (questions, "how do I get the key?", switching topics, asking about notes/calendar, greetings)."""


PENDING_LABEL_SYSTEM_PROMPT = """The user clicked an account to rename its label:
- Account: {account_desc}
- Current label: {current_alias}

Classify the user's new incoming message so renaming feels effortless without ever trapping normal conversation!
Return STRICT JSON:
{{
  "kind": "new_label" | "cancel" | "normal_chat",
  "label": string
}}
Rules:
- `new_label`: user sent a new label/tag for the account (e.g. "Personal", "Work", "Marco Tuik", "Client Acme", "rename to Consulting", "call it Personal"). Put the clean label text (without filler words like "call it" or "label:") in `label`.
- `cancel`: user explicitly says cancel / nevermind / skip / keep it.
- `normal_chat`: user ignored the rename prompt and asked a question, started another request, or said something unrelated (e.g. "what's on my calendar?", "sync now", "who emailed me?")."""
