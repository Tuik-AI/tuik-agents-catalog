"""Deterministic anti-AI-slop and 2026 LinkedIn algorithm draft checker.

Used silently by the writing subagent before presenting a finished draft; never
exposed to end users as raw technical tables.
"""

from __future__ import annotations

import re
from typing import Any

import voice_judge

BANNED_SINGLE_WORDS = {
    "delve", "delving", "tapestry", "testament", "beacon", "multifaceted",
    "paramount", "pivotal", "ubiquitous", "unprecedented", "groundbreaking",
    "transformative", "revolutionary", "game-changer", "gamechanger", "synergy",
    "seamless", "seamlessly", "vibrant", "bustling", "meticulous", "meticulously",
    "commendable", "ever-evolving", "cutting-edge", "robust",
    "utilize", "utilizing", "harness", "harnessing", "foster",
    "fostering", "embark", "embarking", "underscore", "underscoring", "elevate",
    "elevating", "streamline", "streamlining", "spearhead", "spearheading",
    "supercharge", "unlock", "unlocking", "unleash", "unleashing", "reimagine",
    "reimagining", "landscape", "realm", "paradigm", "ecosystem", "nuanced",
    "intricate", "bespoke", "holistic", "actionable", "impactful", "proactive",
    "scalable", "disruptive", "innovative", "deliberate", "deliberately",
    "livable",
}

BANNED_PHRASES = [
    "in today's fast-paced world",
    "in today's digital age",
    "in the ever-evolving",
    "it's worth noting",
    "it is important to note",
    "needless to say",
    "at the end of the day",
    "in conclusion",
    "let's dive in",
    "let's delve into",
    "let's unpack",
    "here's the thing",
    "the bottom line is",
    "serves as a testament",
    "stands as a beacon",
    "pave the way",
    "tip of the iceberg",
    "double-edged sword",
    "paradigm shift",
    "move the needle",
    "think outside the box",
    "low-hanging fruit",
    "deep dive",
    "silent killer",
    "secret sauce",
    "humbled and honored",
    "thrilled to announce",
    "excited to share",
    "let's be frank",
    "i predict",
    "let's talk about",
    "let's explore",
    "solid foundations",
    "raising the bar",
    "raises the bar",
    "raise the bar",
    "passes inspection",
    "pass inspection",
    "waiting to break",
    "weak strategy",
]

BANNED_OPENERS = {
    "certainly", "absolutely", "sure", "moreover", "furthermore",
    "additionally", "interestingly", "notably", "importantly", "indeed",
    "overall", "firstly", "secondly", "thirdly",
}

MARKDOWN_RE = re.compile(r"(?:\*\*[^*\n]+\*\*|^#{1,6}\s+|\[[^\]]+\]\(https?://[^)]+\)|```)", re.MULTILINE)
PLACEHOLDER_RE = re.compile(r"\[[A-Za-z][^\]\n]{1,60}\]")
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
HASHTAG_RE = re.compile(r"(?<![\w/#.])#[A-Za-z0-9_]+")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def _norm_tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def _count_hashtags(raw: str) -> int:
    # URL fragments (#anchor) are not hashtags.
    return len(HASHTAG_RE.findall(URL_RE.sub(" ", raw)))


def _example_overlap_reason(
    draft_tokens: list[str],
    draft_shingles: set[tuple[str, ...]],
    draft_tail: str,
    ex_clean: str,
) -> str:
    ex_tokens = _norm_tokens(ex_clean)
    if len(ex_tokens) >= 5:
        ex_shingles = {tuple(ex_tokens[i : i + 5]) for i in range(len(ex_tokens) - 4)}
        if len(draft_shingles & ex_shingles) >= 2:
            return (
                "Draft reuses phrasing, anecdotes, or examples from a previous saved post — "
                "write 100% original material unless the user explicitly asked to reference an old post."
            )
    ex_lines = [ln.strip() for ln in ex_clean.splitlines() if ln.strip()]
    ex_tail = " ".join(_norm_tokens(ex_lines[-1])) if ex_lines else ""
    if ex_tail and len(ex_tail.split()) >= 3 and (
        ex_tail in " ".join(draft_tokens) or (draft_tail and ex_tail == draft_tail)
    ):
        return (
            "Draft copies the closing line or signature line of a previous saved post — "
            "write a fresh ending that belongs to this story."
        )
    return ""


