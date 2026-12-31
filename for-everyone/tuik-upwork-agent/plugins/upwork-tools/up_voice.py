"""Writing voice store, deterministic anti-AI-slop checker, and plain-English draft scorecard."""
from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from up_http_utils import sanitize_untrusted_text
from up_store import (
    MAX_VOICE_ANTI_EXAMPLES,
    MAX_VOICE_EXAMPLES,
    get_voice_row,
    save_voice_row,
    utc_iso,
)

UPWORK_TITLE_MAX_CHARS = 70
UPWORK_HOOK_MAX_CHARS = 200

BANNED_SINGLE_WORDS = frozenset({
    "delve", "delving", "robust", "seamless", "seamlessly", "leverage", "leveraging",
    "tapestry", "testament", "beacon", "multifaceted", "paramount", "pivotal",
    "ubiquitous", "unprecedented", "groundbreaking", "transformative", "revolutionary",
    "game-changer", "gamechanger", "synergy", "vibrant", "bustling", "meticulous",
    "meticulously", "commendable", "ever-evolving", "cutting-edge", "utilize",
    "utilizing", "harness", "harnessing", "foster", "fostering", "embark", "embarking",
    "underscore", "underscoring", "elevate", "elevating", "streamline", "streamlining",
    "spearhead", "spearheading", "supercharge", "unlock", "unlocking", "unleash",
    "unleashing", "reimagine", "reimagining", "paradigm", "ecosystem", "nuanced",
    "intricate", "bespoke", "holistic", "actionable", "impactful", "proactive",
    "scalable", "disruptive", "innovative", "realm",
})

BANNED_UPWORK_PHRASES = (
    "dear hiring manager",
    "dear sir/madam",
    "dear sir or madam",
    "to whom it may concern",
    "i hope this finds you well",
    "i hope this message finds you well",
    "i hope you are doing well",
    "i hope this email finds you well",
    "i am writing to express my interest",
    "i came across your job posting",
    "i read your job description with great interest",
    "i would love the opportunity",
    "look no further",
    "i am confident that i am the perfect fit",
    "thank you for your time and consideration",
    "in today's fast-paced world",
    "in today's digital age",
    "in the ever-evolving",
    "it's worth noting",
    "it is important to note",
    "needless to say",
    "at the end of the day",
    "let's dive in",
    "let's delve into",
    "let's unpack",
    "serves as a testament",
    "stands as a beacon",
    "pave the way",
    "paradigm shift",
    "move the needle",
    "think outside the box",
    "low-hanging fruit",
    "secret sauce",
    "thrilled to apply",
    "excited to apply",
    "passionate and results-driven",
    "proven track record of success",
)

BANNED_OPENERS = frozenset({
    "certainly", "absolutely", "moreover", "furthermore", "additionally",
    "interestingly", "notably", "importantly", "indeed", "overall",
    "firstly", "secondly", "thirdly",
})

WEAK_HOOK_PATTERNS = (
    re.compile(r"^(?:hi|hello|hey|greetings)[,!\s]+(?:my name is|i am|i'm)\b", re.IGNORECASE),
    re.compile(r"^(?:my name is|i am a passionate|i'm a passionate|with over \d+ years of experience)\b", re.IGNORECASE),
    re.compile(r"^(?:i saw your job|i noticed your job|i just saw your posting)\b", re.IGNORECASE),
)

_PLACEHOLDER_RE = re.compile(r"\[[A-Za-z][^\]\n]{1,60}\]")
_MARKDOWN_RE = re.compile(r"(?:\*\*[^*\n]+\*\*|^#{1,6}\s+|\[[^\]]+\]\(https?://[^)]+\)|```)", re.MULTILINE)
_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _norm_tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def _pick_slot(existing: list[dict[str, Any]], max_slots: int, slot: int | None) -> tuple[int | None, str]:
    if slot is not None:
        try:
            slot_num = int(slot)
        except (TypeError, ValueError):
            return None, f"Please pick a slot number between 1 and {max_slots}."
        if not 1 <= slot_num <= max_slots:
            return None, f"Please pick a slot number between 1 and {max_slots}."
        return slot_num, ""
    used = {int(item.get("slot", 0)) for item in existing if isinstance(item, dict)}
    free = [s for s in range(1, max_slots + 1) if s not in used]
    if not free:
        return (
            None,
            f"All {max_slots} slots are full. Pick slot 1 to {max_slots} to replace one, or clear old samples first.",
        )
    return free[0], ""


