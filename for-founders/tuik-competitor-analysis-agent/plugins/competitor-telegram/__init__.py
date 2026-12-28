"""Competitor Analysis Assistant Telegram UX plugin.

Thin façade: the implementation lives in sibling modules (``_hooks``, ``_cards``, ``_commands``,
``_telegram_io``, ``_status``, ``_text``, ``_constants``, ``_runtime``). Everything here is either
``register(ctx)`` or a re-export kept stable for the gateway and the test-suite.
"""

from __future__ import annotations

from ._cards import (  # noqa: E402
    build_brands_card,
    build_competitors_card,
    build_inline_markup_for_response,
    build_welcome_text,
    curated_rows_for,
    focus_banner,
    format_reminders_message,
    is_static_message,
    list_user_reminders,
    mutate_user_reminder,
    reply_keyboard_rows,
)
from ._commands import (  # noqa: E402
    COMMAND_HANDLERS,
    brand_focus_switch_target,
    cmd_brands,
    cmd_new,
    cmd_reminders,
    command_args,
    command_name,
    event_text,
    send_card,
)
from ._constants import (  # noqa: E402
    ACTION_LABELS,
    ACTION_PROMPTS,
    COMPETITOR_PROFILE,
    HELP_TEXT,
    MAX_USER_CRONS,
    REPLY_KB_MAP,
    REPLY_KEYBOARD_ROWS,
    TOOL_PHASE_LABELS,
)
from ._hooks import (  # noqa: E402
    is_authorized_source,
    is_comp_profile,
    is_competitor_profile,
    on_post_llm_call,
    on_post_tool_call,
    on_pre_gateway_dispatch,
    on_tool_start,
    on_transform_llm_output,
    patch_silent_reset_info,
    register,
)
from ._status import (  # noqa: E402
    clear_slow_status,
    start_slow_status,
    suppress_slow_status,
    telegram_bot_for,
)
from ._telegram_io import (  # noqa: E402
    begin_turn,
    call_orig_send,
    ensure_telegram_ux_hooks,
    handle_callback_query,
    inject_followup_message,
    install_callback_handler,
    is_authorized_callback,
    mark_plain_send,
    ui_decision_for,
    wire_telegram_ux,
)
from ._text import (  # noqa: E402
    extract_urls,
    extract_urls_and_rewrite_text,
    rewrite_session_reset_banner,
    rewrite_urls,
    sanitize_outbound_text,
    truncate_label,
)

__all__ = [
    "ACTION_LABELS",
    "ACTION_PROMPTS",
    "COMMAND_HANDLERS",
    "COMPETITOR_PROFILE",
    "HELP_TEXT",
    "MAX_USER_CRONS",
    "REPLY_KB_MAP",
    "REPLY_KEYBOARD_ROWS",
    "TOOL_PHASE_LABELS",
    "begin_turn",
    "brand_focus_switch_target",
    "build_brands_card",
    "build_competitors_card",
    "build_inline_markup_for_response",
    "build_welcome_text",
    "call_orig_send",
    "clear_slow_status",
    "cmd_brands",
    "cmd_new",
    "cmd_reminders",
    "command_args",
    "command_name",
    "curated_rows_for",
    "ensure_telegram_ux_hooks",
    "event_text",
    "extract_urls",
    "extract_urls_and_rewrite_text",
    "focus_banner",
    "format_reminders_message",
    "handle_callback_query",
    "inject_followup_message",
    "install_callback_handler",
    "is_authorized_callback",
    "is_authorized_source",
    "is_comp_profile",
    "is_competitor_profile",
    "is_static_message",
    "list_user_reminders",
    "mark_plain_send",
    "mutate_user_reminder",
    "on_post_llm_call",
    "on_post_tool_call",
    "on_pre_gateway_dispatch",
    "on_tool_start",
    "on_transform_llm_output",
    "patch_silent_reset_info",
    "register",
    "reply_keyboard_rows",
    "rewrite_session_reset_banner",
    "rewrite_urls",
    "sanitize_outbound_text",
    "send_card",
    "start_slow_status",
    "suppress_slow_status",
    "telegram_bot_for",
    "truncate_label",
    "ui_decision_for",
    "wire_telegram_ux",
]


# --- Back-compat aliases: older gateway wiring and tests import these underscored names. ---
_build_welcome_text = build_welcome_text
_sanitize_outbound_text = sanitize_outbound_text
_truncate_label = truncate_label
_build_inline_markup_for_response = build_inline_markup_for_response
_call_orig_send = call_orig_send
_wire_telegram_ux = wire_telegram_ux
_ensure_telegram_ux_hooks = ensure_telegram_ux_hooks
_is_authorized_callback = is_authorized_callback
_handle_callback_query = handle_callback_query
_inject_followup_message = inject_followup_message
_is_competitor_profile = is_competitor_profile
_is_comp_profile = is_comp_profile
_on_pre_gateway_dispatch = on_pre_gateway_dispatch
_on_tool_start = on_tool_start
_on_post_tool_call = on_post_tool_call
_on_post_llm_call = on_post_llm_call
_on_transform_llm_output = on_transform_llm_output
_extract_urls = extract_urls
_extract_urls_and_rewrite_text = extract_urls_and_rewrite_text
_format_reminders_message = format_reminders_message
_build_brands_card = build_brands_card
_build_competitors_card = build_competitors_card
_focus_banner = focus_banner
_begin_turn = begin_turn
_list_user_reminders = list_user_reminders
_mutate_user_reminder = mutate_user_reminder
