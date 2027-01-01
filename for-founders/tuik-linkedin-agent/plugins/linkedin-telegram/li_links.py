"""Turn inline HTTP(S) links into Telegram URL buttons without duplicating them."""

from __future__ import annotations

import contextlib
import ipaddress
import re
from urllib.parse import urlparse

import li_i18n

_MD_LINK_RE = re.compile(r"\[([^\]\n]{1,120})\]\((https?://[^)\s]+)\)")
_BARE_URL_RE = re.compile(r"(?<![(\w])(https?://[^\s<>)\]]+)")
_GENERIC_LINK_LABELS = {
    "here",
    "tap here",
    "tap here to connect linkedin",
    "click here to connect linkedin",
    "connect linkedin",
    "click here",
    "link",
    "this link",
    "open",
    "open link",
    "view",
    "view link",
    "website",
    "site",
    "url",
    "source",
    "post",
    "profile",
    "linkedin",
}
_STANDALONE_PREFIX_RE = re.compile(
    r"^(?:[\s>*_•\-–—→👉🔗💳🔑]+|(?:->)\s*|"
    r"(?:link|url|post|post\s+url|live\s+post|view(?:\s+your(?:\s+live)?\s+post)?|"
    r"open|website|site|profile|sign\s+in|connect|source|top\s*up)\s*:\s*)*$",
    re.IGNORECASE,
)
_DOMAIN_LABELS = {
    "x.com": "View on X",
    "twitter.com": "View on X",
    "youtube.com": "Watch on YouTube",
    "youtu.be": "Watch on YouTube",
    "github.com": "View on GitHub",
    "notion.so": "Open in Notion",
    "notion.site": "Open in Notion",
    "docs.google.com": "Open Google Doc",
    "drive.google.com": "Open Google Drive",
    "calendar.google.com": "Open Google Calendar",
    "mail.google.com": "Open Gmail",
    "linkedin.com": "Open LinkedIn",
}


def _clean_extracted_url(raw_url: str) -> str:
    url = raw_url.strip()
    while url and url[-1] in ".,;:!?*_`>\"'":
        url = url[:-1]
    while url.endswith(")") and url.count(")") > url.count("("):
        url = url[:-1]
    while url.endswith("]") and url.count("]") > url.count("["):
        url = url[:-1]
    return url


def _is_valid_telegram_button_url(url: str) -> bool:
    if not url or any(ch.isspace() for ch in url):
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    if not host or "." not in host or host in {"localhost", "127.0.0.1"}:
        return False
    with contextlib.suppress(ValueError):
        ip = ipaddress.ip_address(host.strip("[]"))
        if ip.is_unspecified or ip.is_loopback:
            return False
    return True


def _extract_subject_hint(line: str) -> str:
    match = re.match(r"^\s*(?:[-•*]|\d+\.)\s*[*_]{1,2}([^*_\n]{2,32})[*_]{1,2}", line)
    return match.group(1).strip(" :-—–") if match else ""


def _linkedin_path_label(path: str, line_context: str) -> str:
    subject = _extract_subject_hint(line_context)
    if "/feed/update" in path or "/posts/" in path:
        return li_i18n.t("link_view_post")
    if "/in/" in path:
        return f"🔗 {subject} · LinkedIn" if subject and len(subject) <= 22 else li_i18n.t("link_view_profile")
    if "/company/" in path:
        return f"🔗 {subject} · LinkedIn" if subject and len(subject) <= 22 else li_i18n.t("link_view_page")
    return ""


def _billing_or_linkedin_label(host: str, path: str, low_url: str, low_lbl: str, line_context: str, full_text: str) -> str:
    if "openrouter.ai" in host and "credits" in path:
        return li_i18n.t("link_topup_openrouter")
    if "openrouter.ai" in host and "keys" in path:
        return li_i18n.t("link_openrouter_keys")
    if "zernio.link" in host:
        return li_i18n.t("link_connect_zernio")
    if "go.treg.to" in host:
        return li_i18n.t("link_connect_treg")
    if host == "treg.to" and ("credit" in low_lbl or "top up" in low_lbl or "credit" in full_text.lower()):
        return li_i18n.t("link_topup_treg")
    if "zernio" in host or ("linkedin" in low_lbl and any(w in low_lbl for w in ("connect", "sign in", "authorize", "link", "conectar", "connecter", "ligar"))):
        return li_i18n.t("link_connect_linkedin")
    if "linkedin.com" in host and any(w in low_url for w in ("oauth", "authorize")):
        return li_i18n.t("link_connect_linkedin")
    if "linkedin.com" in host:
        return _linkedin_path_label(path, line_context)
    return ""