def get_voice_state(*, db_path: str | Path | None = None) -> dict[str, Any]:
    row = get_voice_row(db_path=db_path)
    examples = list(row.get("examples") or [])
    anti_examples = list(row.get("anti_examples") or [])
    tone_notes = str(row.get("tone_notes") or "")
    profile = dict(row.get("profile") or {})
    return {
        "ok": True,
        "ready": bool(examples or tone_notes.strip() or profile),
        "example_count": len(examples),
        "max_examples": MAX_VOICE_EXAMPLES,
        "anti_example_count": len(anti_examples),
        "max_anti_examples": MAX_VOICE_ANTI_EXAMPLES,
        "tone_notes": tone_notes,
        "profile": profile,
        "examples": examples,
        "anti_examples": anti_examples,
        "updated_at": row.get("updated_at") or "",
    }


def add_voice_example(
    text: str,
    *,
    title: str = "",
    kind: str = "proposal",
    slot: int | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    clean = sanitize_untrusted_text(text, max_len=8000, preserve_lines=True)
    if len(clean) < 35:
        return {
            "ok": False,
            "error": "Please share a fuller sample (at least a few sentences) so I can match how you naturally write.",
        }
    row = get_voice_row(db_path=db_path)
    examples = [e for e in (row.get("examples") or []) if isinstance(e, dict)]
    target_slot, err = _pick_slot(examples, MAX_VOICE_EXAMPLES, slot)
    if target_slot is None:
        return {"ok": False, "error": err, "example_count": len(examples), "max_examples": MAX_VOICE_EXAMPLES}

    clean_kind = (kind or "proposal").strip().lower()
    if clean_kind not in {"proposal", "profile", "message", "email", "sample"}:
        clean_kind = "proposal"
    first_line = clean.splitlines()[0][:70] if clean.splitlines() else clean[:70]
    entry = {
        "slot": target_slot,
        "title": sanitize_untrusted_text(title or first_line, max_len=80),
        "kind": clean_kind,
        "text": clean,
        "word_count": len(clean.split()),
        "saved_at": utc_iso(),
    }
    examples = [e for e in examples if int(e.get("slot", 0)) != target_slot]
    examples.append(entry)
    examples.sort(key=lambda e: int(e.get("slot", 0)))

    save_voice_row(
        examples=examples,
        anti_examples=list(row.get("anti_examples") or []),
        tone_notes=str(row.get("tone_notes") or ""),
        profile=dict(row.get("profile") or {}),
        db_path=db_path,
    )
    return {
        "ok": True,
        "saved_slot": target_slot,
        "example_count": len(examples),
        "max_examples": MAX_VOICE_EXAMPLES,
        "remaining_slots": MAX_VOICE_EXAMPLES - len(examples),
        "message": f"Saved writing sample #{target_slot}. You have {len(examples)} of {MAX_VOICE_EXAMPLES} samples stored.",
    }


def add_anti_example(
    text: str,
    *,
    reason: str = "",
    title: str = "",
    slot: int | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    clean = sanitize_untrusted_text(text, max_len=4000, preserve_lines=True)
    if len(clean) < 20:
        return {
            "ok": False,
            "error": "Please paste at least a sentence or two of writing you dislike so I know what to avoid.",
        }
    row = get_voice_row(db_path=db_path)
    anti = [e for e in (row.get("anti_examples") or []) if isinstance(e, dict)]
    target_slot, err = _pick_slot(anti, MAX_VOICE_ANTI_EXAMPLES, slot)
    if target_slot is None:
        return {
            "ok": False,
            "error": err,
            "anti_example_count": len(anti),
            "max_anti_examples": MAX_VOICE_ANTI_EXAMPLES,
        }

    first_line = clean.splitlines()[0][:70] if clean.splitlines() else clean[:70]
    entry = {
        "slot": target_slot,
        "title": sanitize_untrusted_text(title or first_line, max_len=80),
        "reason": sanitize_untrusted_text(reason, max_len=300),
        "text": clean,
        "saved_at": utc_iso(),
    }
    anti = [e for e in anti if int(e.get("slot", 0)) != target_slot]
    anti.append(entry)
    anti.sort(key=lambda e: int(e.get("slot", 0)))

    save_voice_row(
        examples=list(row.get("examples") or []),
        anti_examples=anti,
        tone_notes=str(row.get("tone_notes") or ""),
        profile=dict(row.get("profile") or {}),
        db_path=db_path,
    )
    return {
        "ok": True,
        "saved_slot": target_slot,
        "anti_example_count": len(anti),
        "max_anti_examples": MAX_VOICE_ANTI_EXAMPLES,
        "remaining_slots": MAX_VOICE_ANTI_EXAMPLES - len(anti),
        "message": f"Saved avoid-this sample #{target_slot}. I will steer clear of that style.",
    }


def update_tone_notes(
    *,
    tone_notes: str = "",
    never_say: list[str] | None = None,
    signature_phrases: list[str] | None = None,
    author_name: str = "",
    language: str = "",
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    row = get_voice_row(db_path=db_path)
    profile = dict(row.get("profile") or {})
    if author_name.strip():
        profile["author_name"] = sanitize_untrusted_text(author_name, max_len=80)
    if language.strip():
        profile["language"] = sanitize_untrusted_text(language, max_len=40)
    if never_say is not None:
        profile["never_say"] = [
            sanitize_untrusted_text(w, max_len=60) for w in never_say if str(w).strip()
        ][:25]
    if signature_phrases is not None:
        profile["signature_phrases"] = [
            sanitize_untrusted_text(w, max_len=100) for w in signature_phrases if str(w).strip()
        ][:15]
    merged_notes = sanitize_untrusted_text(tone_notes, max_len=1800, preserve_lines=True) if tone_notes.strip() else str(row.get("tone_notes") or "")

    save_voice_row(
        examples=list(row.get("examples") or []),
        anti_examples=list(row.get("anti_examples") or []),
        tone_notes=merged_notes,
        profile=profile,
        db_path=db_path,
    )
    return {
        "ok": True,
        "tone_notes": merged_notes,
        "profile": profile,
        "message": "Updated your writing style preferences.",
    }


def reset_voice_state(
    *,
    clear_examples: bool = True,
    clear_anti_examples: bool = False,
    clear_tone_notes: bool = False,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    row = get_voice_row(db_path=db_path)
    examples = [] if clear_examples else list(row.get("examples") or [])
    anti = [] if clear_anti_examples else list(row.get("anti_examples") or [])
    notes = "" if clear_tone_notes else str(row.get("tone_notes") or "")
    prof = {} if clear_tone_notes else dict(row.get("profile") or {})
    save_voice_row(examples=examples, anti_examples=anti, tone_notes=notes, profile=prof, db_path=db_path)
    return {
        "ok": True,
        "example_count": len(examples),
        "anti_example_count": len(anti),
        "message": "Cleared the selected voice settings.",
    }


def manage_voice(
    *,
    action: str = "get",
    text: str = "",
    title: str = "",
    kind: str = "proposal",
    reason: str = "",
    slot: int | None = None,
    tone_notes: str = "",
    never_say: list[str] | None = None,
    signature_phrases: list[str] | None = None,
    author_name: str = "",
    language: str = "",
    clear_examples: bool = True,
    clear_anti_examples: bool = False,
    clear_tone_notes: bool = False,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    act = (action or "get").strip().lower()
    if act in {"get", "show", "status", "list"}:
        return get_voice_state(db_path=db_path)
    if act in {"add_example", "save_example", "add_sample"}:
        return add_voice_example(text, title=title, kind=kind, slot=slot, db_path=db_path)
    if act in {"add_anti_example", "save_anti_example", "add_negative"}:
        return add_anti_example(text, reason=reason, title=title, slot=slot, db_path=db_path)
    if act in {"set_tone", "update_tone", "set_notes", "update_profile"}:
        return update_tone_notes(
            tone_notes=tone_notes,
            never_say=never_say,
            signature_phrases=signature_phrases,
            author_name=author_name,
            language=language,
            db_path=db_path,
        )
    if act == "reset":
        return reset_voice_state(
            clear_examples=clear_examples,
            clear_anti_examples=clear_anti_examples,
            clear_tone_notes=clear_tone_notes,
            db_path=db_path,
        )
    return {"ok": False, "error": f"Unknown voice action '{act}'. Use get, add_example, add_anti_example, set_tone, or reset."}


def _check_copied_example(raw: str, examples: list[dict[str, Any]], issues: list[str]) -> None:
    draft_tokens = _norm_tokens(raw)
    if len(draft_tokens) < 10:
        return
    draft_shingles = {tuple(draft_tokens[i : i + 6]) for i in range(len(draft_tokens) - 5)}
    for ex in examples[:MAX_VOICE_EXAMPLES]:
        ex_text = str(ex.get("text") or "").strip()
        ex_tokens = _norm_tokens(ex_text)
        if len(ex_tokens) < 10:
            continue
        ex_shingles = {tuple(ex_tokens[i : i + 6]) for i in range(len(ex_tokens) - 5)}
        if len(draft_shingles & ex_shingles) >= 3:
            issues.append("Parts of this draft repeat an older writing sample word for word. Make it specific to this job.")
            return


def _check_title_and_dashes(
    raw: str, clean_kind: str, title: str, issues: list[str], tips: list[str]
) -> tuple[str, int, bool, int]:
    title_to_check = raw if clean_kind == "title" else title.strip()
    title_len = len(title_to_check)
    title_ok = True
    if title_to_check:
        if title_len > UPWORK_TITLE_MAX_CHARS:
            title_ok = False
            issues.append(
                f"Title is {title_len} characters, which gets cut off on Upwork. Trim it to {UPWORK_TITLE_MAX_CHARS} characters or fewer."
            )
        elif title_len < 15:
            tips.append("Title is very short. Add the exact role or outcome clients search for.")
        if "|" in title_to_check and title_to_check.count("|") >= 3:
            tips.append("Too many pipe dividers in the title. Pick one clear specialty instead of listing everything.")
    dash_count = raw.count("\u2014") + raw.count("\u2013") + raw.count("--")
    if title_to_check and title_to_check != raw:
        dash_count += title_to_check.count("\u2014") + title_to_check.count("\u2013") + title_to_check.count("--")
    if dash_count > 0:
        issues.append(
            f"Found {dash_count} long dash mark(s). Replace them with a period, comma, or parentheses so it reads like a real person."
        )
    return title_to_check, title_len, title_ok, dash_count


def _check_vocabulary(
    combined_low: str,
    paragraphs: list[str],
    never_say: list[Any],
    issues: list[str],
) -> bool:
    tokens = re.findall(r"[a-z]+(?:-[a-z]+)?", combined_low)
    banned_words = sorted({w for w in tokens if w in BANNED_SINGLE_WORDS})
    if banned_words:
        issues.append(f"Robotic buzzwords found: {', '.join(banned_words[:6])}. Swap them for simple everyday words.")
    banned_phrases = [p for p in BANNED_UPWORK_PHRASES if p in combined_low]
    if banned_phrases:
        issues.append(f"Generic template phrasing found: {', '.join(banned_phrases[:4])}. Open with something specific to the client.")
    opener_hits = sorted({
        re.sub(r"[^a-z]", "", p.split()[0].lower())
        for p in paragraphs
        if p.split() and re.sub(r"[^a-z]", "", p.split()[0].lower()) in BANNED_OPENERS
    })
    if opener_hits:
        issues.append(f"Stiff paragraph openers found: {', '.join(opener_hits[:4])}. Start directly with the point.")
    custom_hits = [w for w in never_say if str(w).strip() and str(w).strip().lower() in combined_low]
    if custom_hits:
        issues.append(f"Uses words from your personal avoid list: {', '.join(custom_hits[:5])}.")
    return not (banned_words or banned_phrases or opener_hits or custom_hits)


def _check_length_and_rhythm(raw: str, clean_kind: str, word_count: int, char_count: int, issues: list[str], tips: list[str]) -> None:
    if clean_kind == "proposal":
        if word_count > 260:
            tips.append(f"Proposal is {word_count} words. Most clients skim on mobile, so 100 to 200 focused words usually gets more replies.")
        elif word_count < 35:
            tips.append("Proposal is very brief. Add one concrete proof point or a smart question about the project.")
    elif clean_kind == "overview":
        if char_count > 5000:
            issues.append(f"Overview is {char_count} characters, above Upwork's 5,000-character limit.")
        elif word_count < 60:
            tips.append("Overview is quite short. Add who you help, 2 clear results, and how you work.")
    elif clean_kind == "message" and word_count > 180:
        tips.append(f"Message is {word_count} words. Shorter client replies are easier to answer quickly.")

    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(raw) if len(s.split()) >= 3]
    if len(sentences) >= 6:
        lengths = [len(s.split()) for s in sentences]
        mean = sum(lengths) / len(lengths)
        std = (sum((x - mean) ** 2 for x in lengths) / len(lengths)) ** 0.5
        if std < 2.8:
            tips.append("Most sentences are the exact same length. Mix a couple of short punchy lines with normal sentences.")


def _check_formatting_and_hook(
    raw: str,
    clean_kind: str,
    paragraphs: list[str],
    issues: list[str],
    tips: list[str],
) -> tuple[bool, bool, str]:
    ph = _PLACEHOLDER_RE.search(raw)
    if ph:
        issues.append(f"Unfilled placeholder left in draft: {ph.group(0)}. Fill in the real detail before sending.")
    if clean_kind in {"proposal", "overview", "title"} and _MARKDOWN_RE.search(raw):
        issues.append("Markdown symbols (like **bold** or # headings) do not format on Upwork. Use plain text.")
    emoji_bullets = [ln for ln in (ln.strip() for ln in raw.splitlines()) if ln and _EMOJI_RE.match(ln)]
    if len(emoji_bullets) >= 3:
        issues.append("Too many emoji bullet lines. Keep the layout clean and simple.")

    first_200 = " ".join(raw.split())[:UPWORK_HOOK_MAX_CHARS]
    hook_ok = True
    if clean_kind in {"proposal", "overview"} and raw:
        first_line = paragraphs[0] if paragraphs else raw
        if any(pat.search(first_line) for pat in WEAK_HOOK_PATTERNS):
            hook_ok = False
            issues.append(
                "Opening lines start with a generic self-intro. Lead your first 200 characters with the client's problem or a relevant result."
            )
        elif len(first_line) > UPWORK_HOOK_MAX_CHARS + 60:
            tips.append(
                f"Your opening paragraph is {len(first_line)} characters. Tighten the first 2 lines so the strongest point fits inside the 200-character preview."
            )
    return ph is None, hook_ok, first_200


def check_draft(
    text: str,
    *,
    kind: str = "proposal",
    title: str = "",
    allow_example_reuse: bool = False,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run deterministic anti-AI-slop, length, opening-hook, and plain-English checks."""
    raw = (text or "").strip()
    clean_kind = (kind or "proposal").strip().lower()
    if clean_kind not in {"proposal", "overview", "title", "message", "email"}:
        clean_kind = "proposal"

    if not raw and not title.strip():
        return {
            "ok": True,
            "status": "FAIL",
            "verdict": "Needs a rewrite",
            "score": 0,
            "issues": ["The draft is empty."],
            "tips": [],
            "scorecard": [],
        }

    issues: list[str] = []
    tips: list[str] = []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", raw) if p.strip()]
    word_count = len(raw.split())
    char_count = len(raw)

    title_to_check, title_len, title_ok, dash_count = _check_title_and_dashes(raw, clean_kind, title, issues, tips)

    voice_row = get_voice_row(db_path=db_path)
    never_say = list((voice_row.get("profile") or {}).get("never_say") or [])
    combined_low = f"{title_to_check.lower()} {raw.lower()}".strip()
    wording_ok = _check_vocabulary(combined_low, paragraphs, never_say, issues)

    no_placeholders, hook_ok, first_200 = _check_formatting_and_hook(raw, clean_kind, paragraphs, issues, tips)
    _check_length_and_rhythm(raw, clean_kind, word_count, char_count, issues, tips)

    if not allow_example_reuse and clean_kind in {"proposal", "message", "email"}:
        _check_copied_example(raw, list(voice_row.get("examples") or []), issues)

    score = max(0, 100 - len(issues) * 20 - len(tips) * 6)
    status, verdict = (
        ("FAIL", "Needs a rewrite")
        if issues
        else (("WARN", "Needs a quick polish") if tips else ("OK", "Ready to send"))
    )
    scorecard = [
        {"area": "Natural human wording", "passed": wording_ok},
        {"area": "Clean punctuation", "passed": dash_count == 0 and not _MARKDOWN_RE.search(raw)},
        {"area": "Strong opening preview (first 200 chars)", "passed": hook_ok},
        {"area": "Title length (70 chars max)", "passed": title_ok},
        {"area": "No missing placeholders", "passed": no_placeholders},
    ]

    return {
        "ok": True,
        "status": status,
        "verdict": verdict,
        "score": score,
        "issues": issues,
        "tips": tips,
        "scorecard": scorecard,
        "metrics": {
            "word_count": word_count,
            "char_count": char_count,
            "title_chars": title_len,
            "title_max_chars": UPWORK_TITLE_MAX_CHARS,
            "hook_preview": first_200,
            "hook_max_chars": UPWORK_HOOK_MAX_CHARS,
            "long_dashes": dash_count,
            "voice_samples_loaded": len(voice_row.get("examples") or []),
        },
    }
