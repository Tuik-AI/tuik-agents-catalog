"""White-label Telegram UX plugin for linkedin-agent.

Facade over focused sibling modules: text sanitizing, link buttons, status
indicator, callbacks, cron reminders, slash commands, and gateway hooks.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_PLUGIN_DIR = str(Path(__file__).resolve().parent)
if _PLUGIN_DIR not in sys.path:
    sys.path.insert(0, _PLUGIN_DIR)

import li_config  # noqa: F401,E402  (inserts tool dirs on sys.path)
from li_buttons import (  # noqa: F401
    MAX_INLINE_BUTTONS,
    approval_card_rows,
    build_inline_keyboard_rows,
    cap_button_rows,
    confirmation_rows,
    deterministic_outbound_buttons,
    ensure_blockquote_draft_saved,
    onboarding_rows,
    reminder_control_rows,
    select_buttons_for_outbound,
    to_ptb_markup,
    visual_offer_rows,
    visual_review_rows,
)
from li_callbacks import PROMPT_MAP, get_prompt_for_callback, handle_li_callback  # noqa: F401
from li_commands import cmd_connect, cmd_drafts, cmd_ideas, cmd_reminders, cmd_style  # noqa: F401
from li_copy import HELP_TEXT, WELCOME_TEXT  # noqa: F401
from li_crons import (  # noqa: F401
    format_reminders_message,
    format_schedule_display,
    list_user_reminders,
    load_cron_payload,
    mutate_user_reminder,
)
from li_hooks import (  # noqa: F401
    _on_post_llm_call as on_post_llm_call,
    _on_post_tool_call as on_post_tool_call,
    _on_tool_start as on_tool_start,
    _on_transform_llm_output as on_transform_llm_output,
    handle_li_builtin_command,
    on_pre_gateway_dispatch,
)
from li_links import extract_links_as_buttons, has_oauth_connect_button  # noqa: F401
from li_sessions import (  # noqa: F401
    is_allowed_telegram_user,
    lookup_session_key_in_db,
    patch_silent_reset_info,
    session_has_live_entry,
    session_key_for,
)
from li_rules import MAX_USER_CRONS, is_system_cron  # noqa: F401
from li_status import clear_slow_status, start_slow_status, suppress_slow_status  # noqa: F401
from li_text import (  # noqa: F401
    build_new_session_text,
    extract_quote_blocks,
    extract_quote_body,
    is_new_session_text,
    normalize_telegram_blockquotes,
    rewrite_session_reset_banner,
    sanitize_outbound_text,
)
from li_ux import (  # noqa: F401
    callback_handler_installed,
    ensure_telegram_ux_hooks,
    wire_telegram_ux,
)
import li_state as rt

# Backwards-compatible private names used by earlier tests/integrations.
_select_buttons_for_outbound = select_buttons_for_outbound
_deterministic_outbound_buttons = deterministic_outbound_buttons
_build_linkedin_new_session_text = build_new_session_text
_sanitize_outbound_text = sanitize_outbound_text
_extract_links_as_buttons = extract_links_as_buttons
_normalize_telegram_blockquotes = normalize_telegram_blockquotes
_extract_quote_body = extract_quote_body
_is_allowed_telegram_user = is_allowed_telegram_user
_session_has_live_entry = session_has_live_entry
_ensure_telegram_ux_hooks = ensure_telegram_ux_hooks
_build_inline_keyboard_rows = build_inline_keyboard_rows
_cb_already_installed = callback_handler_installed
_handle_li_callback = handle_li_callback
_session_key_for = session_key_for
_cmd_style = cmd_style
_cmd_drafts = cmd_drafts
_cmd_connect = cmd_connect
_cmd_ideas = cmd_ideas
_cmd_reminders = cmd_reminders
_start_slow_status = start_slow_status
_clear_slow_status = clear_slow_status
_patch_silent_reset_info = patch_silent_reset_info
_is_system_cron = is_system_cron

__all__ = ["HELP_TEXT", "PROMPT_MAP", "WELCOME_TEXT", "register"]


def register(ctx: Any) -> None:
    rt.CTX = ctx
    ctx.register_hook("pre_gateway_dispatch", on_pre_gateway_dispatch)
    ctx.register_hook("on_tool_start", on_tool_start)
    ctx.register_hook("post_tool_call", on_post_tool_call)
    ctx.register_hook("post_llm_call", on_post_llm_call)
    try:
        ctx.register_hook("transform_llm_output", on_transform_llm_output, hold_stream=True)
    except TypeError:
        ctx.register_hook("transform_llm_output", on_transform_llm_output)

    register_telegram = getattr(ctx, "register_telegram_handler", None)
    if callable(register_telegram):
        register_telegram(wire_telegram_ux)

    ctx.register_command("style", cmd_style, description="View or set up your writing style (up to 4 examples)")
    ctx.register_command("drafts", cmd_drafts, description="View your recent LinkedIn drafts and scheduled posts")
    ctx.register_command("connect", cmd_connect, description="Connect your LinkedIn account for publishing & analytics")
    ctx.register_command("ideas", cmd_ideas, description="Get fresh LinkedIn post ideas in your voice")
    ctx.register_command("reminders", cmd_reminders, description="View, pause, or remove your posting reminders")