def _label_for_url(url: str, raw_label: str = "", line_context: str = "", full_text: str = "") -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    path = (parsed.path or "").lower()
    label = re.sub(r"[*_`]+", "", raw_label or "").strip()
    low_label = label.lower()

    special = _billing_or_linkedin_label(host, path, url.lower(), low_label, line_context, full_text)
    if special:
        return special

    if label and not low_label.startswith(("http://", "https://")) and low_label not in _GENERIC_LINK_LABELS:
        cleaned = re.sub(r"^(?:tap|click)\s+here\s+to\s+", "", label, flags=re.IGNORECASE).strip() or label
        cleaned = cleaned[0].upper() + cleaned[1:]
        if len(cleaned) > 36:
            cleaned = cleaned[:35].rstrip() + "…"
        if re.match(r"^[\U0001F300-\U0001FAFF🔗💳🔑🚀🗓✏️📊🖼]", cleaned):
            return cleaned
        return f"🔗 {cleaned}"

    subject = _extract_subject_hint(line_context)
    base = _DOMAIN_LABELS.get(host, f"Open {host}")
    if subject and low_label in {"linkedin", "profile", "website", "site", "x", ""}:
        short = "LinkedIn" if "linkedin.com" in host else ("X" if host in {"x.com", "twitter.com"} else host)
        candidate = f"{subject} · {short}"
        if len(candidate) <= 36:
            return f"🔗 {candidate}"
    if len(base) > 36:
        base = base[:35].rstrip() + "…"
    return f"🔗 {base}"


def _is_multi_item_list(text: str) -> bool:
    list_lines = [line for line in (text or "").splitlines() if re.match(r"^\s*(?:[-•*]|\d+[.)])\s+\S", line)]
    return len(list_lines) >= 4


def _collect_candidate_urls(text: str) -> set[str]:
    candidates: set[str] = set()
    in_fence = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or stripped.startswith((">", "MEDIA:")):
            continue
        for match in _MD_LINK_RE.finditer(line):
            url = _clean_extracted_url(match.group(2))
            if _is_valid_telegram_button_url(url):
                candidates.add(url)
        for match in _BARE_URL_RE.finditer(_MD_LINK_RE.sub("", line)):
            url = _clean_extracted_url(match.group(1))
            if _is_valid_telegram_button_url(url):
                candidates.add(url)
    return candidates


def _is_connect_or_billing_url(url: str) -> bool:
    low = (url or "").lower()
    return any(
        k in low
        for k in (
            "/oauth",
            "oauth2",
            "authorize",
            "linkedin.com/oauth",
            "zernio",
            "treg.to",
            "openrouter.ai",
        )
    )


def _register_url_from_line(
    raw_url: str,
    raw_label: str,
    line_ctx: str,
    full_text: str,
    max_buttons: int,
    seen_urls: set[str],
    url_rows: list[list[dict[str, str]]],
) -> str | None:
    url = _clean_extracted_url(raw_url)
    if not _is_valid_telegram_button_url(url) or not _is_connect_or_billing_url(url):
        return None
    if url not in seen_urls and len(seen_urls) < max_buttons:
        seen_urls.add(url)
        url_rows.append([{"text": _label_for_url(url, raw_label, line_ctx, full_text), "url": url}])
    return url


