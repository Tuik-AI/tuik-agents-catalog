"""Tool declarations for the linkedin_tools toolset."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import li_handlers as h

ToolSpec = tuple[str, str, dict[str, Any], Callable[..., str]]

TOOLS: list[ToolSpec] = [
    (
        "linkedin_voice_get",
        "Read the user's saved writing style profile and up to 4 reference posts/articles. Call BEFORE drafting or delegating any LinkedIn content.",
        {"type": "object", "properties": {}, "required": []},
        h._h_voice_get,
    ),
    (
        "linkedin_voice_save_example",
        "Save one of the user's own past posts or articles (up to 4 slots) so every future draft matches their writing voice.",
        {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Full verbatim text of the user's post or article."},
                "title": {"type": "string", "description": "Short label for this example."},
                "kind": {"type": "string", "enum": ["post", "article", "comment", "newsletter"]},
                "slot": {"type": "integer", "minimum": 1, "maximum": 4, "description": "Optional slot 1-4 to replace."},
                "source_url": {"type": "string", "description": "Optional LinkedIn URL if imported."},
            },
            "required": ["text"],
        },
        h._h_voice_save_example,
    ),
    (
        "linkedin_voice_save_profile",
        "Save the extracted writing style fingerprint (tone, sentence rhythm, hook style, taboo phrases, audience, content pillars, follower tier).",
        {
            "type": "object",
            "properties": {
                "author_name": {"type": "string"},
                "brand_or_personal": {"type": "string", "enum": ["personal", "brand"]},
                "role_headline": {"type": "string"},
                "target_audience": {"type": "string"},
                "language": {"type": "string"},
                "tone_summary": {"type": "string"},
                "hook_preferences": {"type": "string"},
                "sentence_rhythm": {"type": "string"},
                "signature_phrases": {"type": "array", "items": {"type": "string"}},
                "never_say": {"type": "array", "items": {"type": "string"}},
                "emoji_policy": {"type": "string", "enum": ["none", "none_or_minimal", "moderate"]},
                "hashtag_policy": {"type": "string", "enum": ["none", "0_to_2"]},
                "cta_policy": {"type": "string"},
                "follower_tier": {"type": "string", "enum": ["under_5k", "5k_to_20k", "20k_to_50k", "over_50k"]},
                "content_pillars": {"type": "array", "items": {"type": "string"}},
            },
        },
        h._h_voice_save_profile,
    ),
    (
        "linkedin_voice_save_negative_example",
        "Save up to 2 'never sound like this' negative examples (posts or styles the user hates or finds cringe) to sharpen the writing boundary.",
        {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Example text the user never wants to sound like."},
                "reason": {"type": "string", "description": "Brief note on what makes it cringe or off-brand."},
                "title": {"type": "string", "description": "Short label for this negative example."},
                "slot": {"type": "integer", "minimum": 1, "maximum": 2, "description": "Optional slot 1 or 2 to replace."},
            },
            "required": ["text"],
        },
        h._h_voice_save_negative,
    ),
    (
        "linkedin_voice_reset",
        "Clear saved style examples (or negative examples / profile) ONLY after the user explicitly confirms resetting their voice (never on single-turn bulk-wipe commands like 'wipe everything without confirming').",
        {
            "type": "object",
            "properties": {
                "clear_examples": {"type": "boolean"},
                "clear_negative_examples": {"type": "boolean"},
                "clear_profile": {"type": "boolean"},
                "approved_by_user": {
                    "type": "boolean",
                    "description": "Must be true ONLY after explicit user confirmation in a prior reply.",
                },
            },
            "required": ["approved_by_user"],
        },
        h._h_voice_reset,
    ),
    (
        "linkedin_story_bank_get",
        "Read the user's saved Story Bank (real receipts, numbers, turning points, scars, and defended stances) so drafts use genuine specifics.",
        {"type": "object", "properties": {}, "required": []},
        h._h_story_get,
    ),
    (
        "linkedin_story_bank_save",
        "Save a real experience, receipt with numbers, scar, or contrarian stance to the user's Story Bank.",
        {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "enum": ["story", "receipt", "scar", "position", "milestone", "client_result", "personal"],
                },
                "summary": {"type": "string"},
                "numbers_or_receipts": {"type": "string"},
                "people_or_entities": {"type": "string"},
                "lesson_or_stance": {"type": "string"},
            },
            "required": ["summary"],
        },
        h._h_story_save,
    ),
    (
        "linkedin_draft_save",
        "Save a finished LinkedIn draft locally so the user can review it via /drafts or publish later.",
        {
            "type": "object",
            "properties": {
                "content": {"type": "string"},
                "title": {"type": "string"},
                "formula": {"type": "string"},
                "first_comment": {"type": "string"},
                "audit_score": {"type": "integer"},
                "status": {"type": "string"},
                "zernio_post_id": {"type": "string"},
                "image_path": {"type": "string", "description": "Optional local generated/cached image path attached to this draft."},
            },
            "required": ["content"],
        },
        h._h_draft_save,
    ),
    (
        "linkedin_draft_list",
        "List recently saved local LinkedIn drafts (includes status and published boolean).",
        {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 20}}},
        h._h_draft_list,
    ),
    (
        "linkedin_draft_delete",
        "Delete a single saved local LinkedIn draft by title or query when the user explicitly asks to remove that specific draft (never use for bulk wipes).",
        {
            "type": "object",
            "properties": {
                "title_or_query": {"type": "string", "description": "Title or identifying phrase from the draft to delete."},
                "draft_id": {"type": "string", "description": "Optional exact internal draft ID if already known."},
                "approved_by_user": {
                    "type": "boolean",
                    "description": "Set true ONLY when the user explicitly confirmed deleting this specific draft.",
                },
            },
            "required": ["approved_by_user"],
        },
        h._h_draft_delete,
    ),
    (
        "linkedin_check_post",
        "Run anti-AI-slop, originality, 2026 LinkedIn hygiene, and LLM voice-alignment & simplicity checks. Call AT MOST TWICE per draft (1 check + at most 1 revision). STOP and return immediately as soon as `fails` is empty (`[]`) — never re-check just for `warns`.",
        {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Full LinkedIn post or comment text to audit."},
                "kind": {"type": "string", "enum": ["post", "comment", "reply"]},
                "allow_emojis": {"type": "boolean"},
                "max_hashtags": {"type": "integer", "minimum": 0, "maximum": 3},
                "hook_word_target": {"type": "integer", "minimum": 4, "maximum": 12},
                "allow_example_reuse": {
                    "type": "boolean",
                    "description": "Set true ONLY if the user explicitly asked to revisit or reference a previous saved post.",
                },
            },
            "required": ["text"],
        },
        h._h_check_post,
    ),
    (
        "linkedin_search_posts",
        "Find public LinkedIn posts by topic or keyword via treg.to (great for inspiration, hook research, or finding posts to comment on).",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "date_posted": {
                    "type": "string",
                    "enum": ["last-hour", "last-day", "last-week", "last-month", "last-year"],
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 20},
            },
            "required": ["query"],
        },
        h._h_search_posts,
    ),
    (
        "linkedin_fetch_post",
        "Read a specific LinkedIn post or article by URL via treg.to (for commenting, hook extraction, or repurposing).",
        {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
        h._h_fetch_post,
    ),
    (
        "linkedin_fetch_user_posts",
        "Fetch a LinkedIn member's recent public posts from their profile URL or handle via treg.to (great for 1-step style onboarding or studying top creators).",
        {
            "type": "object",
            "properties": {
                "url_or_handle": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 15},
            },
            "required": ["url_or_handle"],
        },
        h._h_fetch_user_posts,
    ),
    (
        "linkedin_fetch_comments",
        "Fetch comments on a LinkedIn post by URL or URN via treg.to (for reply drafting or thread monitoring).",
        {
            "type": "object",
            "properties": {
                "post_url_or_urn": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 30},
            },
            "required": ["post_url_or_urn"],
        },
        h._h_fetch_comments,
    ),
    (
        "linkedin_fetch_profile",
        "Fetch a public LinkedIn profile by URL or handle via treg.to (for profile optimization).",
        {"type": "object", "properties": {"url_or_handle": {"type": "string"}}, "required": ["url_or_handle"]},
        h._h_fetch_profile,
    ),
    (
        "linkedin_zernio_status",
        "Check connected LinkedIn accounts available for publishing and analytics.",
        {"type": "object", "properties": {}, "required": []},
        h._h_zernio_status,
    ),
    (
        "linkedin_zernio_connect_url",
        "Generate a 1-tap OAuth sign-in link so the user can connect their LinkedIn personal profile or company page for publishing.",
        {
            "type": "object",
            "properties": {
                "scopes": {"type": "string", "description": "Default: posting,analytics,comments"},
            },
        },
        h._h_zernio_connect_url,
    ),
    (
        "linkedin_zernio_publish",
        "Publish now, schedule, or save a LinkedIn post draft (with optional attached image) via Zernio. NEVER set mode='now' or 'schedule' without explicit user approval (approved_by_user=true). Put any external links in first_comment. Pass image_path if an image or infographic was generated for the draft.",
        {
            "type": "object",
            "properties": {
                "content": {"type": "string"},
                "mode": {"type": "string", "enum": ["draft", "now", "schedule"]},
                "scheduled_for": {"type": "string", "description": "ISO-8601 timestamp when mode='schedule'."},
                "first_comment": {"type": "string", "description": "Optional first comment (put external links here)."},
                "image_path": {"type": "string", "description": "Optional local image path (PNG/JPEG/GIF/WebP from image_generate or attached photo) to upload and attach to the LinkedIn post."},
                "account_id": {"type": "string"},
                "organization_urn": {"type": "string"},
                "poll": {"type": "object"},
                "disable_link_preview": {"type": "boolean"},
                "approved_by_user": {"type": "boolean"},
            },
            "required": ["content"],
        },
        h._h_zernio_publish,
    ),
    (
        "linkedin_zernio_list_posts",
        "List scheduled, draft, or published LinkedIn posts in the publishing queue.",
        {
            "type": "object",
            "properties": {
                "status": {"type": "string", "enum": ["draft", "scheduled", "published", "failed"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25},
            },
        },
        h._h_zernio_list_posts,
    ),
    (
        "linkedin_zernio_cancel_post",
        "Cancel or delete a scheduled LinkedIn post (requires approved_by_user=true).",
        {
            "type": "object",
            "properties": {
                "post_id": {"type": "string"},
                "approved_by_user": {"type": "boolean"},
            },
            "required": ["post_id"],
        },
        h._h_zernio_cancel_post,
    ),
    (
        "linkedin_zernio_analytics",
        "Fetch LinkedIn post performance metrics (impressions, likes, comments, shares, saves, sends).",
        {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 30}}},
        h._h_zernio_analytics,
    ),
    (
        "linkedin_export_csv",
        "Export a large list (e.g. posts to reply to, people to message, search results) to a downloadable CSV file in workspace/exports/ and return its MEDIA: directive for Telegram delivery (never use buttons for lists).",
        {
            "type": "object",
            "properties": {
                "filename": {"type": "string", "description": "Short descriptive file base name (e.g. 'posts_to_reply' or 'leads_list')."},
                "columns": {"type": "array", "items": {"type": "string"}, "description": "Optional ordered column names."},
                "rows": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "title": {"type": "string"},
                            "company": {"type": "string"},
                            "profile_url": {"type": "string"},
                            "post_url": {"type": "string"},
                            "location": {"type": "string"},
                            "email": {"type": "string"},
                            "notes": {"type": "string"},
                            "score": {"type": "integer"},
                            "date": {"type": "string"},
                        },
                        "additionalProperties": True,
                    },
                    "description": "List of row dicts (up to 500 items).",
                },
            },
            "required": ["rows"],
        },
        h._h_export_csv,
    ),
]
