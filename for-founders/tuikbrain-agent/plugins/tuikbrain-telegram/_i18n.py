"""4-language i18n helper for tuikbrain-telegram (en-US, es-ES, fr-FR, pt-PT)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

SUPPORTED_LANGS: tuple[str, ...] = ("en-US", "es-ES", "fr-FR", "pt-PT")
DEFAULT_LANG = "en-US"
PROFILE_DIR = Path(__file__).resolve().parents[2]

_PREFIX_MAP: dict[str, str] = {
    "en": "en-US",
    "es": "es-ES",
    "fr": "fr-FR",
    "pt": "pt-PT",
}


def normalize_lang(raw: str | None, *, default: str = DEFAULT_LANG) -> str:
    """Normalize any locale code into en-US, es-ES, fr-FR, or pt-PT."""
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

    file_val = _read_dotenv_lang(PROFILE_DIR / ".env")
    if file_val:
        return normalize_lang(file_val)

    env_val = os.environ.get("TUIK_AGENT_LANG", "").strip()
    return normalize_lang(env_val) if env_val else DEFAULT_LANG


STRINGS: dict[str, dict[str, Any]] = {
    "en-US": {
        "welcome_back": (
            "🧠 **Hey, welcome back to your Second Brain!**\n\n"
            "Drop a note, hold the mic for a voice memo, forward a screenshot, or ask about anything you've saved before. "
            "I'll organize it and keep track of your follow-ups automatically.\n\n"
            "Want to connect Gmail, Calendar, Notion, or Slack, or get a quick brief? Just ask in plain words anytime (or type /help for shortcuts)."
        ),
        "welcome_starter": (
            "🧠 **Hey, welcome to your Second Brain!**\n\n"
            "I'm here to remember the things you don't want to keep in your head, from quick voice notes and meeting notes to screenshots, contacts, and open follow-ups.\n\n"
            "Just message me like you'd text yourself, or tap one of the quick starts below."
        ),
        "help_text": (
            "🧠 **Tuik Brain Shortcuts**\n\n"
            "You can always just talk to me in plain words. If you like quick commands, here are the ones available:\n"
            "• /new: Start a fresh conversation\n"
            "• /summary: Daily summary of synced notes, meetings & follow-ups\n"
            "• /search: Search notes, meetings, contacts & images\n"
            "• /loops: View your open follow-ups and commitments\n"
            "• /reminders: View, pause, or remove your personal scheduled reminders (up to 5)\n"
            "• /revert: Undo your last save, edit, archive, or follow-up update (alias: /undo)\n"
            "• /sync: Sync your connected apps and notes right now\n"
            "• /customize: View or customize your brain categories\n"
            "• /connect: Connect Granola, Notion, Fireflies, Google, Outlook, Slack & more\n"
            "• /labels: View or rename labels on your connected apps & accounts\n"
            "• /credits: View daily, weekly, or monthly spend & OpenRouter billing (alias: /billing)\n"
            "• /keys: View, add, or update your provider API keys"
        ),
        "unknown_command": "That command isn't used here. Send /help to see your Tuik Brain shortcuts.",
        "voice_starter_prompt": (
            "🎙️ Hold the mic button right now and tell me one thing on your mind. "
            "I'll transcribe it, pull out any follow-ups, and save it for you."
        ),
        "new_session_prefix": "✨ **Fresh conversation started",
        "new_session_header": "✨ **Fresh conversation started**",
        "new_session_header_titled": "✨ **Fresh conversation started: {title}**",
        "new_session_body": (
            "Your saved notes, meetings, contacts, and reminders are right where you left them.\n\n"
            "Send a note, voice memo, photo, or question anytime."
        ),
        "stopped": "⏹️ Stopped.",
        "white_label_deflection": (
            "I'm your Tuik Brain assistant, designed to help you capture, organize, connect, and recall "
            "your notes, meetings, follow-ups, contacts, and media."
        ),
        "credits_openrouter": (
            "💳 **AI Credits Needed**\n\n"
            "Your OpenRouter credits ran out or hit a spending limit. Add credits or raise the limit, then try again:\n"
            "• [Top Up OpenRouter]({or_topup})\n"
            "• [OpenRouter Keys]({or_keys})"
        ),
        "credits_composio": (
            "💳 **App Integration Credits Needed**\n\n"
            "Your app-integration credits are currently exhausted. Top up your Composio plan and try again:\n"
            "• [Manage Composio Billing]({composio_topup})"
        ),
        "credits_treg": (
            "💳 **Web Research Credits Needed**\n\n"
            "Your web-research credits (treg.to) are currently exhausted. Top up and try again:\n"
            "• [Top Up treg.to]({treg_topup})"
        ),
        "key_issue_openrouter": (
            "🔑 **OpenRouter Key Issue**\n\n"
            "Your OpenRouter key appears invalid, expired, or revoked. Check your key settings (or update it with /keys) and try again:\n"
            "• [OpenRouter Keys]({or_keys})"
        ),
        "rate_limited": "⏳ The service is briefly rate-limited right now. Give it a few seconds and send that again!",
        "snag_temp": (
            "Something hit a temporary snag on my side just now, and nothing was lost. "
            "Please try again in a moment, or tell me what you need and I'll check right away."
        ),
        "snag_cli": "That didn't go through cleanly just now, and nothing was lost. Please try again in a moment.",
        "network_busy": "The service is temporarily unreachable or busy right now. Please try again in a moment.",
        "generic_error": "Something went wrong just now. Please try again in a moment.",
        "tap_button_link": "Tap the button below to open the link.",
        "fallback_steps": (
            "⏳ Checking your brain…",
            "🔎 Pulling notes & recent context…",
            "✍️ Putting the answer together…",
        ),
        "tool_phases": {
            "brain_search": "🔎 Searching your saved notes…",
            "brain_remember": "🧠 Saving to your Second Brain…",
            "brain_capture_voice": "🎙️ Saving your voice note…",
            "brain_digest": "📋 Summarizing your Second Brain…",
            "brain_ingest": "🔄 Syncing your connected apps…",
            "brain_think": "💡 Connecting insights across your notes…",
            "brain_lookup_contact": "🕵️ Looking up contact details…",
            "brain_enrich": "✨ Enriching contact profile…",
            "brain_enrichment_candidates": "🔎 Checking contacts ready for research…",
            "brain_weekly_review": "📋 Building your weekly review…",
            "brain_dream": "🧩 Organizing & linking recent notes…",
            "brain_connections": "🔌 Checking your connected apps…",
            "brain_connect": "🔗 Preparing your app sign-in…",
            "brain_disconnect": "🔌 Updating your app connection…",
            "brain_rename_account": "🏷️ Updating account label…",
            "brain_loops": "✅ Checking your open follow-ups…",
            "brain_edit": "✏️ Updating your note…",
            "brain_append": "✏️ Adding to your note…",
            "brain_get": "📄 Opening your saved note…",
            "brain_list": "📚 Listing your saved notes…",
            "brain_graph": "🕸️ Tracing connections across your notes…",
            "brain_link": "🔗 Linking notes together…",
            "brain_customize": "🧩 Updating your categories…",
            "brain_undo": "↩️ Undoing your last change…",
            "brain_restore": "♻️ Restoring your note…",
            "brain_email_action": "📧 Preparing your email preview…",
            "brain_calendar_action": "📅 Preparing your calendar update…",
            "brain_crm_action": "🤝 Preparing your HubSpot update…",
            "brain_task_action": "✅ Preparing your ClickUp task update…",
            "brain_slack_action": "💬 Preparing your Slack message…",
            "brain_notion_action": "📝 Preparing your Notion update…",
            "brain_drive_action": "📁 Preparing your Google Drive update…",
            "web_search": "🌐 Searching the web…",
            "web_extract": "🌐 Reading webpage details…",
            "vision_analyze": "👁️ Reading your image…",
            "image_generate": "🎨 Creating your image…",
        },
        "heartbeat_default_stem": "🧠 Checking your brain",
        "heartbeat_short": "{stem} (still working, just a moment)…",
        "heartbeat_long": "{stem} ({elapsed} elapsed, still working)…",
        "btn_starter_connect": "🔗 Connect Gmail & Calendar",
        "btn_starter_voice": "🎙️ Try a 10-sec Voice Note",
        "btn_starter_tz": "🌍 Set My Timezone",
        "btn_connect_apps": "🔗 Connect Apps",
        "btn_edit_labels": "✏️ Edit Labels",
        "btn_sync_now": "🔄 Sync Now",
        "btn_back_apps": "⬅️ Back to Connected Apps",
        "btn_cancel": "✖️ Cancel",
        "btn_edit_another_label": "✏️ Edit Another Label",
        "btn_back_to_apps": "🔌 Back to Apps",
        "btn_custom_tz": "✏️ Custom City / UTC",
        "btn_done_prefix": "✅ Done: ",
        "btn_pause_prefix": "⏸️ Pause ",
        "btn_resume_prefix": "▶️ Resume ",
        "btn_remove": "🗑 Remove",
        "btn_prev": "⬅️ Prev",
        "btn_next": "Next ➡️",
        "btn_more": "More ➡️",
        "btn_back": "⬅️ Back",
        "btn_reconnect": "🔗 Reconnect",
        "btn_reconnect_app": "🔗 Reconnect {label}",
        "btn_topup_openrouter": "💳 Top Up OpenRouter",
        "btn_topup_composio": "💳 Top Up Composio",
        "btn_topup_treg": "💳 Top Up treg.to",
        "act_save_to_brain": "💾 Save to Brain",
        "act_discard_save": "✖️ Don't Save",
        "act_clean_these_up": "🧹 Clean These Up",
        "act_open_follow_ups": "✅ Open Follow-Ups",
        "act_todays_summary": "📋 Today's Summary",
        "act_sync_now": "🔄 Sync Now",
        "act_check_connections": "🔌 Check Apps",
        "act_edit_labels": "✏️ Edit Account Labels",
        "act_undo_last": "↩️ Undo",
        "url_connect_app": "🔗 Connect {label}",
        "url_billing_openrouter": "💳 Top Up OpenRouter",
        "url_keys_openrouter": "🔑 OpenRouter Keys",
        "url_billing_composio": "💳 Manage Composio Billing",
        "url_keys_composio": "🔑 Composio Keys",
        "url_billing_treg": "💳 Top Up treg.to",
        "url_sign_in": "🔗 Sign In",
        "url_open_link": "🔗 Open Link",
        "repl_use_below": "Use the button below",
        "repl_the_below": "the button below",
        "repl_via_below": "via the button below",
        "tz_picker": (
            "🌍 **Choose Your Timezone**\n\n"
            "Pick your region below so daily summaries and scheduled reminders arrive at the right local time:"
        ),
        "tz_custom_prompt": (
            "🌍 **Enter Your Timezone**\n\n"
            "Send your city, region name, or UTC offset in your next message, for example:\n"
            "• `New York`, `London`, `Berlin`, `Dubai`, `Singapore`, `Tokyo`\n"
            "• `America/Toronto`, `Asia/Kolkata`, `UTC+2`, or `UTC-5`\n\n"
            "Or tap Cancel to keep your current schedule."
        ),
        "tz_updated_header": "✅ **Timezone Updated**",
        "tz_updated_count": "Updated {count} schedule(s) to follow **{tz}**.",
        "tz_updated_saved": "Saved **{tz}** for your schedules.",
        "tz_updated_tail": "Your daily summary and scheduled reminders will now arrive in your local time.",
        "tz_cancelled": "👍 Cancelled, timezone unchanged.",
        "tz_unrecognized": (
            "⚠️ I couldn't recognize that timezone. Try a major city like `London` or `New York`, "
            "a region name like `America/New_York`, or `UTC+2` (or say `cancel`)."
        ),
        "tz_invalid_err": "Unrecognized timezone.",
        "tz_save_err": "Could not save your timezone right now. Please try again in a moment.",
        "oauth_cancelled": "👍 No problem, cancelled **{label}** setup.",
        "label_cancelled": "👍 Cancelled, account label unchanged.",
        "search_usage": "🔍 Usage: `/search <topic, person, company, or meeting>`",
        "search_results_header": "🔍 **Search results for '{query}':**\n",
        "search_no_match_prefix": "🔍 **No saved notes matched ",
        "search_no_match": (
            "🔍 **No saved notes matched '{query}'**\n\n"
            "Send me a quick note or voice memo to save it, "
            "or tap **Connect Apps** below to sync your tools."
        ),
        "summary_header": "🧠 **Today's Brain Summary**\n",
        "summary_saved_notes": "📚 **Saved notes:** {total}",
        "summary_no_loops": "\n✅ No open follow-ups right now.",
        "summary_open_loops": "\n✅ **Open follow-ups ({count}):**",
        "summary_error": "⚠️ Could not load daily summary: {err}",
        "loops_caught_up": "✅ You're all caught up, no open follow-ups!",
        "loops_header_prefix": "✅ **Open Follow-Ups",
        "loops_header": "✅ **Open Follow-Ups ({count}):**\n",
        "loops_mine": "🤝 **Your Promises**",
        "loops_theirs": "⏳ **Waiting on Others**",
        "loops_tap_hint": "\nTap a button below to mark one done, or just tell me which one you finished.",
        "loops_dismiss_hint": "⚠️ Tell me which follow-up number you want to remove (send /loops first to see your open list).",
        "loops_dismiss_bad_id": "⚠️ Please include the follow-up number from your /loops list.",
        "loops_confirm_header": "⚠️ **Confirm Follow-Up Removal**",
        "loops_confirm_body": (
            "⚠️ **Confirm Follow-Up Removal**\n\n"
            "Remove follow-up **#{lid}**{title_part}?\n"
            "Tap **Approve** below to confirm, or **Cancel** to keep it."
        ),
        "loops_updated": "✅ Updated follow-up #{loop_id}.",
        "loops_update_err": "⚠️ Could not update follow-up: {err}",
        "loops_load_err": "⚠️ Could not load follow-ups: {err}",
        "undo_done_target": "↩️ Undid {action} for **{target}**.",
        "undo_done_generic": "↩️ Reverted your last {action}.",
        "customize_hint": (
            "Tell me in plain language how you'd like to customize your Brain "
            "(for example: `Add a category called Deals`, `Link deals to companies`, or `Keep voice memos brief`)."
        ),
        "customize_header": "🧩 **Your Tuik Brain Categories:**\n",
        "customize_add_example": "\nAdd a category anytime by saying: `Add a category called Deals to track stage, value, and owner`.",
        "customize_err": "⚠️ Could not load Brain categories: {err}",
        "connect_header_connected": "🔌 **Connected Apps & Accounts**\n",
        "connect_header_short": "🔌 **Connect an App**\n",
        "connect_none_yet": "*No external apps connected yet.*\n",
        "connect_add_more": "➕ **Connect an App or Add Another Account**\n",
        "connect_connected_word": "Connected",
        "connect_count_note": " ({count} connected)",
        "connect_label_prefix": " · label: **{alias}**",
        "connect_no_label": " · *no label yet*",
        "connect_status_pending": " ⏳ *pending sign-in*",
        "connect_status_expired": " ⚠️ *sign-in expired*",
        "connect_status_pending_short": " ⏳ *pending*",
        "connect_status_expired_short": " ⚠️ *expired*",
        "connect_footer_hint": (
            "\nTap an app below to connect in 1 tap (or type `/connect <name> <label>`, e.g. `/connect gmail Work`, or `/labels`)."
        ),
        "labels_header": "✏️ **Edit Account Labels**",
        "labels_empty": (
            "✏️ **Edit Account Labels**\n\n"
            "No connected accounts with editable labels yet. Use `/connect` first to link Gmail, Google Calendar, or another app."
        ),
        "labels_pick_prompt": "Tap an account below to add or change its label:\n",
        "labels_footer_hint": "\n*(Or type `/labels <number> <new label>`, e.g. `/labels 4 Personal`.)*",
        "label_rename_prefix": "✏️ **Rename ",
        "label_rename_body": (
            "✏️ **Rename {emoji} {app_label} Account**\n\n"
            "**Account:** {ident}\n"
            "**Current label:** {cur_txt}\n\n"
            "Send the new label in your next message (for example `Personal`, `Work`, or `Client Acme`), or tap Cancel."
        ),
        "label_rename_none": "*none*",
        "label_updated_header": "✅ **Account Label Updated**",
        "label_updated_body": (
            "✅ **Account Label Updated**\n\n"
            "{emoji} **{app_label}**: {ident}\n"
            "**New label:** **{alias}**"
        ),
        "label_empty_err": "⚠️ Please provide a non-empty label.",
        "label_missing_err": "⚠️ Could not identify which account to rename. Tap `/labels` to pick an account again.",
        "label_update_err": "⚠️ Could not update label: {err}",
        "labels_load_err": "⚠️ Could not load connected accounts: {err}",
        "connect_start_err": "⚠️ Could not start **{label}** connection: {err}",
        "connect_already_connected": "✅ **{label}** is connected{acct}! Syncing recent items in the background.",
        "connect_redirect_flow": (
            "🔗 **Connect {label}**\n\n"
            "[Tap here to sign in]({url})\n\n"
            "1. Tap the button below and approve access in your browser.\n"
            "2. Your browser will open a local confirmation address (it won't load a page, and that's expected).\n"
            "3. Copy that full web address from your browser bar and paste it back here in chat to finish connecting."
            "{key_hint}"
        ),
        "connect_redirect_key_hint": "\n\n*(Or paste a {label} API key directly right here if you prefer.)*",
        "connect_oneclick_flow": (
            "🔗 **Connect {label}**\n\n"
            "[Tap here to sign in]({url})\n\n"
            "Tap the button below to sign in. Once you approve access you can close the tab, and it activates automatically. "
            "The button stays valid for about 10 minutes."
        ),
        "connect_multi_header": "🔗 **Connect {label}**\n",
        "connect_multi_link": "• **{sub_label}:** [Tap here to sign in]({sub_url})",
        "connect_multi_footer": "\nTap each link to sign in. Once approved, it activates automatically.",
        "connect_status_info": "ℹ️ **{label}:** {status}. Use `/connect` to check status or try again.",
        "connect_no_link_err": "ℹ️ **{label}:** Couldn't generate a sign-in link right now. Please try `/connect` again in a moment.",
        "connect_bad_redirect": "⚠️ That sign-in link doesn't match a supported app. Try `/connect` again.",
        "connect_auth_failed": "⚠️ **{label}** authorization wasn't completed ({desc}). Run `/connect {prov}` to try again.",
        "connect_finish_err": "⚠️ Could not finish **{label}** sign-in: {err}",
        "sync_complete_indexed": "🔄 **Sync complete!** Updated {count} note(s).",
        "sync_complete_added": "🔄 **Sync complete!** Imported {count} new note(s).",
        "sync_default_done": "Sync completed.",
        "sync_failed": "⚠️ Sync failed: {err}",
        "sync_issues_prefix": "⚠️ **Sync finished with issues",
        "sync_issues_footer": "\nTap a button below to reconnect or top up.",
        "sync_issue_auth_app": "**{label}** needs you to sign in again.",
        "sync_issue_auth_generic": "One or more connected apps need you to sign in again.",
        "sync_issue_err_app": "**{label}** couldn't sync ({err}).",
        "sync_issue_err_generic": "Sync issue: {err}",
        "sync_credits_openrouter": "Credits low on OpenRouter. Top up to resume indexing.",
        "sync_credits_treg": "Credits low on treg.to. Top up to resume web research.",
        "sync_credits_composio": "Credits low on Composio. Top up to resume app syncing.",
        "reminders_header_prefix": "⏰ **Scheduled Reminders**",
        "reminders_empty": (
            "⏰ **Scheduled Reminders** (0/{max_crons} active)\n\n"
            "You don't have any personal reminders yet.\n"
            'Ask naturally, e.g. *"Every Friday at 9am send me a weekly follow-ups recap"*.'
        ),
        "reminders_header": "⏰ **Scheduled Reminders** ({active}/{max_crons} active · {total} total)\n",
        "reminders_status_active": "Active",
        "reminders_status_paused": "Paused",
        "reminders_tap_hint": "\nTap a button below to pause, resume, or remove a reminder.",
        "rem_not_found": "That reminder wasn't found.",
        "rem_system_locked": "Built-in background sync jobs can't be modified here.",
        "rem_paused": "⏸️ Paused **{name}**.",
        "rem_max_active": "You already have {max_crons}/{max_crons} active reminders.",
        "rem_resumed": "▶️ Resumed **{name}**.",
        "rem_removed": "🗑 Removed **{name}**.",
        "rem_unsupported": "Unsupported reminder action.",
        "rem_write_err": "Could not update reminders right now. Please try again in a moment.",
        "rem_confirm_body": "⚠️ **Confirm Reminder Removal**\n\nRemove reminder **{name}**?",
        "rem_confirm_toast": "Confirm reminder removal.",
        "cb_not_authorized": "Not authorized.",
        "cb_cancelled": "Cancelled.",
        "cb_cancelled_removal": "👍 Cancelled, nothing was removed.",
        "cb_cancelled_action": "👍 Cancelled, nothing was sent or changed.",
        "cb_already_expired": "👍 Already expired or cancelled, nothing was changed.",
        "cb_expired_confirm": "Confirmation expired. Ask again if you still want to proceed.",
        "cb_error": "Something went wrong. Please try again.",
        "cb_not_saved": "Not saved.",
        "cb_executing": "Executing approved action…",
        "cb_action_done": "✅ Done: **{summary}**",
        "cb_action_failed": "⚠️ Couldn't complete that action: {err}",
        "cb_loading_accounts": "Loading connected accounts…",
        "cb_accounts_refreshed": "Account list expired, refreshing.",
        "cb_renaming_app": "Renaming {label}",
        "cb_invalid_loop": "Invalid follow-up number.",
        "cb_marked_done": "Marked #{loop_id} done!",
        "cb_marked_done_msg": "✅ Marked follow-up #{loop_id} done.",
        "cb_unsupported_app": "Unsupported app.",
        "cb_starting_signin": "Starting {label} sign-in…",
        "cb_opening_apps": "Opening apps menu…",
        "cb_choose_tz": "Choose your timezone…",
        "cb_undoing": "Undoing last change…",
        "cb_loading_summary": "Loading today's summary…",
        "cb_checking_loops": "Checking follow-ups…",
        "cb_syncing_apps": "Syncing connected apps…",
        "cb_saving_brain": "Saving to Brain…",
        "cb_cleaning_brain": "Cleaning up Brain Health…",
        "cb_unknown_action": "Unknown action.",
        "cb_dispatch_fallback": 'Tap couldn\'t go through automatically right now. Just reply `"{prompt}"` and I\'ll do it right away.',
        "prompt_save_to_brain": "Yes, please save that to my Tuik Brain.",
        "prompt_cleanup_brain": "Clean these up",
        "rm_forget_err": "Couldn't archive that note: {err}",
        "rm_forget_done": "🗑 Archived **{title}** (reversible anytime with /revert or /undo).",
        "rm_clean_err": "Couldn't clean your brain: {err}",
        "rm_clean_already": "✨ Your brain is already clean, nothing to archive.",
        "rm_clean_done": "🧹 Cleaned your brain: archived **{n}** note(s) and closed **{loops}** open follow-up(s) to archive (items remain restorable).",
        "rm_disconnect_err": "Couldn't disconnect {prov}: {err}",
        "rm_disconnect_done": "🔌 Disconnected **{prov}** ({label}).",
        "rm_cat_err": "Couldn't remove category **{cat}**: {err}",
        "rm_cat_done": "🗂 Removed category **{cat}**.",
        "rm_loop_err": "Couldn't remove follow-up: {err}",
        "rm_loop_done": "🗑 Removed follow-up **{target}**.",
        "rm_unsupported": "Unsupported removal request.",
    },
    "es-ES": {
        "welcome_back": (
            "🧠 **¡Hola, bienvenido de nuevo a tu Segundo Cerebro!**\n\n"
            "Envía una nota, mantén pulsado el micrófono para una nota de voz, reenvía una captura o pregunta por cualquier cosa que hayas guardado antes. "
            "Lo organizaré y haré seguimiento de tus tareas pendientes automáticamente.\n\n"
            "¿Quieres conectar Gmail, Calendar, Notion o Slack, o ver un resumen rápido? Pídemelo con total naturalidad (o escribe /help para ver los atajos)."
        ),
        "welcome_starter": (
            "🧠 **¡Hola, bienvenido a tu Segundo Cerebro!**\n\n"
            "Estoy aquí para recordar todo lo que no quieres llevar en la cabeza, desde notas de voz rápidas y reuniones hasta capturas, contactos y seguimientos pendientes.\n\n"
            "Escríbeme como si te enviaras un mensaje a ti mismo o pulsa uno de los accesos rápidos de abajo."
        ),
        "help_text": (
            "🧠 **Atajos de Tuik Brain**\n\n"
            "Siempre puedes hablarme con normalidad. Si prefieres comandos rápidos, aquí tienes los disponibles:\n"
            "• /new: Empezar una conversación nueva\n"
            "• /summary: Resumen diario de notas sincronizadas, reuniones y seguimientos\n"
            "• /search: Buscar notas, reuniones, contactos e imágenes\n"
            "• /loops: Ver tus compromisos y seguimientos abiertos\n"
            "• /reminders: Ver, pausar o eliminar tus recordatorios personales (hasta 5)\n"
            "• /revert: Deshacer el último guardado, edición, archivo o cambio (alias: /undo)\n"
            "• /sync: Sincronizar ahora tus aplicaciones y notas conectadas\n"
            "• /customize: Ver o personalizar las categorías de tu cerebro\n"
            "• /connect: Conectar Granola, Notion, Fireflies, Google, Outlook, Slack y más\n"
            "• /labels: Ver o renombrar etiquetas de tus cuentas conectadas\n"
            "• /credits: Ver el gasto diario, semanal o mensual y tu saldo de OpenRouter (alias: /billing)\n"
            "• /keys: Ver, añadir o actualizar tus claves de proveedor"
        ),
        "unknown_command": "Ese comando no se usa aquí. Envía /help para ver tus atajos de Tuik Brain.",
        "voice_starter_prompt": (
            "🎙️ Mantén pulsado el micrófono ahora mismo y cuéntame algo que tengas en mente. "
            "Lo transcribiré, extraeré los seguimientos pendientes y lo guardaré por ti."
        ),
        "new_session_prefix": "✨ **Nueva conversación iniciada",
        "new_session_header": "✨ **Nueva conversación iniciada**",
        "new_session_header_titled": "✨ **Nueva conversación iniciada: {title}**",
        "new_session_body": (
            "Tus notas guardadas, reuniones, contactos y recordatorios siguen intactos.\n\n"
            "Envía una nota, nota de voz, foto o pregunta cuando quieras."
        ),
        "stopped": "⏹️ Detenido.",
        "white_label_deflection": (
            "Soy tu asistente de Tuik Brain, pensado para ayudarte a capturar, organizar, conectar y recordar "
            "tus notas, reuniones, seguimientos, contactos y archivos."
        ),
        "credits_openrouter": (
            "💳 **Necesitas créditos de IA**\n\n"
            "Se han agotado tus créditos de OpenRouter o has alcanzado tu límite de gasto. Recarga saldo o amplía el límite e inténtalo de nuevo:\n"
            "• [Recargar OpenRouter]({or_topup})\n"
            "• [Claves de OpenRouter]({or_keys})"
        ),
        "credits_composio": (
            "💳 **Necesitas créditos de integraciones**\n\n"
            "Se han agotado tus créditos de integración de aplicaciones. Recarga tu plan de Composio e inténtalo de nuevo:\n"
            "• [Gestionar facturación de Composio]({composio_topup})"
        ),
        "credits_treg": (
            "💳 **Necesitas créditos de investigación web**\n\n"
            "Se han agotado tus créditos de investigación (treg.to). Recarga saldo e inténtalo de nuevo:\n"
            "• [Recargar treg.to]({treg_topup})"
        ),
        "key_issue_openrouter": (
            "🔑 **Problema con la clave de OpenRouter**\n\n"
            "Tu clave de OpenRouter parece inválida, caducada o revocada. Revísala (o actualízala con /keys) e inténtalo de nuevo:\n"
            "• [Claves de OpenRouter]({or_keys})"
        ),
        "rate_limited": "⏳ El servicio tiene un límite temporal de solicitudes ahora mismo. Espera unos segundos y vuelve a enviarlo.",
        "snag_temp": (
            "Ha ocurrido un pequeño contratiempo temporal de mi lado y no se ha perdido nada. "
            "Inténtalo de nuevo en un momento o dime qué necesitas y lo reviso enseguida."
        ),
        "snag_cli": "No se pudo completar justo ahora, pero no se ha perdido nada. Inténtalo de nuevo en un momento.",
        "network_busy": "El servicio está temporalmente ocupado o inaccesible. Inténtalo de nuevo en un momento.",
        "generic_error": "Algo ha fallado justo ahora. Inténtalo de nuevo en un momento.",
        "tap_button_link": "Pulsa el botón de abajo para abrir el enlace.",
        "fallback_steps": (
            "⏳ Revisando tu cerebro…",
            "🔎 Recuperando notas y contexto reciente…",
            "✍️ Preparando la respuesta…",
        ),
        "tool_phases": {
            "brain_search": "🔎 Buscando en tus notas guardadas…",
            "brain_remember": "🧠 Guardando en tu Segundo Cerebro…",
            "brain_capture_voice": "🎙️ Guardando tu nota de voz…",
            "brain_digest": "📋 Resumiendo tu Segundo Cerebro…",
            "brain_ingest": "🔄 Sincronizando tus aplicaciones conectadas…",
            "brain_think": "💡 Conectando ideas entre tus notas…",
            "brain_lookup_contact": "🕵️ Buscando detalles del contacto…",
            "brain_enrich": "✨ Completando el perfil del contacto…",
            "brain_enrichment_candidates": "🔎 Revisando contactos listos para investigar…",
            "brain_weekly_review": "📋 Preparando tu revisión semanal…",
            "brain_dream": "🧩 Organizando y enlazando notas recientes…",
            "brain_connections": "🔌 Comprobando tus aplicaciones conectadas…",
            "brain_connect": "🔗 Preparando el inicio de sesión…",
            "brain_disconnect": "🔌 Actualizando tu conexión…",
            "brain_rename_account": "🏷️ Actualizando la etiqueta de la cuenta…",
            "brain_loops": "✅ Revisando tus seguimientos pendientes…",
            "brain_edit": "✏️ Actualizando tu nota…",
            "brain_append": "✏️ Añadiendo información a tu nota…",
            "brain_get": "📄 Abriendo tu nota guardada…",
            "brain_list": "📚 Listando tus notas guardadas…",
            "brain_graph": "🕸️ Buscando conexiones entre tus notas…",
            "brain_link": "🔗 Enlazando notas…",
            "brain_customize": "🧩 Actualizando tus categorías…",
            "brain_undo": "↩️ Deshaciendo tu último cambio…",
            "brain_restore": "♻️ Restaurando tu nota…",
            "brain_email_action": "📧 Preparando la vista previa del correo…",
            "brain_calendar_action": "📅 Preparando el cambio en tu calendario…",
            "brain_crm_action": "🤝 Preparando la actualización en HubSpot…",
            "brain_task_action": "✅ Preparando tu tarea en ClickUp…",
            "brain_slack_action": "💬 Preparando tu mensaje de Slack…",
            "brain_notion_action": "📝 Preparando tu actualización en Notion…",
            "brain_drive_action": "📁 Preparando tu cambio en Google Drive…",
            "web_search": "🌐 Buscando en la web…",
            "web_extract": "🌐 Leyendo el contenido de la página…",
            "vision_analyze": "👁️ Analizando tu imagen…",
            "image_generate": "🎨 Creando tu imagen…",
        },
        "heartbeat_default_stem": "🧠 Revisando tu cerebro",
        "heartbeat_short": "{stem} (sigo en ello, espera un momento)…",
        "heartbeat_long": "{stem} ({elapsed} transcurridos, sigo en ello)…",
        "btn_starter_connect": "🔗 Conectar Gmail y Calendar",
        "btn_starter_voice": "🎙️ Probar nota de voz de 10 s",
        "btn_starter_tz": "🌍 Elegir mi zona horaria",
        "btn_connect_apps": "🔗 Conectar apps",
        "btn_edit_labels": "✏️ Editar etiquetas",
        "btn_sync_now": "🔄 Sincronizar ahora",
        "btn_back_apps": "⬅️ Volver a apps conectadas",
        "btn_cancel": "✖️ Cancelar",
        "btn_edit_another_label": "✏️ Editar otra etiqueta",
        "btn_back_to_apps": "🔌 Volver a apps",
        "btn_custom_tz": "✏️ Ciudad / UTC personalizada",
        "btn_done_prefix": "✅ Hecho: ",
        "btn_pause_prefix": "⏸️ Pausar ",
        "btn_resume_prefix": "▶️ Reanudar ",
        "btn_remove": "🗑 Eliminar",
        "btn_prev": "⬅️ Anterior",
        "btn_next": "Siguiente ➡️",
        "btn_more": "Más ➡️",
        "btn_back": "⬅️ Atrás",
        "btn_reconnect": "🔗 Reconectar",
        "btn_reconnect_app": "🔗 Reconectar {label}",
        "btn_topup_openrouter": "💳 Recargar OpenRouter",
        "btn_topup_composio": "💳 Recargar Composio",
        "btn_topup_treg": "💳 Recargar treg.to",
        "act_save_to_brain": "💾 Guardar en Brain",
        "act_discard_save": "✖️ No guardar",
        "act_clean_these_up": "🧹 Limpiar esto",
        "act_open_follow_ups": "✅ Seguimientos",
        "act_todays_summary": "📋 Resumen de hoy",
        "act_sync_now": "🔄 Sincronizar ahora",
        "act_check_connections": "🔌 Revisar apps",
        "act_edit_labels": "✏️ Editar etiquetas",
        "act_undo_last": "↩️ Deshacer",
        "url_connect_app": "🔗 Conectar {label}",
        "url_billing_openrouter": "💳 Recargar OpenRouter",
        "url_keys_openrouter": "🔑 Claves OpenRouter",
        "url_billing_composio": "💳 Facturación Composio",
        "url_keys_composio": "🔑 Claves Composio",
        "url_billing_treg": "💳 Recargar treg.to",
        "url_sign_in": "🔗 Iniciar sesión",
        "url_open_link": "🔗 Abrir enlace",
        "repl_use_below": "Usa el botón de abajo",
        "repl_the_below": "el botón de abajo",
        "repl_via_below": "con el botón de abajo",
        "tz_picker": (
            "🌍 **Elige tu zona horaria**\n\n"
            "Selecciona tu región abajo para que los resúmenes diarios y recordatorios lleguen a tu hora local:"
        ),
        "tz_custom_prompt": (
            "🌍 **Introduce tu zona horaria**\n\n"
            "Envía tu ciudad, nombre de región o desfase UTC en el siguiente mensaje, por ejemplo:\n"
            "• `Madrid`, `Londres`, `Nueva York`, `Berlín`, `Dubái`, `Tokio`\n"
            "• `Europe/Madrid`, `America/New_York`, `UTC+1` o `UTC-5`\n\n"
            "O pulsa Cancelar para mantener tu horario actual."
        ),
        "tz_updated_header": "✅ **Zona horaria actualizada**",
        "tz_updated_count": "Se han actualizado {count} programaciones a **{tz}**.",
        "tz_updated_saved": "Guardado **{tz}** para tus recordatorios y resúmenes.",
        "tz_updated_tail": "Tu resumen diario y recordatorios llegarán ahora en tu hora local.",
        "tz_cancelled": "👍 Cancelado, la zona horaria no ha cambiado.",
        "tz_unrecognized": (
            "⚠️ No pude reconocer esa zona horaria. Prueba con una ciudad como `Madrid` o `Nueva York`, "
            "un nombre de región como `Europe/Madrid`, o `UTC+1` (o escribe `cancelar`)."
        ),
        "tz_invalid_err": "Zona horaria no reconocida.",
        "tz_save_err": "No se pudo guardar tu zona horaria ahora mismo. Inténtalo de nuevo en un momento.",
        "oauth_cancelled": "👍 Sin problema, configuración de **{label}** cancelada.",
        "label_cancelled": "👍 Cancelado, la etiqueta de la cuenta no ha cambiado.",
        "search_usage": "🔍 Uso: `/search <tema, persona, empresa o reunión>`",
        "search_results_header": "🔍 **Resultados de búsqueda para '{query}':**\n",
        "search_no_match_prefix": "🔍 **No hay notas guardadas que coincidan con ",
        "search_no_match": (
            "🔍 **No hay notas guardadas que coincidan con '{query}'**\n\n"
            "Envíame una nota rápida o nota de voz para guardarla, "
            "o pulsa **Conectar apps** abajo para sincronizar tus herramientas."
        ),
        "summary_header": "🧠 **Resumen de hoy en tu Cerebro**\n",
        "summary_saved_notes": "📚 **Notas guardadas:** {total}",
        "summary_no_loops": "\n✅ No tienes seguimientos abiertos ahora mismo.",
        "summary_open_loops": "\n✅ **Seguimientos abiertos ({count}):**",
        "summary_error": "⚠️ No se pudo cargar el resumen diario: {err}",
        "loops_caught_up": "✅ Estás al día, no tienes seguimientos pendientes.",
        "loops_header_prefix": "✅ **Seguimientos abiertos",
        "loops_header": "✅ **Seguimientos abiertos ({count}):**\n",
        "loops_mine": "🤝 **Tus compromisos**",
        "loops_theirs": "⏳ **Pendiente de otros**",
        "loops_tap_hint": "\nPulsa un botón abajo para marcar uno como hecho, o dime cuál ya terminaste.",
        "loops_dismiss_hint": "⚠️ Dime qué número de seguimiento quieres eliminar (envía /loops para ver tu lista).",
        "loops_dismiss_bad_id": "⚠️ Indica el número del seguimiento de tu lista de /loops.",
        "loops_confirm_header": "⚠️ **Confirmar eliminación de seguimiento**",
        "loops_confirm_body": (
            "⚠️ **Confirmar eliminación de seguimiento**\n\n"
            "¿Eliminar el seguimiento **#{lid}**{title_part}?\n"
            "Pulsa **Aprobar** abajo para confirmar o **Cancelar** para mantenerlo."
        ),
        "loops_updated": "✅ Seguimiento #{loop_id} actualizado.",
        "loops_update_err": "⚠️ No se pudo actualizar el seguimiento: {err}",
        "loops_load_err": "⚠️ No se pudieron cargar los seguimientos: {err}",
        "undo_done_target": "↩️ Deshecho {action} en **{target}**.",
        "undo_done_generic": "↩️ Revertido tu último cambio ({action}).",
        "customize_hint": (
            "Dime con palabras normales cómo quieres personalizar tu Cerebro "
            "(por ejemplo: `Añade una categoría llamada Ventas`, `Vincula ventas con empresas` o `Haz las notas de voz breves`)."
        ),
        "customize_header": "🧩 **Tus categorías de Tuik Brain:**\n",
        "customize_add_example": "\nAñade una categoría cuando quieras diciendo: `Añade una categoría llamada Ventas para seguir fase, importe y responsable`.",
        "customize_err": "⚠️ No se pudieron cargar las categorías: {err}",
        "connect_header_connected": "🔌 **Aplicaciones y cuentas conectadas**\n",
        "connect_header_short": "🔌 **Conectar una aplicación**\n",
        "connect_none_yet": "*Todavía no hay aplicaciones externas conectadas.*\n",
        "connect_add_more": "➕ **Conectar una app o añadir otra cuenta**\n",
        "connect_connected_word": "Conectada",
        "connect_count_note": " ({count} conectadas)",
        "connect_label_prefix": " · etiqueta: **{alias}**",
        "connect_no_label": " · *sin etiqueta todavía*",
        "connect_status_pending": " ⏳ *inicio de sesión pendiente*",
        "connect_status_expired": " ⚠️ *sesión caducada*",
        "connect_status_pending_short": " ⏳ *pendiente*",
        "connect_status_expired_short": " ⚠️ *caducada*",
        "connect_footer_hint": (
            "\nPulsa una aplicación abajo para conectarla en 1 toque (o escribe `/connect <nombre> <etiqueta>`, p. ej. `/connect gmail Trabajo`, o `/labels`)."
        ),
        "labels_header": "✏️ **Editar etiquetas de cuentas**",
        "labels_empty": (
            "✏️ **Editar etiquetas de cuentas**\n\n"
            "Aún no hay cuentas conectadas con etiquetas editables. Usa `/connect` primero para vincular Gmail, Google Calendar u otra app."
        ),
        "labels_pick_prompt": "Pulsa una cuenta abajo para añadir o cambiar su etiqueta:\n",
        "labels_footer_hint": "\n*(O escribe `/labels <número> <nueva etiqueta>`, p. ej. `/labels 4 Personal`.)*",
        "label_rename_prefix": "✏️ **Renombrar ",
        "label_rename_body": (
            "✏️ **Renombrar cuenta de {emoji} {app_label}**\n\n"
            "**Cuenta:** {ident}\n"
            "**Etiqueta actual:** {cur_txt}\n\n"
            "Envía la nueva etiqueta en tu próximo mensaje (por ejemplo `Personal`, `Trabajo` o `Cliente Acme`), o pulsa Cancelar."
        ),
        "label_rename_none": "*ninguna*",
        "label_updated_header": "✅ **Etiqueta de cuenta actualizada**",
        "label_updated_body": (
            "✅ **Etiqueta de cuenta actualizada**\n\n"
            "{emoji} **{app_label}**: {ident}\n"
            "**Nueva etiqueta:** **{alias}**"
        ),
        "label_empty_err": "⚠️ Indica una etiqueta no vacía.",
        "label_missing_err": "⚠️ No pude identificar qué cuenta renombrar. Pulsa `/labels` para elegir una cuenta otra vez.",
        "label_update_err": "⚠️ No se pudo actualizar la etiqueta: {err}",
        "labels_load_err": "⚠️ No se pudieron cargar las cuentas conectadas: {err}",
        "connect_start_err": "⚠️ No se pudo iniciar la conexión de **{label}**: {err}",
        "connect_already_connected": "✅ **{label}** está conectada{acct}. Sincronizando novedades en segundo plano.",
        "connect_redirect_flow": (
            "🔗 **Conectar {label}**\n\n"
            "[Pulsa aquí para iniciar sesión]({url})\n\n"
            "1. Pulsa el botón de abajo y aprueba el acceso en tu navegador.\n"
            "2. Tu navegador abrirá una dirección local de confirmación (no cargará ninguna página, es lo normal).\n"
            "3. Copia esa dirección completa de la barra del navegador y pégala aquí en el chat para terminar."
            "{key_hint}"
        ),
        "connect_redirect_key_hint": "\n\n*(O pega directamente una clave API de {label} aquí si lo prefieres.)*",
        "connect_oneclick_flow": (
            "🔗 **Conectar {label}**\n\n"
            "[Pulsa aquí para iniciar sesión]({url})\n\n"
            "Pulsa el botón de abajo para iniciar sesión. Cuando apruebes el acceso puedes cerrar la pestaña y se activará automáticamente. "
            "El botón es válido unos 10 minutos."
        ),
        "connect_multi_header": "🔗 **Conectar {label}**\n",
        "connect_multi_link": "• **{sub_label}:** [Pulsa aquí para iniciar sesión]({sub_url})",
        "connect_multi_footer": "\nPulsa cada enlace para iniciar sesión. Al aprobarlo, se activará automáticamente.",
        "connect_status_info": "ℹ️ **{label}:** {status}. Usa `/connect` para revisar el estado o intentarlo de nuevo.",
        "connect_no_link_err": "ℹ️ **{label}:** No se pudo generar un enlace de inicio de sesión ahora. Prueba `/connect` en un momento.",
        "connect_bad_redirect": "⚠️ Ese enlace de confirmación no corresponde a una app compatible. Prueba `/connect` de nuevo.",
        "connect_auth_failed": "⚠️ No se completó la autorización de **{label}** ({desc}). Ejecuta `/connect {prov}` para reintentar.",
        "connect_finish_err": "⚠️ No se pudo terminar el inicio de sesión de **{label}**: {err}",
        "sync_complete_indexed": "🔄 **¡Sincronización completa!** {count} nota(s) actualizada(s).",
        "sync_complete_added": "🔄 **¡Sincronización completa!** {count} nota(s) nueva(s) importada(s).",
        "sync_default_done": "Sincronización completada.",
        "sync_failed": "⚠️ Error al sincronizar: {err}",
        "sync_issues_prefix": "⚠️ **Sincronización completada con incidencias",
        "sync_issues_footer": "\nPulsa un botón abajo para reconectar o recargar saldo.",
        "sync_issue_auth_app": "**{label}** necesita que vuelvas a iniciar sesión.",
        "sync_issue_auth_generic": "Una o más apps conectadas necesitan que vuelvas a iniciar sesión.",
        "sync_issue_err_app": "**{label}** no se pudo sincronizar ({err}).",
        "sync_issue_err_generic": "Incidencia de sincronización: {err}",
        "sync_credits_openrouter": "Saldo bajo en OpenRouter. Recarga para reanudar la indexación.",
        "sync_credits_treg": "Saldo bajo en treg.to. Recarga para reanudar la investigación web.",
        "sync_credits_composio": "Saldo bajo en Composio. Recarga para reanudar la sincronización.",
        "reminders_header_prefix": "⏰ **Recordatorios programados**",
        "reminders_empty": (
            "⏰ **Recordatorios programados** (0/{max_crons} activos)\n\n"
            "Todavía no tienes recordatorios personales.\n"
            'Pídelo con normalidad, por ejemplo: *"Cada viernes a las 9:00 envíame un resumen de mis seguimientos pendientes"*.'
        ),
        "reminders_header": "⏰ **Recordatorios programados** ({active}/{max_crons} activos · {total} en total)\n",
        "reminders_status_active": "Activo",
        "reminders_status_paused": "Pausado",
        "reminders_tap_hint": "\nPulsa un botón abajo para pausar, reanudar o eliminar un recordatorio.",
        "rem_not_found": "No se encontró ese recordatorio.",
        "rem_system_locked": "Las sincronizaciones automáticas integradas no se pueden modificar aquí.",
        "rem_paused": "⏸️ Pausado **{name}**.",
        "rem_max_active": "Ya tienes {max_crons}/{max_crons} recordatorios activos.",
        "rem_resumed": "▶️ Reanudado **{name}**.",
        "rem_removed": "🗑 Eliminado **{name}**.",
        "rem_unsupported": "Acción de recordatorio no compatible.",
        "rem_write_err": "No se pudieron actualizar los recordatorios ahora mismo. Inténtalo en un momento.",
        "rem_confirm_body": "⚠️ **Confirmar eliminación de recordatorio**\n\n¿Eliminar el recordatorio **{name}**?",
        "rem_confirm_toast": "Confirma la eliminación del recordatorio.",
        "cb_not_authorized": "No autorizado.",
        "cb_cancelled": "Cancelado.",
        "cb_cancelled_removal": "👍 Cancelado, no se ha eliminado nada.",
        "cb_cancelled_action": "👍 Cancelado, no se envió ni modificó nada.",
        "cb_already_expired": "👍 Ya había caducado o se canceló, no se modificó nada.",
        "cb_expired_confirm": "La confirmación ha caducado. Vuelve a pedirlo si aún quieres continuar.",
        "cb_error": "Algo ha fallado. Inténtalo de nuevo.",
        "cb_not_saved": "No guardado.",
        "cb_executing": "Ejecutando acción aprobada…",
        "cb_action_done": "✅ Hecho: **{summary}**",
        "cb_action_failed": "⚠️ No se pudo completar esa acción: {err}",
        "cb_loading_accounts": "Cargando cuentas conectadas…",
        "cb_accounts_refreshed": "Lista de cuentas caducada, actualizando.",
        "cb_renaming_app": "Renombrando {label}",
        "cb_invalid_loop": "Número de seguimiento no válido.",
        "cb_marked_done": "¡Seguimiento #{loop_id} completado!",
        "cb_marked_done_msg": "✅ Seguimiento #{loop_id} marcado como hecho.",
        "cb_unsupported_app": "Aplicación no compatible.",
        "cb_starting_signin": "Iniciando sesión en {label}…",
        "cb_opening_apps": "Abriendo menú de apps…",
        "cb_choose_tz": "Elige tu zona horaria…",
        "cb_undoing": "Deshaciendo el último cambio…",
        "cb_loading_summary": "Cargando el resumen de hoy…",
        "cb_checking_loops": "Revisando seguimientos…",
        "cb_syncing_apps": "Sincronizando apps conectadas…",
        "cb_saving_brain": "Guardando en tu Cerebro…",
        "cb_cleaning_brain": "Limpiando tu Cerebro…",
        "cb_unknown_action": "Acción desconocida.",
        "cb_dispatch_fallback": 'No se pudo enviar automáticamente ahora mismo. Responde `"{prompt}"` y lo hago al instante.',
        "prompt_save_to_brain": "Sí, por favor guarda eso en mi Tuik Brain.",
        "prompt_cleanup_brain": "Limpia estos elementos",
        "rm_forget_err": "No se pudo archivar esa nota: {err}",
        "rm_forget_done": "🗑 Archivada **{title}** (reversible con /revert o /undo).",
        "rm_clean_err": "No se pudo limpiar tu cerebro: {err}",
        "rm_clean_already": "✨ Tu cerebro ya está limpio, no hay nada que archivar.",
        "rm_clean_done": "🧹 Cerebro limpiado: se archivaron **{n}** nota(s) y se cerraron **{loops}** seguimiento(s) abierto(s) en el archivo (restaurables).",
        "rm_disconnect_err": "No se pudo desconectar {prov}: {err}",
        "rm_disconnect_done": "🔌 Desconectada **{prov}** ({label}).",
        "rm_cat_err": "No se pudo eliminar la categoría **{cat}**: {err}",
        "rm_cat_done": "🗂 Categoría **{cat}** eliminada.",
        "rm_loop_err": "No se pudo eliminar el seguimiento: {err}",
        "rm_loop_done": "🗑 Seguimiento **{target}** eliminado.",
        "rm_unsupported": "Solicitud de eliminación no compatible.",
    },
    "fr-FR": {
        "welcome_back": (
            "🧠 **Bonjour, ravi de vous retrouver dans votre Second Cerveau !**\n\n"
            "Envoyez une note, maintenez le micro pour une note vocale, transférez une capture d'écran ou posez une question sur ce que vous avez enregistré. "
            "J'organise tout et je suis vos actions en cours automatiquement.\n\n"
            "Envie de connecter Gmail, Calendar, Notion ou Slack, ou d'obtenir un rapide résumé ? Demandez simplement en langage naturel (ou tapez /help pour les raccourcis)."
        ),
        "welcome_starter": (
            "🧠 **Bonjour, bienvenue dans votre Second Cerveau !**\n\n"
            "Je suis là pour retenir tout ce que vous ne voulez pas garder en tête : notes vocales, comptes rendus de réunion, captures d'écran, contacts et suivis en cours.\n\n"
            "Écrivez-moi simplement comme vous vous enverriez un message, ou appuyez sur un raccourci ci-dessous."
        ),
        "help_text": (
            "🧠 **Raccourcis Tuik Brain**\n\n"
            "Vous pouvez toujours me parler naturellement. Si vous aimez les commandes rapides, voici celles disponibles :\n"
            "• /new : Démarrer une nouvelle conversation\n"
            "• /summary : Résumé quotidien des notes synchronisées, réunions et suivis\n"
            "• /search : Rechercher dans vos notes, réunions, contacts et images\n"
            "• /loops : Voir vos engagements et suivis ouverts\n"
            "• /reminders : Voir, mettre en pause ou supprimer vos rappels personnels (jusqu'à 5)\n"
            "• /revert : Annuler le dernier enregistrement, édition, archivage ou suivi (alias : /undo)\n"
            "• /sync : Synchroniser vos applications et notes connectées maintenant\n"
            "• /customize : Voir ou personnaliser les catégories de votre cerveau\n"
            "• /connect : Connecter Granola, Notion, Fireflies, Google, Outlook, Slack et plus\n"
            "• /labels : Voir ou renommer les libellés de vos comptes connectés\n"
            "• /credits : Voir vos dépenses quotidiennes, hebdomadaires ou mensuelles et la facturation OpenRouter (alias : /billing)\n"
            "• /keys : Voir, ajouter ou mettre à jour vos clés de fournisseur"
        ),
        "unknown_command": "Cette commande n'est pas utilisée ici. Envoyez /help pour voir vos raccourcis Tuik Brain.",
        "voice_starter_prompt": (
            "🎙️ Maintenez le bouton micro maintenant et dites-moi une chose que vous avez en tête. "
            "Je la transcris, j'en extrais les suivis et je l'enregistre pour vous."
        ),
        "new_session_prefix": "✨ **Nouvelle conversation démarrée",
        "new_session_header": "✨ **Nouvelle conversation démarrée**",
        "new_session_header_titled": "✨ **Nouvelle conversation démarrée : {title}**",
        "new_session_body": (
            "Vos notes enregistrées, réunions, contacts et rappels sont toujours bien en place.\n\n"
            "Envoyez une note, une note vocale, une photo ou une question quand vous voulez."
        ),
        "stopped": "⏹️ Arrêté.",
        "white_label_deflection": (
            "Je suis votre assistant Tuik Brain, conçu pour vous aider à capturer, organiser, relier et retrouver "
            "vos notes, réunions, suivis, contacts et médias."
        ),
        "credits_openrouter": (
            "💳 **Crédits IA requis**\n\n"
            "Vos crédits sur OpenRouter sont épuisés ou ont atteint leur plafond. Ajoutez des crédits ou relevez la limite, puis réessayez :\n"
            "• [Recharger OpenRouter]({or_topup})\n"
            "• [Clés OpenRouter]({or_keys})"
        ),
        "credits_composio": (
            "💳 **Crédits d'intégration requis**\n\n"
            "Vos crédits d'intégration d'applications sont épuisés. Rechargez votre forfait Composio puis réessayez :\n"
            "• [Gérer la facturation Composio]({composio_topup})"
        ),
        "credits_treg": (
            "💳 **Crédits de recherche web requis**\n\n"
            "Vos crédits de recherche web (treg.to) sont épuisés. Rechargez puis réessayez :\n"
            "• [Recharger treg.to]({treg_topup})"
        ),
        "key_issue_openrouter": (
            "🔑 **Problème de clé OpenRouter**\n\n"
            "Votre clé OpenRouter semble invalide, expirée ou révoquée. Vérifiez-la (ou mettez-la à jour avec /keys) puis réessayez :\n"
            "• [Clés OpenRouter]({or_keys})"
        ),
        "rate_limited": "⏳ Le service atteint temporairement sa limite de requêtes. Patientez quelques secondes et renvoyez votre message.",
        "snag_temp": (
            "Un petit souci temporaire est survenu de mon côté, et rien n'a été perdu. "
            "Réessayez dans un instant ou dites-moi ce qu'il vous faut."
        ),
        "snag_cli": "Cela n'a pas abouti correctement à l'instant, mais rien n'a été perdu. Réessayez dans un moment.",
        "network_busy": "Le service est momentanément indisponible ou occupé. Réessayez dans un instant.",
        "generic_error": "Un problème est survenu à l'instant. Réessayez dans un moment.",
        "tap_button_link": "Appuyez sur le bouton ci-dessous pour ouvrir le lien.",
        "fallback_steps": (
            "⏳ Consultation de votre cerveau…",
            "🔎 Récupération des notes et du contexte récent…",
            "✍️ Rédaction de la réponse…",
        ),
        "tool_phases": {
            "brain_search": "🔎 Recherche dans vos notes enregistrées…",
            "brain_remember": "🧠 Enregistrement dans votre Second Cerveau…",
            "brain_capture_voice": "🎙️ Enregistrement de votre note vocale…",
            "brain_digest": "📋 Résumé de votre Second Cerveau…",
            "brain_ingest": "🔄 Synchronisation de vos applications connectées…",
            "brain_think": "💡 Synthèse des idées dans vos notes…",
            "brain_lookup_contact": "🕵️ Recherche des informations du contact…",
            "brain_enrich": "✨ Enrichissement du profil du contact…",
            "brain_enrichment_candidates": "🔎 Recherche des contacts à enrichir…",
            "brain_weekly_review": "📋 Préparation de votre bilan hebdomadaire…",
            "brain_dream": "🧩 Organisation et liaison des notes récentes…",
            "brain_connections": "🔌 Vérification de vos applications connectées…",
            "brain_connect": "🔗 Préparation de la connexion…",
            "brain_disconnect": "🔌 Mise à jour de votre connexion…",
            "brain_rename_account": "🏷️ Mise à jour du libellé du compte…",
            "brain_loops": "✅ Vérification de vos suivis ouverts…",
            "brain_edit": "✏️ Mise à jour de votre note…",
            "brain_append": "✏️ Ajout à votre note…",
            "brain_get": "📄 Ouverture de votre note…",
            "brain_list": "📚 Liste de vos notes enregistrées…",
            "brain_graph": "🕸️ Recherche de liens entre vos notes…",
            "brain_link": "🔗 Liaison de vos notes…",
            "brain_customize": "🧩 Mise à jour de vos catégories…",
            "brain_undo": "↩️ Annulation de votre dernier changement…",
            "brain_restore": "♻️ Restauration de votre note…",
            "brain_email_action": "📧 Préparation de l'aperçu de votre e-mail…",
            "brain_calendar_action": "📅 Préparation de la mise à jour du calendrier…",
            "brain_crm_action": "🤝 Préparation de la mise à jour HubSpot…",
            "brain_task_action": "✅ Préparation de la tâche ClickUp…",
            "brain_slack_action": "💬 Préparation de votre message Slack…",
            "brain_notion_action": "📝 Préparation de la mise à jour Notion…",
            "brain_drive_action": "📁 Préparation de la mise à jour Google Drive…",
            "web_search": "🌐 Recherche sur le web…",
            "web_extract": "🌐 Lecture de la page web…",
            "vision_analyze": "👁️ Lecture de votre image…",
            "image_generate": "🎨 Création de votre image…",
        },
        "heartbeat_default_stem": "🧠 Consultation de votre cerveau",
        "heartbeat_short": "{stem} (en cours, un instant)…",
        "heartbeat_long": "{stem} ({elapsed} écoulées, toujours en cours)…",
        "btn_starter_connect": "🔗 Connecter Gmail & Calendar",
        "btn_starter_voice": "🎙️ Essayer une note vocale de 10 s",
        "btn_starter_tz": "🌍 Choisir mon fuseau horaire",
        "btn_connect_apps": "🔗 Connecter des apps",
        "btn_edit_labels": "✏️ Modifier les libellés",
        "btn_sync_now": "🔄 Synchroniser maintenant",
        "btn_back_apps": "⬅️ Retour aux apps connectées",
        "btn_cancel": "✖️ Annuler",
        "btn_edit_another_label": "✏️ Modifier un autre libellé",
        "btn_back_to_apps": "🔌 Retour aux apps",
        "btn_custom_tz": "✏️ Ville / UTC personnalisée",
        "btn_done_prefix": "✅ Terminé : ",
        "btn_pause_prefix": "⏸️ Mettre en pause ",
        "btn_resume_prefix": "▶️ Reprendre ",
        "btn_remove": "🗑 Supprimer",
        "btn_prev": "⬅️ Préc.",
        "btn_next": "Suivant ➡️",
        "btn_more": "Plus ➡️",
        "btn_back": "⬅️ Retour",
        "btn_reconnect": "🔗 Reconnecter",
        "btn_reconnect_app": "🔗 Reconnecter {label}",
        "btn_topup_openrouter": "💳 Recharger OpenRouter",
        "btn_topup_composio": "💳 Recharger Composio",
        "btn_topup_treg": "💳 Recharger treg.to",
        "act_save_to_brain": "💾 Enregistrer",
        "act_discard_save": "✖️ Ne pas enregistrer",
        "act_clean_these_up": "🧹 Nettoyer",
        "act_open_follow_ups": "✅ Suivis ouverts",
        "act_todays_summary": "📋 Résumé du jour",
        "act_sync_now": "🔄 Synchroniser",
        "act_check_connections": "🔌 Vérifier les apps",
        "act_edit_labels": "✏️ Modifier les libellés",
        "act_undo_last": "↩️ Annuler",
        "url_connect_app": "🔗 Connecter {label}",
        "url_billing_openrouter": "💳 Recharger OpenRouter",
        "url_keys_openrouter": "🔑 Clés OpenRouter",
        "url_billing_composio": "💳 Facturation Composio",
        "url_keys_composio": "🔑 Clés Composio",
        "url_billing_treg": "💳 Recharger treg.to",
        "url_sign_in": "🔗 Se connecter",
        "url_open_link": "🔗 Ouvrir le lien",
        "repl_use_below": "Utilisez le bouton ci-dessous",
        "repl_the_below": "le bouton ci-dessous",
        "repl_via_below": "via le bouton ci-dessous",
        "tz_picker": (
            "🌍 **Choisissez votre fuseau horaire**\n\n"
            "Sélectionnez votre région ci-dessous pour recevoir vos résumés quotidiens et rappels à l'heure locale :"
        ),
        "tz_custom_prompt": (
            "🌍 **Indiquez votre fuseau horaire**\n\n"
            "Envoyez votre ville, nom de région ou décalage UTC dans votre prochain message, par exemple :\n"
            "• `Paris`, `Londres`, `New York`, `Berlin`, `Dubaï`, `Tokyo`\n"
            "• `Europe/Paris`, `America/Toronto`, `UTC+1` ou `UTC-5`\n\n"
            "Ou appuyez sur Annuler pour conserver votre réglage actuel."
        ),
        "tz_updated_header": "✅ **Fuseau horaire mis à jour**",
        "tz_updated_count": "{count} planification(s) mise(s) à jour sur **{tz}**.",
        "tz_updated_saved": "**{tz}** enregistré pour vos planifications.",
        "tz_updated_tail": "Votre résumé quotidien et vos rappels arriveront désormais à votre heure locale.",
        "tz_cancelled": "👍 Annulé, fuseau horaire inchangé.",
        "tz_unrecognized": (
            "⚠️ Je n'ai pas reconnu ce fuseau horaire. Essayez une grande ville comme `Paris` ou `New York`, "
            "un nom de région comme `Europe/Paris`, ou `UTC+1` (ou écrivez `annuler`)."
        ),
        "tz_invalid_err": "Fuseau horaire non reconnu.",
        "tz_save_err": "Impossible d'enregistrer votre fuseau horaire pour le moment. Réessayez dans un instant.",
        "oauth_cancelled": "👍 Pas de souci, configuration de **{label}** annulée.",
        "label_cancelled": "👍 Annulé, le libellé du compte n'a pas changé.",
        "search_usage": "🔍 Utilisation : `/search <sujet, personne, entreprise ou réunion>`",
        "search_results_header": "🔍 **Résultats de recherche pour '{query}' :**\n",
        "search_no_match_prefix": "🔍 **Aucune note enregistrée ne correspond à ",
        "search_no_match": (
            "🔍 **Aucune note enregistrée ne correspond à '{query}'**\n\n"
            "Envoyez-moi une note rapide ou une note vocale pour l'enregistrer, "
            "ou appuyez sur **Connecter des apps** ci-dessous pour synchroniser vos outils."
        ),
        "summary_header": "🧠 **Résumé du jour de votre Cerveau**\n",
        "summary_saved_notes": "📚 **Notes enregistrées :** {total}",
        "summary_no_loops": "\n✅ Aucun suivi ouvert pour le moment.",
        "summary_open_loops": "\n✅ **Suivis ouverts ({count}) :**",
        "summary_error": "⚠️ Impossible de charger le résumé quotidien : {err}",
        "loops_caught_up": "✅ Vous êtes à jour, aucun suivi en attente !",
        "loops_header_prefix": "✅ **Suivis ouverts",
        "loops_header": "✅ **Suivis ouverts ({count}) :**\n",
        "loops_mine": "🤝 **Vos engagements**",
        "loops_theirs": "⏳ **En attente des autres**",
        "loops_tap_hint": "\nAppuyez sur un bouton ci-dessous pour en marquer un comme terminé, ou dites-moi lequel vous avez fini.",
        "loops_dismiss_hint": "⚠️ Dites-moi quel numéro de suivi vous souhaitez supprimer (envoyez /loops pour voir votre liste).",
        "loops_dismiss_bad_id": "⚠️ Indiquez le numéro du suivi figurant dans votre liste /loops.",
        "loops_confirm_header": "⚠️ **Confirmer la suppression du suivi**",
        "loops_confirm_body": (
            "⚠️ **Confirmer la suppression du suivi**\n\n"
            "Supprimer le suivi **#{lid}**{title_part} ?\n"
            "Appuyez sur **Approuver** ci-dessous pour confirmer ou sur **Annuler** pour le conserver."
        ),
        "loops_updated": "✅ Suivi #{loop_id} mis à jour.",
        "loops_update_err": "⚠️ Impossible de mettre à jour le suivi : {err}",
        "loops_load_err": "⚠️ Impossible de charger les suivis : {err}",
        "undo_done_target": "↩️ Annulé ({action}) pour **{target}**.",
        "undo_done_generic": "↩️ Dernière modification annulée ({action}).",
        "customize_hint": (
            "Dites-moi en langage naturel comment personnaliser votre Cerveau "
            "(par exemple : `Ajoute une catégorie Affaires`, `Relie les affaires aux entreprises` ou `Garde les notes vocales courtes`)."
        ),
        "customize_header": "🧩 **Vos catégories Tuik Brain :**\n",
        "customize_add_example": "\nAjoutez une catégorie à tout moment en disant : `Ajoute une catégorie Affaires pour suivre l'étape, le montant et le responsable`.",
        "customize_err": "⚠️ Impossible de charger les catégories : {err}",
        "connect_header_connected": "🔌 **Applications et comptes connectés**\n",
        "connect_header_short": "🔌 **Connecter une application**\n",
        "connect_none_yet": "*Aucune application externe connectée pour le moment.*\n",
        "connect_add_more": "➕ **Connecter une app ou ajouter un autre compte**\n",
        "connect_connected_word": "Connectée",
        "connect_count_note": " ({count} connectés)",
        "connect_label_prefix": " · libellé : **{alias}**",
        "connect_no_label": " · *pas encore de libellé*",
        "connect_status_pending": " ⏳ *connexion en attente*",
        "connect_status_expired": " ⚠️ *session expirée*",
        "connect_status_pending_short": " ⏳ *en attente*",
        "connect_status_expired_short": " ⚠️ *expirée*",
        "connect_footer_hint": (
            "\nAppuyez sur une application ci-dessous pour la connecter en 1 clic (ou tapez `/connect <nom> <libellé>`, ex. `/connect gmail Travail`, ou `/labels`)."
        ),
        "labels_header": "✏️ **Modifier les libellés des comptes**",
        "labels_empty": (
            "✏️ **Modifier les libellés des comptes**\n\n"
            "Aucun compte connecté avec libellé modifiable pour le moment. Utilisez `/connect` d'abord pour relier Gmail, Google Calendar ou une autre app."
        ),
        "labels_pick_prompt": "Appuyez sur un compte ci-dessous pour ajouter ou modifier son libellé :\n",
        "labels_footer_hint": "\n*(Ou tapez `/labels <numéro> <nouveau libellé>`, ex. `/labels 4 Personnel`.)*",
        "label_rename_prefix": "✏️ **Renommer ",
        "label_rename_body": (
            "✏️ **Renommer le compte {emoji} {app_label}**\n\n"
            "**Compte :** {ident}\n"
            "**Libellé actuel :** {cur_txt}\n\n"
            "Envoyez le nouveau libellé dans votre prochain message (par exemple `Personnel`, `Travail` ou `Client Acme`), ou appuyez sur Annuler."
        ),
        "label_rename_none": "*aucun*",
        "label_updated_header": "✅ **Libellé du compte mis à jour**",
        "label_updated_body": (
            "✅ **Libellé du compte mis à jour**\n\n"
            "{emoji} **{app_label}** : {ident}\n"
            "**Nouveau libellé :** **{alias}**"
        ),
        "label_empty_err": "⚠️ Veuillez indiquer un libellé non vide.",
        "label_missing_err": "⚠️ Impossible d'identifier le compte à renommer. Tapez `/labels` pour recommencer.",
        "label_update_err": "⚠️ Impossible de mettre à jour le libellé : {err}",
        "labels_load_err": "⚠️ Impossible de charger les comptes connectés : {err}",
        "connect_start_err": "⚠️ Impossible de lancer la connexion **{label}** : {err}",
        "connect_already_connected": "✅ **{label}** est connecté{acct} ! Synchronisation récente en cours.",
        "connect_redirect_flow": (
            "🔗 **Connecter {label}**\n\n"
            "[Appuyez ici pour vous connecter]({url})\n\n"
            "1. Appuyez sur le bouton ci-dessous et autorisez l'accès dans votre navigateur.\n"
            "2. Votre navigateur ouvrira une adresse locale de confirmation (aucune page ne se chargera, c'est normal).\n"
            "3. Copiez cette adresse complète depuis la barre du navigateur et collez-la ici pour terminer."
            "{key_hint}"
        ),
        "connect_redirect_key_hint": "\n\n*(Ou collez directement une clé API {label} ici si vous préférez.)*",
        "connect_oneclick_flow": (
            "🔗 **Connecter {label}**\n\n"
            "[Appuyez ici pour vous connecter]({url})\n\n"
            "Appuyez sur le bouton ci-dessous pour vous connecter. Une fois l'accès approuvé, vous pouvez fermer l'onglet et la connexion s'active automatiquement. "
            "Le bouton reste valable environ 10 minutes."
        ),
        "connect_multi_header": "🔗 **Connecter {label}**\n",
        "connect_multi_link": "• **{sub_label} :** [Appuyez ici pour vous connecter]({sub_url})",
        "connect_multi_footer": "\nAppuyez sur chaque lien pour vous connecter. Une fois approuvé, cela s'active automatiquement.",
        "connect_status_info": "ℹ️ **{label} :** {status}. Utilisez `/connect` pour vérifier le statut ou réessayer.",
        "connect_no_link_err": "ℹ️ **{label} :** Impossible de générer un lien de connexion pour le moment. Réessayez `/connect` dans un instant.",
        "connect_bad_redirect": "⚠️ Ce lien de confirmation ne correspond pas à une application prise en charge. Réessayez `/connect`.",
        "connect_auth_failed": "⚠️ L'autorisation **{label}** n'a pas abouti ({desc}). Lancez `/connect {prov}` pour réessayer.",
        "connect_finish_err": "⚠️ Impossible de finaliser la connexion **{label}** : {err}",
        "sync_complete_indexed": "🔄 **Synchronisation terminée !** {count} note(s) mise(s) à jour.",
        "sync_complete_added": "🔄 **Synchronisation terminée !** {count} nouvelle(s) note(s) importée(s).",
        "sync_default_done": "Synchronisation terminée.",
        "sync_failed": "⚠️ Échec de la synchronisation : {err}",
        "sync_issues_prefix": "⚠️ **Synchronisation terminée avec des incidents",
        "sync_issues_footer": "\nAppuyez sur un bouton ci-dessous pour reconnecter ou recharger.",
        "sync_issue_auth_app": "**{label}** nécessite une nouvelle connexion.",
        "sync_issue_auth_generic": "Une ou plusieurs apps connectées nécessitent une nouvelle connexion.",
        "sync_issue_err_app": "**{label}** n'a pas pu se synchroniser ({err}).",
        "sync_issue_err_generic": "Incident de synchronisation : {err}",
        "sync_credits_openrouter": "Crédits faibles sur OpenRouter. Rechargez pour reprendre l'indexation.",
        "sync_credits_treg": "Crédits faibles sur treg.to. Rechargez pour reprendre la recherche web.",
        "sync_credits_composio": "Crédits faibles sur Composio. Rechargez pour reprendre la synchronisation.",
        "reminders_header_prefix": "⏰ **Rappels planifiés**",
        "reminders_empty": (
            "⏰ **Rappels planifiés** (0/{max_crons} actifs)\n\n"
            "Vous n'avez pas encore de rappels personnels.\n"
            'Demandez naturellement, par exemple : *"Chaque vendredi à 9h, envoie-moi un récapitulatif de mes suivis en cours"*.'
        ),
        "reminders_header": "⏰ **Rappels planifiés** ({active}/{max_crons} actifs · {total} au total)\n",
        "reminders_status_active": "Actif",
        "reminders_status_paused": "En pause",
        "reminders_tap_hint": "\nAppuyez sur un bouton ci-dessous pour mettre en pause, reprendre ou supprimer un rappel.",
        "rem_not_found": "Ce rappel est introuvable.",
        "rem_system_locked": "Les synchronisations intégrées ne peuvent pas être modifiées ici.",
        "rem_paused": "⏸️ Mis en pause : **{name}**.",
        "rem_max_active": "Vous avez déjà {max_crons}/{max_crons} rappels actifs.",
        "rem_resumed": "▶️ Repris : **{name}**.",
        "rem_removed": "🗑 Supprimé : **{name}**.",
        "rem_unsupported": "Action de rappel non prise en charge.",
        "rem_write_err": "Impossible de mettre à jour les rappels pour le moment. Réessayez dans un instant.",
        "rem_confirm_body": "⚠️ **Confirmer la suppression du rappel**\n\nSupprimer le rappel **{name}** ?",
        "rem_confirm_toast": "Confirmez la suppression du rappel.",
        "cb_not_authorized": "Non autorisé.",
        "cb_cancelled": "Annulé.",
        "cb_cancelled_removal": "👍 Annulé, rien n'a été supprimé.",
        "cb_cancelled_action": "👍 Annulé, rien n'a été envoyé ni modifié.",
        "cb_already_expired": "👍 Déjà expiré ou annulé, rien n'a été modifié.",
        "cb_expired_confirm": "La confirmation a expiré. Redemandez si vous souhaitez toujours continuer.",
        "cb_error": "Un problème est survenu. Veuillez réessayer.",
        "cb_not_saved": "Non enregistré.",
        "cb_executing": "Exécution de l'action approuvée…",
        "cb_action_done": "✅ Terminé : **{summary}**",
        "cb_action_failed": "⚠️ Impossible de terminer cette action : {err}",
        "cb_loading_accounts": "Chargement des comptes connectés…",
        "cb_accounts_refreshed": "Liste des comptes expirée, actualisation.",
        "cb_renaming_app": "Renommage de {label}",
        "cb_invalid_loop": "Numéro de suivi invalide.",
        "cb_marked_done": "Suivi #{loop_id} terminé !",
        "cb_marked_done_msg": "✅ Suivi #{loop_id} marqué comme terminé.",
        "cb_unsupported_app": "Application non prise en charge.",
        "cb_starting_signin": "Lancement de la connexion {label}…",
        "cb_opening_apps": "Ouverture du menu des apps…",
        "cb_choose_tz": "Choisissez votre fuseau horaire…",
        "cb_undoing": "Annulation du dernier changement…",
        "cb_loading_summary": "Chargement du résumé du jour…",
        "cb_checking_loops": "Vérification des suivis…",
        "cb_syncing_apps": "Synchronisation des apps connectées…",
        "cb_saving_brain": "Enregistrement dans votre Cerveau…",
        "cb_cleaning_brain": "Nettoyage de votre Cerveau…",
        "cb_unknown_action": "Action inconnue.",
        "cb_dispatch_fallback": 'L\'envoi automatique n\'a pas abouti pour le moment. Répondez `"{prompt}"` et je m\'en occupe aussitôt.',
        "prompt_save_to_brain": "Oui, enregistre cela dans mon Tuik Brain.",
        "prompt_cleanup_brain": "Nettoie ces éléments",
        "rm_forget_err": "Impossible d'archiver cette note : {err}",
        "rm_forget_done": "🗑 Archivée : **{title}** (réversible avec /revert ou /undo).",
        "rm_clean_err": "Impossible de nettoyer votre cerveau : {err}",
        "rm_clean_already": "✨ Votre cerveau est déjà propre, rien à archiver.",
        "rm_clean_done": "🧹 Cerveau nettoyé : **{n}** note(s) archivée(s) et **{loops}** suivi(s) ouvert(s) archivé(s) (restaurables).",
        "rm_disconnect_err": "Impossible de déconnecter {prov} : {err}",
        "rm_disconnect_done": "🔌 Déconnecté : **{prov}** ({label}).",
        "rm_cat_err": "Impossible de supprimer la catégorie **{cat}** : {err}",
        "rm_cat_done": "🗂 Catégorie **{cat}** supprimée.",
        "rm_loop_err": "Impossible de supprimer le suivi : {err}",
        "rm_loop_done": "🗑 Suivi **{target}** supprimé.",
        "rm_unsupported": "Demande de suppression non prise en charge.",
    },
    "pt-PT": {
        "welcome_back": (
            "🧠 **Olá, bem-vindo de volta ao teu Segundo Cérebro!**\n\n"
            "Envia uma nota, mantém o microfone premido para uma nota de voz, reencaminha uma captura de ecrã ou pergunta por qualquer coisa que tenhas guardado antes. "
            "Vou organizar tudo e acompanhar os teus pendentes automaticamente.\n\n"
            "Queres ligar o Gmail, Calendar, Notion ou Slack, ou receber um resumo rápido? Pede por palavras simples a qualquer altura (ou escreve /help para ver os atalhos)."
        ),
        "welcome_starter": (
            "🧠 **Olá, bem-vindo ao teu Segundo Cérebro!**\n\n"
            "Estou aqui para guardar o que não queres carregar na cabeça, desde notas de voz rápidas e atas de reuniões até capturas de ecrã, contactos e seguimentos pendentes.\n\n"
            "Escreve-me como se mandasses uma mensagem a ti próprio ou toca num dos atalhos abaixo."
        ),
        "help_text": (
            "🧠 **Atalhos do Tuik Brain**\n\n"
            "Podes sempre falar comigo normalmente. Se preferires comandos rápidos, tens estes disponíveis:\n"
            "• /new: Começar uma conversa nova\n"
            "• /summary: Resumo diário de notas sincronizadas, reuniões e seguimentos\n"
            "• /search: Pesquisar notas, reuniões, contactos e imagens\n"
            "• /loops: Ver os teus compromissos e seguimentos em aberto\n"
            "• /reminders: Ver, pausar ou apagar os teus lembretes agendados (até 5)\n"
            "• /revert: Anular o último registo, edição, arquivamento ou atualização (atalho: /undo)\n"
            "• /sync: Sincronizar já as tuas aplicações e notas ligadas\n"
            "• /customize: Ver ou personalizar as categorias do teu cérebro\n"
            "• /connect: Ligar Granola, Notion, Fireflies, Google, Outlook, Slack e mais\n"
            "• /labels: Ver ou renomear etiquetas nas tuas contas ligadas\n"
            "• /credits: Ver gastos diários, semanais ou mensais e faturação OpenRouter (atalho: /billing)\n"
            "• /keys: Ver, adicionar ou atualizar as tuas chaves de fornecedor"
        ),
        "unknown_command": "Esse comando não é usado aqui. Envia /help para ver os teus atalhos do Tuik Brain.",
        "voice_starter_prompt": (
            "🎙️ Mantém o botão do microfone premido agora mesmo e diz-me algo que tens em mente. "
            "Vou transcrever, extrair eventuais pendentes e guardar tudo por ti."
        ),
        "new_session_prefix": "✨ **Nova conversa iniciada",
        "new_session_header": "✨ **Nova conversa iniciada**",
        "new_session_header_titled": "✨ **Nova conversa iniciada: {title}**",
        "new_session_body": (
            "As tuas notas guardadas, reuniões, contactos e lembretes continuam exatamente onde os deixaste.\n\n"
            "Envia uma nota, nota de voz, foto ou pergunta sempre que precisares."
        ),
        "stopped": "⏹️ Parado.",
        "white_label_deflection": (
            "Sou o teu assistente Tuik Brain, criado para te ajudar a registar, organizar, ligar e recuperar "
            "as tuas notas, reuniões, seguimentos, contactos e ficheiros."
        ),
        "credits_openrouter": (
            "💳 **Créditos de IA necessários**\n\n"
            "Os teus créditos na OpenRouter esgotaram ou atingiram o limite de gastos. Carrega saldo ou aumenta o limite e tenta novamente:\n"
            "• [Carregar OpenRouter]({or_topup})\n"
            "• [Chaves OpenRouter]({or_keys})"
        ),
        "credits_composio": (
            "💳 **Créditos de integrações necessários**\n\n"
            "Os teus créditos de integração de aplicações esgotaram. Carrega o teu plano Composio e tenta novamente:\n"
            "• [Gerir faturação Composio]({composio_topup})"
        ),
        "credits_treg": (
            "💳 **Créditos de pesquisa web necessários**\n\n"
            "Os teus créditos de pesquisa web (treg.to) esgotaram. Carrega saldo e tenta novamente:\n"
            "• [Carregar treg.to]({treg_topup})"
        ),
        "key_issue_openrouter": (
            "🔑 **Problema com a chave OpenRouter**\n\n"
            "A tua chave OpenRouter parece inválida, expirada ou revogada. Confirma-a (ou atualiza com /keys) e tenta novamente:\n"
            "• [Chaves OpenRouter]({or_keys})"
        ),
        "rate_limited": "⏳ O serviço está temporariamente limitado por excesso de pedidos. Aguarda uns segundos e envia novamente!",
        "snag_temp": (
            "Ocorreu um pequeno problema temporário do meu lado e nada se perdeu. "
            "Tenta novamente dentro de momentos ou diz-me o que precisas que eu verifico já."
        ),
        "snag_cli": "Não foi possível concluir agora mesmo, mas nada se perdeu. Tenta novamente dentro de momentos.",
        "network_busy": "O serviço está temporariamente indisponível ou ocupado. Tenta novamente dentro de momentos.",
        "generic_error": "Algo correu mal agora mesmo. Tenta novamente dentro de momentos.",
        "tap_button_link": "Toca no botão abaixo para abrir a ligação.",
        "fallback_steps": (
            "⏳ A consultar o teu cérebro…",
            "🔎 A reunir notas e contexto recente…",
            "✍️ A preparar a resposta…",
        ),
        "tool_phases": {
            "brain_search": "🔎 A pesquisar nas tuas notas guardadas…",
            "brain_remember": "🧠 A guardar no teu Segundo Cérebro…",
            "brain_capture_voice": "🎙️ A guardar a tua nota de voz…",
            "brain_digest": "📋 A resumir o teu Segundo Cérebro…",
            "brain_ingest": "🔄 A sincronizar as tuas aplicações ligadas…",
            "brain_think": "💡 A ligar ideias entre as tuas notas…",
            "brain_lookup_contact": "🕵️ A procurar detalhes do contacto…",
            "brain_enrich": "✨ A enriquecer o perfil do contacto…",
            "brain_enrichment_candidates": "🔎 A verificar contactos prontos para pesquisa…",
            "brain_weekly_review": "📋 A preparar a tua revisão semanal…",
            "brain_dream": "🧩 A organizar e ligar notas recentes…",
            "brain_connections": "🔌 A verificar as tuas aplicações ligadas…",
            "brain_connect": "🔗 A preparar o início de sessão…",
            "brain_disconnect": "🔌 A atualizar a tua ligação…",
            "brain_rename_account": "🏷️ A atualizar a etiqueta da conta…",
            "brain_loops": "✅ A verificar os teus seguimentos em aberto…",
            "brain_edit": "✏️ A atualizar a tua nota…",
            "brain_append": "✏️ A acrescentar à tua nota…",
            "brain_get": "📄 A abrir a tua nota guardada…",
            "brain_list": "📚 A listar as tuas notas guardadas…",
            "brain_graph": "🕸️ A encontrar ligações entre as tuas notas…",
            "brain_link": "🔗 A ligar notas entre si…",
            "brain_customize": "🧩 A atualizar as tuas categorias…",
            "brain_undo": "↩️ A anular a tua última alteração…",
            "brain_restore": "♻️ A restaurar a tua nota…",
            "brain_email_action": "📧 A preparar a pré-visualização do email…",
            "brain_calendar_action": "📅 A preparar a atualização do calendário…",
            "brain_crm_action": "🤝 A preparar a atualização no HubSpot…",
            "brain_task_action": "✅ A preparar a tarefa no ClickUp…",
            "brain_slack_action": "💬 A preparar a mensagem no Slack…",
            "brain_notion_action": "📝 A preparar a atualização no Notion…",
            "brain_drive_action": "📁 A preparar a atualização no Google Drive…",
            "web_search": "🌐 A pesquisar na web…",
            "web_extract": "🌐 A ler os detalhes da página…",
            "vision_analyze": "👁️ A ler a tua imagem…",
            "image_generate": "🎨 A criar a tua imagem…",
        },
        "heartbeat_default_stem": "🧠 A consultar o teu cérebro",
        "heartbeat_short": "{stem} (a continuar, aguarda um momento)…",
        "heartbeat_long": "{stem} ({elapsed} decorridos, ainda a processar)…",
        "btn_starter_connect": "🔗 Ligar Gmail e Calendar",
        "btn_starter_voice": "🎙️ Testar nota de voz de 10 s",
        "btn_starter_tz": "🌍 Definir o meu fuso horário",
        "btn_connect_apps": "🔗 Ligar aplicações",
        "btn_edit_labels": "✏️ Editar etiquetas",
        "btn_sync_now": "🔄 Sincronizar agora",
        "btn_back_apps": "⬅️ Voltar às aplicações ligadas",
        "btn_cancel": "✖️ Cancelar",
        "btn_edit_another_label": "✏️ Editar outra etiqueta",
        "btn_back_to_apps": "🔌 Voltar às aplicações",
        "btn_custom_tz": "✏️ Cidade / UTC personalizada",
        "btn_done_prefix": "✅ Feito: ",
        "btn_pause_prefix": "⏸️ Pausar ",
        "btn_resume_prefix": "▶️ Retomar ",
        "btn_remove": "🗑 Remover",
        "btn_prev": "⬅️ Anterior",
        "btn_next": "Seguinte ➡️",
        "btn_more": "Mais ➡️",
        "btn_back": "⬅️ Voltar",
        "btn_reconnect": "🔗 Voltar a ligar",
        "btn_reconnect_app": "🔗 Ligar {label}",
        "btn_topup_openrouter": "💳 Carregar OpenRouter",
        "btn_topup_composio": "💳 Carregar Composio",
        "btn_topup_treg": "💳 Carregar treg.to",
        "act_save_to_brain": "💾 Guardar no Brain",
        "act_discard_save": "✖️ Não guardar",
        "act_clean_these_up": "🧹 Limpar estes",
        "act_open_follow_ups": "✅ Seguimentos",
        "act_todays_summary": "📋 Resumo de hoje",
        "act_sync_now": "🔄 Sincronizar agora",
        "act_check_connections": "🔌 Ver aplicações",
        "act_edit_labels": "✏️ Editar etiquetas",
        "act_undo_last": "↩️ Anular",
        "url_connect_app": "🔗 Ligar {label}",
        "url_billing_openrouter": "💳 Carregar OpenRouter",
        "url_keys_openrouter": "🔑 Chaves OpenRouter",
        "url_billing_composio": "💳 Faturação Composio",
        "url_keys_composio": "🔑 Chaves Composio",
        "url_billing_treg": "💳 Carregar treg.to",
        "url_sign_in": "🔗 Iniciar sessão",
        "url_open_link": "🔗 Abrir ligação",
        "repl_use_below": "Usa o botão abaixo",
        "repl_the_below": "o botão abaixo",
        "repl_via_below": "através do botão abaixo",
        "tz_picker": (
            "🌍 **Escolhe o teu fuso horário**\n\n"
            "Escolhe a tua região abaixo para que os resumos diários e lembretes cheguem à tua hora local:"
        ),
        "tz_custom_prompt": (
            "🌍 **Introduz o teu fuso horário**\n\n"
            "Envia a tua cidade, nome da região ou diferença UTC na próxima mensagem, por exemplo:\n"
            "• `Lisboa`, `Londres`, `Nova Iorque`, `Berlim`, `Dubai`, `Tóquio`\n"
            "• `Europe/Lisbon`, `America/New_York`, `UTC+0` ou `UTC-5`\n\n"
            "Ou toca em Cancelar para manter o horário atual."
        ),
        "tz_updated_header": "✅ **Fuso horário atualizado**",
        "tz_updated_count": "Atualizados {count} agendamento(s) para **{tz}**.",
        "tz_updated_saved": "Guardado **{tz}** para os teus agendamentos.",
        "tz_updated_tail": "O teu resumo diário e lembretes agendados passam agora a chegar na tua hora local.",
        "tz_cancelled": "👍 Cancelado, o fuso horário não foi alterado.",
        "tz_unrecognized": (
            "⚠️ Não consegui reconhecer esse fuso horário. Experimenta uma cidade como `Lisboa` ou `Londres`, "
            "um nome de região como `Europe/Lisbon`, ou `UTC+0` (ou escreve `cancelar`)."
        ),
        "tz_invalid_err": "Fuso horário não reconhecido.",
        "tz_save_err": "Não foi possível guardar o teu fuso horário agora mesmo. Tenta novamente dentro de momentos.",
        "oauth_cancelled": "👍 Sem problema, configuração de **{label}** cancelada.",
        "label_cancelled": "👍 Cancelado, a etiqueta da conta não foi alterada.",
        "search_usage": "🔍 Utilização: `/search <tema, pessoa, empresa ou reunião>`",
        "search_results_header": "🔍 **Resultados de pesquisa para '{query}':**\n",
        "search_no_match_prefix": "🔍 **Nenhuma nota guardada corresponde a ",
        "search_no_match": (
            "🔍 **Nenhuma nota guardada corresponde a '{query}'**\n\n"
            "Envia-me uma nota rápida ou nota de voz para a guardar, "
            "ou toca em **Ligar aplicações** abaixo para sincronizar as tuas ferramentas."
        ),
        "summary_header": "🧠 **Resumo de hoje do teu Cérebro**\n",
        "summary_saved_notes": "📚 **Notas guardadas:** {total}",
        "summary_no_loops": "\n✅ Sem seguimentos em aberto agora mesmo.",
        "summary_open_loops": "\n✅ **Seguimentos em aberto ({count}):**",
        "summary_error": "⚠️ Não foi possível carregar o resumo diário: {err}",
        "loops_caught_up": "✅ Tudo em dia, não tens seguimentos pendentes!",
        "loops_header_prefix": "✅ **Seguimentos em aberto",
        "loops_header": "✅ **Seguimentos em aberto ({count}):**\n",
        "loops_mine": "🤝 **Os teus compromissos**",
        "loops_theirs": "⏳ **À espera de terceiros**",
        "loops_tap_hint": "\nToca num botão abaixo para marcar um como concluído, ou diz-me qual já terminaste.",
        "loops_dismiss_hint": "⚠️ Diz-me qual o número do seguimento que queres remover (envia /loops para ver a tua lista).",
        "loops_dismiss_bad_id": "⚠️ Indica o número do seguimento da tua lista de /loops.",
        "loops_confirm_header": "⚠️ **Confirmar remoção de seguimento**",
        "loops_confirm_body": (
            "⚠️ **Confirmar remoção de seguimento**\n\n"
            "Remover o seguimento **#{lid}**{title_part}?\n"
            "Toca em **Aprovar** abaixo para confirmar ou em **Cancelar** para o manter."
        ),
        "loops_updated": "✅ Seguimento #{loop_id} atualizado.",
        "loops_update_err": "⚠️ Não foi possível atualizar o seguimento: {err}",
        "loops_load_err": "⚠️ Não foi possível carregar os seguimentos: {err}",
        "undo_done_target": "↩️ Anulado ({action}) em **{target}**.",
        "undo_done_generic": "↩️ Revertida a tua última alteração ({action}).",
        "customize_hint": (
            "Diz-me por palavras simples como queres personalizar o teu Cérebro "
            "(por exemplo: `Adiciona uma categoria chamada Negócios`, `Liga negócios a empresas` ou `Mantém as notas de voz curtas`)."
        ),
        "customize_header": "🧩 **As tuas categorias do Tuik Brain:**\n",
        "customize_add_example": "\nAdiciona uma categoria a qualquer altura dizendo: `Adiciona uma categoria chamada Negócios para acompanhar fase, valor e responsável`.",
        "customize_err": "⚠️ Não foi possível carregar as categorias: {err}",
        "connect_header_connected": "🔌 **Aplicações e contas ligadas**\n",
        "connect_header_short": "🔌 **Ligar uma aplicação**\n",
        "connect_none_yet": "*Ainda não existem aplicações externas ligadas.*\n",
        "connect_add_more": "➕ **Ligar uma app ou adicionar outra conta**\n",
        "connect_connected_word": "Ligada",
        "connect_count_note": " ({count} ligadas)",
        "connect_label_prefix": " · etiqueta: **{alias}**",
        "connect_no_label": " · *ainda sem etiqueta*",
        "connect_status_pending": " ⏳ *início de sessão pendente*",
        "connect_status_expired": " ⚠️ *sessão expirada*",
        "connect_status_pending_short": " ⏳ *pendente*",
        "connect_status_expired_short": " ⚠️ *expirada*",
        "connect_footer_hint": (
            "\nToca numa aplicação abaixo para ligar num toque (ou escreve `/connect <nome> <etiqueta>`, ex. `/connect gmail Trabalho`, ou `/labels`)."
        ),
        "labels_header": "✏️ **Editar etiquetas das contas**",
        "labels_empty": (
            "✏️ **Editar etiquetas das contas**\n\n"
            "Ainda não existem contas ligadas com etiquetas editáveis. Usa `/connect` primeiro para ligar o Gmail, Google Calendar ou outra app."
        ),
        "labels_pick_prompt": "Toca numa conta abaixo para adicionar ou mudar a etiqueta:\n",
        "labels_footer_hint": "\n*(Ou escreve `/labels <número> <nova etiqueta>`, ex. `/labels 4 Pessoal`.)*",
        "label_rename_prefix": "✏️ **Renomear ",
        "label_rename_body": (
            "✏️ **Renomear conta {emoji} {app_label}**\n\n"
            "**Conta:** {ident}\n"
            "**Etiqueta atual:** {cur_txt}\n\n"
            "Envia a nova etiqueta na próxima mensagem (por exemplo `Pessoal`, `Trabalho` ou `Cliente Acme`), ou toca em Cancelar."
        ),
        "label_rename_none": "*nenhuma*",
        "label_updated_header": "✅ **Etiqueta da conta atualizada**",
        "label_updated_body": (
            "✅ **Etiqueta da conta atualizada**\n\n"
            "{emoji} **{app_label}**: {ident}\n"
            "**Nova etiqueta:** **{alias}**"
        ),
        "label_empty_err": "⚠️ Indica uma etiqueta não vazia.",
        "label_missing_err": "⚠️ Não foi possível identificar que conta renomear. Toca em `/labels` para escolher novamente.",
        "label_update_err": "⚠️ Não foi possível atualizar a etiqueta: {err}",
        "labels_load_err": "⚠️ Não foi possível carregar as contas ligadas: {err}",
        "connect_start_err": "⚠️ Não foi possível iniciar a ligação **{label}**: {err}",
        "connect_already_connected": "✅ **{label}** está ligada{acct}! A sincronizar novidades em segundo plano.",
        "connect_redirect_flow": (
            "🔗 **Ligar {label}**\n\n"
            "[Toca aqui para iniciar sessão]({url})\n\n"
            "1. Toca no botão abaixo e aprova o acesso no navegador.\n"
            "2. O navegador vai abrir um endereço local de confirmação (a página não vai carregar, é esperado).\n"
            "3. Copia esse endereço completo da barra do navegador e cola-o aqui na conversa para concluir."
            "{key_hint}"
        ),
        "connect_redirect_key_hint": "\n\n*(Ou cola diretamente uma chave API de {label} aqui se preferires.)*",
        "connect_oneclick_flow": (
            "🔗 **Ligar {label}**\n\n"
            "[Toca aqui para iniciar sessão]({url})\n\n"
            "Toca no botão abaixo para iniciar sessão. Depois de aprovares o acesso podes fechar o separador e fica ativo automaticamente. "
            "O botão mantém-se válido cerca de 10 minutos."
        ),
        "connect_multi_header": "🔗 **Ligar {label}**\n",
        "connect_multi_link": "• **{sub_label}:** [Toca aqui para iniciar sessão]({sub_url})",
        "connect_multi_footer": "\nToca em cada ligação para iniciar sessão. Depois de aprovado, ativa automaticamente.",
        "connect_status_info": "ℹ️ **{label}:** {status}. Usa `/connect` para ver o estado ou tentar novamente.",
        "connect_no_link_err": "ℹ️ **{label}:** Não foi possível gerar uma ligação de início de sessão agora. Tenta `/connect` dentro de momentos.",
        "connect_bad_redirect": "⚠️ Essa ligação de confirmação não corresponde a uma app suportada. Tenta `/connect` novamente.",
        "connect_auth_failed": "⚠️ A autorização de **{label}** não foi concluída ({desc}). Executa `/connect {prov}` para tentar de novo.",
        "connect_finish_err": "⚠️ Não foi possível concluir o início de sessão de **{label}**: {err}",
        "sync_complete_indexed": "🔄 **Sincronização concluída!** {count} nota(s) atualizada(s).",
        "sync_complete_added": "🔄 **Sincronização concluída!** {count} nova(s) nota(s) importada(s).",
        "sync_default_done": "Sincronização concluída.",
        "sync_failed": "⚠️ Falha na sincronização: {err}",
        "sync_issues_prefix": "⚠️ **Sincronização concluída com problemas",
        "sync_issues_footer": "\nToca num botão abaixo para voltar a ligar ou carregar saldo.",
        "sync_issue_auth_app": "**{label}** precisa que voltes a iniciar sessão.",
        "sync_issue_auth_generic": "Uma ou mais apps ligadas precisam que voltes a iniciar sessão.",
        "sync_issue_err_app": "**{label}** não conseguiu sincronizar ({err}).",
        "sync_issue_err_generic": "Problema de sincronização: {err}",
        "sync_credits_openrouter": "Saldo baixo na OpenRouter. Carrega para retomar a indexação.",
        "sync_credits_treg": "Saldo baixo no treg.to. Carrega para retomar a pesquisa web.",
        "sync_credits_composio": "Saldo baixo na Composio. Carrega para retomar a sincronização.",
        "reminders_header_prefix": "⏰ **Lembretes agendados**",
        "reminders_empty": (
            "⏰ **Lembretes agendados** (0/{max_crons} ativos)\n\n"
            "Ainda não tens lembretes pessoais.\n"
            'Pede naturalmente, por exemplo: *"Todas as sextas às 9h envia-me o resumo dos meus pendentes"*.'
        ),
        "reminders_header": "⏰ **Lembretes agendados** ({active}/{max_crons} ativos · {total} no total)\n",
        "reminders_status_active": "Ativo",
        "reminders_status_paused": "Pausado",
        "reminders_tap_hint": "\nToca num botão abaixo para pausar, retomar ou remover um lembrete.",
        "rem_not_found": "Esse lembrete não foi encontrado.",
        "rem_system_locked": "As sincronizações automáticas integradas não podem ser alteradas aqui.",
        "rem_paused": "⏸️ Pausado **{name}**.",
        "rem_max_active": "Já tens {max_crons}/{max_crons} lembretes ativos.",
        "rem_resumed": "▶️ Retomado **{name}**.",
        "rem_removed": "🗑 Removido **{name}**.",
        "rem_unsupported": "Ação de lembrete não suportada.",
        "rem_write_err": "Não foi possível atualizar os lembretes agora mesmo. Tenta novamente dentro de momentos.",
        "rem_confirm_body": "⚠️ **Confirmar remoção de lembrete**\n\nRemover o lembrete **{name}**?",
        "rem_confirm_toast": "Confirma a remoção do lembrete.",
        "cb_not_authorized": "Sem autorização.",
        "cb_cancelled": "Cancelado.",
        "cb_cancelled_removal": "👍 Cancelado, nada foi removido.",
        "cb_cancelled_action": "👍 Cancelado, nada foi enviado nem alterado.",
        "cb_already_expired": "👍 Já expirou ou foi cancelado, nada foi alterado.",
        "cb_expired_confirm": "A confirmação expirou. Pede novamente se ainda quiseres avançar.",
        "cb_error": "Algo correu mal. Tenta novamente.",
        "cb_not_saved": "Não guardado.",
        "cb_executing": "A executar ação aprovada…",
        "cb_action_done": "✅ Concluído: **{summary}**",
        "cb_action_failed": "⚠️ Não foi possível concluir essa ação: {err}",
        "cb_loading_accounts": "A carregar contas ligadas…",
        "cb_accounts_refreshed": "Lista de contas expirada, a atualizar.",
        "cb_renaming_app": "A renomear {label}",
        "cb_invalid_loop": "Número de seguimento inválido.",
        "cb_marked_done": "Seguimento #{loop_id} concluído!",
        "cb_marked_done_msg": "✅ Seguimento #{loop_id} marcado como concluído.",
        "cb_unsupported_app": "Aplicação não suportada.",
        "cb_starting_signin": "A iniciar sessão em {label}…",
        "cb_opening_apps": "A abrir menu de aplicações…",
        "cb_choose_tz": "Escolhe o teu fuso horário…",
        "cb_undoing": "A anular última alteração…",
        "cb_loading_summary": "A carregar o resumo de hoje…",
        "cb_checking_loops": "A verificar seguimentos…",
        "cb_syncing_apps": "A sincronizar aplicações ligadas…",
        "cb_saving_brain": "A guardar no teu Cérebro…",
        "cb_cleaning_brain": "A limpar o teu Cérebro…",
        "cb_unknown_action": "Ação desconhecida.",
        "cb_dispatch_fallback": 'O toque não pôde avançar automaticamente agora. Responde `"{prompt}"` e trato disso já.',
        "prompt_save_to_brain": "Sim, guarda isso no meu Tuik Brain.",
        "prompt_cleanup_brain": "Limpa estes itens",
        "rm_forget_err": "Não foi possível arquivar essa nota: {err}",
        "rm_forget_done": "🗑 Arquivada **{title}** (reversível com /revert ou /undo).",
        "rm_clean_err": "Não foi possível limpar o teu cérebro: {err}",
        "rm_clean_already": "✨ O teu cérebro já está limpo, nada para arquivar.",
        "rm_clean_done": "🧹 Cérebro limpo: arquivadas **{n}** nota(s) e fechados **{loops}** seguimento(s) em aberto no arquivo (restauráveis).",
        "rm_disconnect_err": "Não foi possível desligar {prov}: {err}",
        "rm_disconnect_done": "🔌 Desligada **{prov}** ({label}).",
        "rm_cat_err": "Não foi possível remover a categoria **{cat}**: {err}",
        "rm_cat_done": "🗂 Categoria **{cat}** removida.",
        "rm_loop_err": "Não foi possível remover o seguimento: {err}",
        "rm_loop_done": "🗑 Seguimento **{target}** removido.",
        "rm_unsupported": "Pedido de remoção não suportado.",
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