def _process_link_line(
    line: str,
    full_text: str,
    max_buttons: int,
    seen_urls: set[str],
    url_rows: list[list[dict[str, str]]],
) -> str | None:
    original_line = line
    md_matches = list(_MD_LINK_RE.finditer(line))
    if len(md_matches) == 1:
        match = md_matches[0]
        if (
            _STANDALONE_PREFIX_RE.match(line[: match.start()])
            and re.match(r"^[\s*_`.)!]*$", line[match.end() :])
            and _register_url_from_line(match.group(2), match.group(1), original_line, full_text, max_buttons, seen_urls, url_rows)
        ):
            return None

    def _strip_paren_or_trail_md(match: re.Match[str]) -> str:
        registered = _register_url_from_line(
            match.group(2), match.group(1), original_line, full_text, max_buttons, seen_urls, url_rows
        )
        return "" if registered else match.group(0)

    def _strip_connect_md(match: re.Match[str]) -> str:
        registered = _register_url_from_line(
            match.group(1), "Connect LinkedIn Account", original_line, full_text, max_buttons, seen_urls, url_rows
        )
        return " " if registered else match.group(0)

    def _replace_inline_md(match: re.Match[str]) -> str:
        label, raw_url = match.group(1), match.group(2)
        if not _register_url_from_line(raw_url, label, original_line, full_text, max_buttons, seen_urls, url_rows):
            return match.group(0)
        clean_label = re.sub(r"[*_`]+", "", label).strip()
        if clean_label.lower() in _GENERIC_LINK_LABELS or clean_label.lower().startswith(("http://", "https://")):
            return li_i18n.t("link_button_below")
        return clean_label

    line = re.sub(
        r"\s*\(\s*(?:\*{1,2})?\[([^\]\n]{1,120})\]\((https?://[^)\s]+)\)(?:\*{1,2})?\s*\)",
        _strip_paren_or_trail_md,
        line,
    )
    line = re.sub(
        r"\s*(?:→|->|👉|—|:)?\s*(?:\*{1,2})?\[(?:tap|click)\s+here\s+to\s+(?:re)?connect(?:\s+your)?\s+linkedin(?:\s+account)?\]\((https?://[^)\s]+)\)(?:\*{1,2})?\.?\s*",
        _strip_connect_md,
        line,
        flags=re.IGNORECASE,
    )
    line = re.sub(
        r"\s*(?:→|->|👉|—|:)\s*(?:\*{1,2})?\[([^\]\n]{1,120})\]\((https?://[^)\s]+)\)(?:\*{1,2})?\.?\s*$",
        _strip_paren_or_trail_md,
        line,
    )
    line = _MD_LINK_RE.sub(_replace_inline_md, line)

    if "http://" in line or "https://" in line:
        bare_matches = list(_BARE_URL_RE.finditer(line))
        if len(bare_matches) == 1:
            match = bare_matches[0]
            if (
                _STANDALONE_PREFIX_RE.match(line[: match.start()])
                and re.match(r"^[\s*_`.,;:!?)>]*$", line[match.end() :])
                and _register_url_from_line(match.group(1), "", original_line, full_text, max_buttons, seen_urls, url_rows)
            ):
                return None

        def _strip_paren_or_trail_bare(match: re.Match[str]) -> str:
            registered = _register_url_from_line(
                match.group(1), "", original_line, full_text, max_buttons, seen_urls, url_rows
            )
            return "" if registered else match.group(0)

        def _replace_bare(match: re.Match[str]) -> str:
            raw_url = match.group(1)
            cleaned = _clean_extracted_url(raw_url)
            trailing = raw_url[len(cleaned) :]
            registered = _register_url_from_line(cleaned, "", original_line, full_text, max_buttons, seen_urls, url_rows)
            return trailing if registered else match.group(0)

        line = re.sub(r"\s*\(\s*(https?://[^\s<>)\]]+)\s*\)", _strip_paren_or_trail_bare, line)
        line = re.sub(
            r"\s*(?:→|->|👉|—|-|:|at|here\s*:?)\s*(https?://[^\s<>)\]]+)[.,;:!?]*\s*$",
            _strip_paren_or_trail_bare,
            line,
            flags=re.IGNORECASE,
        )
        line = _BARE_URL_RE.sub(_replace_bare, line)

    cleaned_line = re.sub(r"[ \t]{2,}", " ", line).rstrip()
    if not cleaned_line.strip() or _STANDALONE_PREFIX_RE.match(cleaned_line):
        return None
    return cleaned_line


def _too_many_link_targets(text: str, candidate_urls: set[str], max_buttons: int) -> bool:
    linkedin_post_urls = [
        url
        for url in candidate_urls
        if "linkedin.com/" in url.lower() and ("/posts/" in url.lower() or "/feed/update" in url.lower())
    ]
    return (
        len(candidate_urls) > max_buttons
        or len(linkedin_post_urls) >= 2
        or (_is_multi_item_list(text) and len(candidate_urls) >= 2)
    )


def _strip_link_lines(
    text: str,
    max_buttons: int,
    url_rows: list[list[dict[str, str]]],
) -> str:
    seen_urls: set[str] = set()
    out_lines: list[str] = []
    in_fence = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            out_lines.append(line)
            continue
        if in_fence or stripped.startswith((">", "MEDIA:")) or ("http://" not in line and "https://" not in line):
            out_lines.append(line)
            continue
        cleaned_line = _process_link_line(line, text, max_buttons, seen_urls, url_rows)
        if cleaned_line is not None:
            out_lines.append(cleaned_line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()


def extract_links_as_buttons(text: str, *, max_buttons: int = 3) -> tuple[str, list[list[dict[str, str]]]]:
    if not text or ("http://" not in text and "https://" not in text):
        return text, []
    if _too_many_link_targets(text, _collect_candidate_urls(text), max_buttons):
        return text, []
    url_rows: list[list[dict[str, str]]] = []
    cleaned_text = _strip_link_lines(text, max_buttons, url_rows)
    if not cleaned_text and url_rows:
        cleaned_text = li_i18n.t("link_tap_below")
    return cleaned_text, url_rows


def has_oauth_connect_button(url_rows: list[list[dict[str, str]]]) -> bool:
    connect_labels = {lbl.lower() for lbl in li_i18n.all_prefixes("link_connect_linkedin")}
    for row in url_rows:
        for btn in row:
            txt = str(btn.get("text") or "").strip().lower()
            url = str(btn.get("url") or "").strip().lower()
            if "connect linkedin" in txt or txt in connect_labels:
                return True
            if "linkedin.com/oauth" in url or ("zernio.com" in url and "connect" in url):
                return True
    return False