def _check_originality(
    raw: str,
    prior_examples: list[str] | None,
    allow_example_reuse: bool,
    fails: list[str],
) -> None:
    if allow_example_reuse or not prior_examples:
        return
    draft_tokens = _norm_tokens(raw)
    if len(draft_tokens) < 8:
        return
    draft_shingles = {tuple(draft_tokens[i : i + 5]) for i in range(len(draft_tokens) - 4)}
    draft_lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    draft_tail = " ".join(_norm_tokens(draft_lines[-1])) if draft_lines else ""

    for ex in prior_examples:
        ex_clean = (ex or "").strip()
        if not ex_clean:
            continue
        reason = _example_overlap_reason(draft_tokens, draft_shingles, draft_tail, ex_clean)
        if reason:
            fails.append(reason)
            return


def _check_formatting_and_links(raw: str, kind: str, fails: list[str]) -> None:
    if MARKDOWN_RE.search(raw):
        fails.append("Markdown syntax detected (**bold**, # headings, [links](url), or ```). LinkedIn requires plain text.")
    if kind == "post":
        ph = PLACEHOLDER_RE.search(raw)
        if ph:
            fails.append(f"Bracketed placeholder detected ({ph.group(0)}). Replace with real wording before saving.")
    urls = URL_RE.findall(raw)
    if kind == "post" and urls:
        fails.append(f"External URL in post body ({urls[0]}). Move all links to the first comment to avoid reach suppression.")


def _check_hook_and_rehook(
    paragraphs: list[str],
    kind: str,
    hook_word_target: int,
    warns: list[str],
) -> tuple[int, int, int]:
    hook = paragraphs[0] if paragraphs else ""
    rehook = paragraphs[1] if len(paragraphs) > 1 else ""
    hook_words = len(hook.split())
    rehook_words = len(rehook.split())
    fold_chars = len(hook) + (2 + len(rehook) if rehook else 0)
    if kind != "post":
        return hook_words, rehook_words, fold_chars

    warn_limit = max(hook_word_target + 4, 12)
    if hook.isupper() and len(hook) > 8:
        warns.append("All-caps first line — carry intensity with word choice, never ALL CAPS.")
    if hook_words > warn_limit:
        warns.append(f"Hook is {hook_words} words (aim for ~{hook_word_target} words max to stop the scroll cleanly).")
    if rehook and rehook_words > warn_limit:
        warns.append(f"Re-hook is {rehook_words} words (aim for ~{hook_word_target} words max so it earns the '... see more' click).")
    if fold_chars > 175:
        warns.append(f"Hook + re-hook is {fold_chars} chars (mobile fold cuts around ~140 chars).")
    return hook_words, rehook_words, fold_chars


def _collect_slop_hits(low: str, paragraphs: list[str]) -> tuple[list[str], list[str], list[str]]:
    tokens = re.findall(r"[a-z]+(?:-[a-z]+)?", low)
    found_words = sorted({w for w in tokens if w in BANNED_SINGLE_WORDS})
    found_phrases = [p for p in BANNED_PHRASES if p in low]
    opener_hits = sorted(
        {
            re.sub(r"[^a-z]", "", p.split()[0].lower())
            for p in paragraphs
            if p.split() and re.sub(r"[^a-z]", "", p.split()[0].lower()) in BANNED_OPENERS
        }
    )
    return found_words, found_phrases, opener_hits


def _check_short_form(raw: str, paragraphs: list[str], kind: str, fails: list[str]) -> None:
    if kind not in {"comment", "reply"}:
        return
    if ".." in raw and "..." not in raw:
        fails.append("Fake '..' double-dot pause detected — write normal plain punctuation.")
    if ";" in raw:
        fails.append("Semicolon detected — use a short period or comma in casual comments.")
    if len(paragraphs) > 1:
        fails.append(f"{kind.title()} has {len(paragraphs)} paragraphs — keep it as 1 short spoken sentence (8–18 words, max 24).")
    comment_sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(raw) if s.strip()]
    if len(comment_sentences) > 1:
        fails.append(
            f"{kind.title()} has {len(comment_sentences)} sentences — keep it strictly 1 sentence (8–18 words, max 24 words total)."
        )


