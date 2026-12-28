"""Public store façade: voice state, story bank, drafts, and the approval gate.

Implementation lives in focused sibling modules; everything historically imported
from ``store`` stays available here.
"""

from __future__ import annotations

from drafts_store import (  # noqa: F401
    delete_draft,
    list_drafts,
    mark_draft_published,
    save_draft,
)
from store_paths import (  # noqa: F401
    MAX_DRAFTS,
    MAX_NEGATIVE_EXAMPLES,
    MAX_STORY_ENTRIES,
    MAX_STYLE_EXAMPLES,
    _approval_gate_path,
    _drafts_path,
    _norm_draft_text,
    _now_iso,
    _read_json,
    _story_path,
    _strip_telegram_quote_block,
    _voice_path,
    _write_json,
    profile_root,
    workspace_dir,
)
from story_store import get_story_bank, save_story_entry  # noqa: F401
from turn_ui import (  # noqa: F401
    _draft_norm_hash,
    begin_turn_approval_gate,
    clear_presented_draft_gate,
    get_approval_gate_state,
    get_turn_ui_state,
    increment_turn_check_count,
    mark_draft_presented,
    record_turn_ui_event,
    reset_turn_ui_state,
)
from voice_store import (  # noqa: F401
    get_voice_state,
    reset_voice_state,
    save_negative_example,
    save_style_example,
    save_voice_profile,
)
