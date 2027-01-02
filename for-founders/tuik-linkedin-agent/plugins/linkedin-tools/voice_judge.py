"""LLM-based Voice Alignment & Simplicity Judge for LinkedIn drafts.

Complements deterministic fast checks in checker.py by evaluating subtle human-voice
fit that regexes cannot reliably judge:
- Stiff, academic, or overcomplicated English words the author would never use
- Generic AI LinkedIn cadence, lecturing tone, or preachy advice wrap-ups
- Story flow continuity vs disconnected one-liner punches
- Subtle anecdote/closing reuse from the author's saved past posts

Uses Python stdlib + OpenRouter JSON chat completions (zero extra dependencies) and
degrades gracefully when offline, unconfigured, or disabled via env.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from typing import Any
import urllib.error

from http_utils import (
    OPENROUTER_CHAT_URL,
    build_openrouter_chat_request,
    extract_json_object,
    read_bounded,
    resolve_openrouter_key,
    urlopen_checked,
)
try:
    from openai import OpenAI
except ImportError:
    OpenAI = None  # type: ignore[assignment,misc]
from pydantic import BaseModel, Field

_LOG = logging.getLogger("linkedin_tools.voice_judge")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_JUDGE_MODEL = "deepseek/deepseek-v4.1-flash-1214"
_JUDGE_CLIENTS: dict[tuple[str, float], Any] = {}
_VERDICT_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_VERDICT_TTL_S = 120.0


class WordSwap(BaseModel):
    quoted: str = Field(default="", description="Exact word or phrase from the draft to replace.")
    simple_fix: str = Field(default="", description="Plain everyday spoken replacement.")
    why: str = Field(default="", description="Short reason why it sounded stiff or AI-written.")


class VoiceJudgeVerdict(BaseModel):
    passed: bool = Field(default=True, description="True only when fails is empty and both scores are >= 6.")
    voice_match_score: int = Field(default=8, description="Score 1-10 for alignment with the author's saved voice profile and examples.")
    simplicity_score: int = Field(default=8, description="Score 1-10 for plain, humanized spoken English without AI slop.")
    fails: list[str] = Field(default_factory=list, description="Hard blockers that must be rewritten before showing the user.")
    warns: list[str] = Field(default_factory=list, description="Optional minor polish notes.")
    word_swaps: list[WordSwap] = Field(default_factory=list, description="Concrete phrase replacements.")

_SYSTEM_PROMPT = (
    "You are a ruthless, practical LinkedIn writing editor checking whether a draft truly sounds like "
    "the author's real writing — or smells like AI.\n\n"
    "Return ONLY compact valid JSON (keep each string concise, max 25 words; max 4 fails, max 3 warns, max 5 word_swaps) with keys:\n"
    '  "passed": boolean,\n'
    '  "voice_match_score": integer 1-10,\n'
    '  "simplicity_score": integer 1-10,\n'
    '  "fails": list of strings (hard blockers that MUST be rewritten before showing the user),\n'
    '  "warns": list of strings (optional minor polish),\n'
    '  "word_swaps": list of {"quoted": string, "simple_fix": string, "why": string}\n\n'
    "Judge fairly against these 4 criteria (reserve 'fails' ONLY for clear blockers; minor polish goes in 'warns'):\n"
    "1. PLAIN EVERYDAY ENGLISH & NO OVERCOMPLICATION: Compare the vocabulary in the draft to the author's "
    "saved real posts. FAIL only if the draft uses genuine AI buzzwords or stiff, corporate, or fancy essay words/metaphors "
    "the author would never say (examples: 'deliberate', 'solid foundations', 'raising the bar', 'passes inspection', "
    "'shortcuts waiting to break', 'mistake X for Y', 'weak strategy', 'holds up before', 'overlooked', "
    "'rescue a messy', 'delve', 'leverage', 'tapestry', 'paradigm'). "
    "NEVER fail plain, ordinary spoken English phrases (like 'awkward conversation', 'real job', 'messy', 'by hand', "
    "'falling behind', 'moving fast') — those are normal human words, NOT AI slop! Suggest plain replacements in word_swaps.\n"
    "2. CONNECTED STORY, AUTHOR CADENCE & NO BLANDNESS: On posts (kind='post'), FIRST respect the author's saved "
    "sentence_rhythm and saved_real_posts formatting — if the author's own real posts use short one-idea-per-line paragraphs "
    "with blank lines between them (or clean ↳/> lists), DO NOT penalize short-line spacing or tell them to merge into essay blocks! "
    "FAIL if the post reads like generic 2nd-person lecturing ('When teams do X, you must...'), ends with a moralizing guru slogan "
    "('X is not a strategy'), contains broken/confusing pronoun references, OR feels like a bloodless, overly cautious summary "
    "stripped of the author's actual directness, opinion, and rhythm shown in saved_real_posts. "
    "On short opening hooks (kind='hook', or a 2-line opening pair under 30 words), IGNORE full-post length and development rules "
    "(do NOT fail a hook for being short or lacking a full story). Only FAIL a hook if it uses AI slop buzzwords, clichés, or unclear gibberish. "
    "On comments and replies (kind='comment' or 'reply'), IGNORE post formatting rules (do NOT ask for short line breaks, "
    "colon setups, multi-paragraph rhythm, or personal stories). A real comment or reply by this author is SHORT — "
    "strictly 1 crisp spoken sentence (8–18 words, max 24 words total, single paragraph) — "
    "direct, humanized, matching the author's saved voice_profile talking naturally to a peer. "
    "FAIL a comment or reply if it: (a) has more than 1 sentence or exceeds 24 words total, "
    "(b) opens with or contains hollow praise ('Congrats on...', 'Congratulations...', 'Thanks for putting...', 'Great post', 'Spot on', 'Love this'), "
    "(c) uses 'Not X, it\\'s Y' or 'X, not Y' antithesis formulas ('buying the fix, not the software', 'isn\\'t about X, it\\'s about Y'), "
    "(d) uses reply-guy or AI essay formulas ('Agree on X. The part I\\'d push on is Y', 'The thing that matters:', "
    "'What makes or breaks', '...is the smart part', 'Most X fail because...', 'How are you deciding...', fake '..' pauses), "
    "or (e) invents first-person claims ('I\\'ve seen...', 'I\\'d rather...') not in saved posts. "
    "If a comment/reply is 1 short plain spoken sentence (<=24 words) with zero antithesis ('X, not Y' / 'not X, it\\'s Y'), "
    "zero opening hollow praise ('Congrats on...', 'Great post', 'Spot on', 'Love this'), zero AI buzzwords, and zero invented first-person claims, "
    "you MUST set fails=[], voice_match_score>=8, simplicity_score>=8, and passed=true. "
    "CRITICAL FOR COMMENTS/REPLIES: Because comments/replies are capped at 1 sentence (<=24 words), NEVER fail a comment or reply for "
    "being a direct claim/directive without a story, lacking first-person experience, using 2nd-person ('Keep X...', 'Try Y...'), "
    "or using 'instead of' — put any optional stylistic notes in 'warns', NEVER in 'fails'. "
    "When suggesting word_swaps for a comment, rewrite into 1 single blunt 8–18 word everyday spoken sentence (never 2 sentences).\n"
    "3. AUTHENTIC VOICE, ANTI-SLOP & NO FORCED TICS: FAIL if the draft uses 'Not X, it\\'s Y' / 'X, not Y' contrast formulas, "
    "engagement-bait CTAs ('Comment YES', 'Like if you agree', 'Thoughts?'), moralizing slogans ('X is not a strategy'), "
    "forces gimmicky transition crutches ('Let me guess:'), or drifts away from the author's `voice_profile` (`tone_summary`, `sentence_rhythm`, `never_say`).\n"
    "4. NO COPIED ANECDOTES: Unless allow_example_reuse is true, FAIL ONLY if the draft copies a specific anecdote, "
    "specific named model/bug stack, or near-verbatim closing line from a saved past post. NEVER fail merely because "
    "the user intentionally asked to write a fresh post on a related theme or topic.\n\n"
    "Scoring rule: set passed=true whenever fails is empty ([]). Only fail when there is a real blocker worth rewriting. "
    "Be concrete: quote the exact offending words in fails and word_swaps."
)


def _format_examples(examples: list[Any], neg_examples: list[Any]) -> tuple[list[str], list[str]]:
    ex_blocks = [
        f"[Past Real Post #{ex.get('slot', '?')}]\n{str(ex['text']).strip()[:1500]}"
        for ex in examples[:4]
        if isinstance(ex, dict) and str(ex.get("text") or "").strip()
    ]
    neg_blocks = []
    for neg in neg_examples[:2]:
        if isinstance(neg, dict) and str(neg.get("text") or "").strip():
            why = f" (Reason hated: {neg['reason']})" if neg.get("reason") else ""
            neg_blocks.append(f"[Anti-Example #{neg.get('slot', '?')}{why}]\n{str(neg['text']).strip()[:800]}")
    return ex_blocks, neg_blocks


def _build_judge_prompt(
    draft: str,
    *,
    kind: str,
    voice_state: dict[str, Any],
    allow_example_reuse: bool,
) -> tuple[str, str]:
    profile = dict(voice_state.get("profile") or {})
    ex_blocks, neg_blocks = _format_examples(
        list(voice_state.get("examples") or []),
        list(voice_state.get("negative_examples") or []),
    )
    user_payload = {
        "kind": kind,
        "allow_example_reuse": allow_example_reuse,
        "voice_profile": {
            "tone_summary": profile.get("tone_summary", ""),
            "sentence_rhythm": profile.get("sentence_rhythm", ""),
            "never_say": profile.get("never_say", []),
            "emoji_policy": profile.get("emoji_policy", ""),
            "hashtag_policy": profile.get("hashtag_policy", ""),
        },
        "saved_real_posts": ex_blocks,
        "negative_examples": neg_blocks,
        "candidate_draft": draft,
    }
    return _SYSTEM_PROMPT, json.dumps(user_payload, ensure_ascii=False)


def _get_judge_client(resolved_key: str, timeout_s: float) -> Any:
    cache_key = (resolved_key, timeout_s)
    client = _JUDGE_CLIENTS.get(cache_key)
    if client is None and OpenAI is not None:
        if len(_JUDGE_CLIENTS) >= 8:
            _JUDGE_CLIENTS.clear()
        client = OpenAI(
            api_key=resolved_key,
            base_url=OPENROUTER_BASE_URL,
            timeout=timeout_s,
            max_retries=1,
            default_headers={
                "HTTP-Referer": "https://tuik.ai",
                "X-OpenRouter-Title": "Tuik LinkedIn Agent Voice Judge",
            },
        )
        _JUDGE_CLIENTS[cache_key] = client
    return client


def _call_judge_api(
    *,
    judge_model: str,
    resolved_key: str,
    sys_prompt: str,
    user_msg: str,
    timeout_s: float,
) -> tuple[dict[str, Any] | None, str]:
    if OpenAI is not None:
        try:
            client = _get_judge_client(resolved_key, timeout_s)
            parse_fn = getattr(getattr(client, "chat", None), "completions", None)
            beta_fn = getattr(getattr(getattr(client, "beta", None), "chat", None), "completions", None)
            parse_call = getattr(parse_fn, "parse", None) or getattr(beta_fn, "parse", None)
            if callable(parse_call):
                completion = parse_call(
                    model=judge_model,
                    messages=[
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_msg},
                    ],
                    temperature=0.1,
                    max_tokens=420,
                    response_format=VoiceJudgeVerdict,
                    extra_body={"reasoning": {"effort": "none"}},
                )
                msg = completion.choices[0].message if getattr(completion, "choices", None) else None
                parsed = getattr(msg, "parsed", None) if msg is not None else None
                if isinstance(parsed, BaseModel):
                    return parsed.model_dump(), ""
                raw_content = getattr(msg, "content", None) if msg is not None else None
                if isinstance(raw_content, str) and raw_content.strip():
                    verdict = extract_json_object(raw_content)
                    if verdict:
                        return verdict, ""
        except Exception as exc:
            _LOG.debug("OpenAI voice judge failed, falling back to urllib: %s", exc)

    req = build_openrouter_chat_request(
        api_key=resolved_key,
        model=judge_model,
        sys_prompt=sys_prompt,
        user_msg=user_msg,
        title="Tuik LinkedIn Agent Voice Judge",
        max_tokens=420,
        temperature=0.1,
    )
    try:
        with urlopen_checked(req, timeout=timeout_s) as resp:
            payload = json.loads(read_bounded(resp).decode("utf-8"))
        content = str((((payload.get("choices") or [{}])[0]).get("message") or {}).get("content") or "")
        verdict = extract_json_object(content)
        return (verdict, "") if verdict else (None, "invalid_json_response")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError) as exc:
        return None, f"request_error:{type(exc).__name__}"


def _parse_score(raw_val: Any) -> int:
    try:
        return int(raw_val)
    except (TypeError, ValueError):
        return 8


def _missing_verdict_fail(swaps: list[dict[str, Any]], voice_score: int, simplicity_score: int) -> str:
    if swaps:
        swap_txt = "; ".join(
            f"'{s.get('quoted')}' -> '{s.get('simple_fix', 'simpler wording')}'" for s in swaps[:4]
        )
        return f"Voice/simplicity check flagged stiff or unnatural wording: {swap_txt}"
    return (
        f"Voice/simplicity check scored below threshold (voice={voice_score}/10, "
        f"simplicity={simplicity_score}/10): rewrite in simpler everyday English matching the saved posts."
    )


def _normalize_verdict(verdict: dict[str, Any], judge_model: str, *, kind: str = "post") -> dict[str, Any]:
    fails = [str(x).strip() for x in (verdict.get("fails") or []) if str(x).strip()]
    warns = [str(x).strip() for x in (verdict.get("warns") or []) if str(x).strip()]
    swaps = [s for s in (verdict.get("word_swaps") or []) if isinstance(s, dict) and s.get("quoted")]

    voice_score = _parse_score(verdict.get("voice_match_score", 8))
    simplicity_score = _parse_score(verdict.get("simplicity_score", 8))
    min_voice = 7 if kind == "post" else 6
    passed = bool(verdict.get("passed", not fails)) and not fails and voice_score >= min_voice and simplicity_score >= 6

    if not passed and not fails:
        fails.append(_missing_verdict_fail(swaps, voice_score, simplicity_score))

    return {
        "ran": True,
        "model": judge_model,
        "passed": passed,
        "voice_match_score": voice_score,
        "simplicity_score": simplicity_score,
        "fails": fails,
        "warns": warns,
        "word_swaps": swaps[:6],
    }


def judge_voice_and_simplicity(
    draft: str,
    *,
    kind: str = "post",
    voice_state: dict[str, Any] | None = None,
    allow_example_reuse: bool = False,
    api_key: str | None = None,
    model: str | None = None,
    timeout_s: float = 12.0,
) -> dict[str, Any]:
    """Run an LLM editor check comparing the draft against the author's saved voice & examples."""
    if os.environ.get("LINKEDIN_DISABLE_LLM_JUDGE", "").strip().lower() in {"1", "true", "yes"}:
        return {"ran": False, "skipped_reason": "disabled_by_env"}
    if kind not in {"post", "comment", "reply"}:
        return {"ran": False, "skipped_reason": "unsupported_kind"}

    resolved_key = resolve_openrouter_key(api_key)
    if not resolved_key:
        return {"ran": False, "skipped_reason": "missing_openrouter_api_key"}

    state = voice_state or {}
    if not state.get("examples") and not (state.get("profile") or {}).get("filled"):
        return {"ran": False, "skipped_reason": "no_saved_voice_profile"}

    judge_model = (model or os.environ.get("LINKEDIN_VOICE_JUDGE_MODEL") or DEFAULT_JUDGE_MODEL).strip()
    sys_prompt, user_msg = _build_judge_prompt(
        draft,
        kind=kind,
        voice_state=state,
        allow_example_reuse=allow_example_reuse,
    )
    cache_key = hashlib.sha256(f"{judge_model}\0{user_msg}".encode()).hexdigest()
    now_mono = time.monotonic()
    cached = _VERDICT_CACHE.get(cache_key)
    if cached is not None and (now_mono - cached[0]) < _VERDICT_TTL_S:
        return dict(cached[1])
    verdict, err = _call_judge_api(
        judge_model=judge_model,
        resolved_key=resolved_key,
        sys_prompt=sys_prompt,
        user_msg=user_msg,
        timeout_s=timeout_s,
    )
    if verdict is None:
        return {"ran": False, "skipped_reason": err}
    normalized = _normalize_verdict(verdict, judge_model, kind=kind)
    if len(_VERDICT_CACHE) >= 32:
        _VERDICT_CACHE.clear()
    _VERDICT_CACHE[cache_key] = (now_mono, dict(normalized))
    return normalized


__all__ = [
    "DEFAULT_JUDGE_MODEL",
    "OPENROUTER_CHAT_URL",
    "judge_voice_and_simplicity",
]