def _check_slop_and_bait(
    raw: str,
    low: str,
    paragraphs: list[str],
    kind: str,
    fails: list[str],
    warns: list[str],
) -> None:
    found_words, found_phrases, opener_hits = _collect_slop_hits(low, paragraphs)
    if found_words:
        fails.append(f"Banned AI vocabulary found: {', '.join(found_words[:6])}.")
    if found_phrases:
        fails.append(f"Banned AI cliché phrase(s) found: {', '.join(found_phrases[:4])}.")
    if opener_hits:
        fails.append(f"Banned AI opener(s) found: {', '.join(opener_hits[:4])}.")

    emoji_bullets = [ln for ln in (ln.strip() for ln in raw.splitlines()) if ln and _EMOJI_RE.match(ln)]
    if len(emoji_bullets) >= 3:
        fails.append(f"Emoji-bullet list detected ({len(emoji_bullets)} lines start with emojis) — strong AI slop signal.")
    _check_short_form(raw, paragraphs, kind, fails)


def _broetry_findings(raw: str, paragraphs: list[str]) -> tuple[int, float]:
    single_sentence_short = [
        ("\n" not in p and len([s for s in SENTENCE_SPLIT_RE.split(p) if s.strip()]) <= 1 and len(p.split()) <= 14)
        for p in paragraphs
    ]
    max_run = 0
    run = 0
    for is_short_single in single_sentence_short:
        run = run + 1 if is_short_single else 0
        max_run = max(max_run, run)
    ratio = sum(1 for x in single_sentence_short if x) / len(paragraphs) if paragraphs else 0.0
    return max_run, ratio


def _user_prefers_short_lines(voice_state: dict[str, Any] | None) -> bool:
    if not isinstance(voice_state, dict):
        return False
    profile = voice_state.get("profile") or {}
    rhythm = str(profile.get("sentence_rhythm") or "").lower()
    if any(tok in rhythm for tok in ("short line", "one idea per line", "line break", "one-line", "staccato")):
        return True
    for ex in (voice_state.get("examples") or [])[:4]:
        if isinstance(ex, dict):
            ex_paras = [p.strip() for p in re.split(r"\n\s*\n", str(ex.get("text") or "")) if p.strip()]
            if len(ex_paras) >= 6:
                _, ex_ratio = _broetry_findings(str(ex.get("text") or ""), ex_paras)
                if ex_ratio >= 0.55:
                    return True
    return False


def _check_broetry_and_variance(
    raw: str,
    paragraphs: list[str],
    kind: str,
    fails: list[str],
    warns: list[str],
    voice_state: dict[str, Any] | None = None,
) -> None:
    prefers_short = _user_prefers_short_lines(voice_state)
    if kind == "post" and len(paragraphs) >= 6 and not prefers_short:
        max_run, ratio = _broetry_findings(raw, paragraphs)
        if max_run >= 6 or (len(paragraphs) >= 10 and ratio >= 0.80):
            warns.append(
                "Many consecutive standalone one-line paragraphs — make sure each line builds naturally on the previous one."
            )

    sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(raw) if len(s.split()) >= 3]
    if len(sentences) >= 6 and not prefers_short:
        lengths = [len(s.split()) for s in sentences]
        mean = sum(lengths) / len(lengths)
        variance = sum((x - mean) ** 2 for x in lengths) / len(lengths)
        if (variance ** 0.5) < 3.2:
            warns.append("Sentence lengths are overly uniform (AI cadence signal). Mix short punchy lines with longer 18–26 word sentences.")


def _check_punctuation_and_cadence(
    raw: str,
    paragraphs: list[str],
    kind: str,
    allow_emojis: bool,
    max_hashtags: int,
    fails: list[str],
    warns: list[str],
    voice_state: dict[str, Any] | None = None,
) -> tuple[int, int]:
    em_dashes = raw.count("—") + raw.count("–") + raw.count("--")
    if em_dashes > 0:
        fails.append(f"Found {em_dashes} em/en dash(es) ('—', '–', or '--'). Hard limit is 0 — use periods, commas, or parentheses.")

    hashtag_count = _count_hashtags(raw)
    if hashtag_count > max(max_hashtags + 1, 3):
        fails.append(f"Too many hashtags ({hashtag_count}; use 0–{max_hashtags} max so the post doesn't look spammy).")
    elif hashtag_count > max_hashtags:
        warns.append(f"{hashtag_count} hashtags found — 0–{max_hashtags} is cleaner for 2026 LinkedIn.")

    if not allow_emojis and _EMOJI_RE.search(raw):
        warns.append("Emojis detected, but your saved writing style prefers zero emojis.")

    _check_broetry_and_variance(raw, paragraphs, kind, fails, warns, voice_state=voice_state)
    return em_dashes, hashtag_count


def _check_length_limits(kind: str, word_count: int, char_count: int, fails: list[str], warns: list[str]) -> None:
    if kind == "post":
        if char_count > 3000:
            fails.append(f"Post exceeds LinkedIn's 3,000-character limit ({char_count} chars).")
        elif word_count > 450:
            warns.append(f"Post is {word_count} words — consider tightening to 150–350 words unless long-form depth is intentional.")
    elif kind in {"comment", "reply"}:
        if word_count > 24:
            fails.append(f"{kind.title()} is {word_count} words — max for a 1-sentence {kind} is 24 words (aim for 8–18 words).")
        elif word_count > 18:
            warns.append(f"{kind.title()} is {word_count} words — tighter 8–18 word 1-sentence {kind}s sound much more human.")


def _apply_voice_judge(
    raw: str,
    kind: str,
    voice_state: dict[str, Any] | None,
    allow_example_reuse: bool,
    fails: list[str],
    warns: list[str],
) -> dict[str, Any]:
    judge_res = voice_judge.judge_voice_and_simplicity(
        raw,
        kind=kind,
        voice_state=voice_state or {},
        allow_example_reuse=allow_example_reuse,
    )
    if judge_res.get("ran"):
        for item in judge_res.get("fails") or []:
            if item not in fails:
                fails.append(item)
        for item in judge_res.get("warns") or []:
            if item not in warns:
                warns.append(item)
    return judge_res


def check_linkedin_post(
    text: str,
    *,
    kind: str = "post",
    allow_emojis: bool = True,
    max_hashtags: int = 2,
    hook_word_target: int = 8,
    prior_examples: list[str] | None = None,
    allow_example_reuse: bool = False,
    voice_state: dict[str, Any] | None = None,
    llm_judge: bool = False,
) -> dict[str, Any]:
    raw = (text or "").strip()
    if not raw:
        return {"status": "FAIL", "score": 0, "fails": ["Draft is empty."], "warns": [], "metrics": {}}

    fails: list[str] = []
    warns: list[str] = []
    low = raw.lower()
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", raw) if p.strip()]
    word_count = len(raw.split())

    _check_originality(raw, prior_examples, allow_example_reuse, fails)
    _check_formatting_and_links(raw, kind, fails)
    hook_words, rehook_words, fold_chars = _check_hook_and_rehook(paragraphs, kind, hook_word_target, warns)
    _check_slop_and_bait(raw, low, paragraphs, kind, fails, warns)
    em_dashes, hashtag_count = _check_punctuation_and_cadence(
        raw, paragraphs, kind, allow_emojis, max_hashtags, fails, warns, voice_state=voice_state
    )
    _check_length_limits(kind, word_count, len(raw), fails, warns)

    judge_res: dict[str, Any] = {"ran": False, "skipped_reason": "not_requested"}
    if llm_judge:
        if fails:
            judge_res = {"ran": False, "skipped_reason": "deterministic_fails"}
        else:
            judge_res = _apply_voice_judge(raw, kind, voice_state, allow_example_reuse, fails, warns)

    score = max(0, 100 - (len(fails) * 20) - (len(warns) * 7))
    status = "FAIL" if fails else ("WARN" if warns else "OK")
    return {
        "status": status,
        "score": score,
        "fails": fails,
        "warns": warns,
        "metrics": {
            "word_count": word_count,
            "char_count": len(raw),
            "paragraph_count": len(paragraphs),
            "hook_words": hook_words,
            "rehook_words": rehook_words,
            "fold_chars": fold_chars,
            "em_dashes": em_dashes,
            "hashtags": hashtag_count,
            "llm_voice_judge": judge_res,
        },
    }
