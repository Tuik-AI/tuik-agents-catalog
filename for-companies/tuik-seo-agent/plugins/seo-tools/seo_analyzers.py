"""Deterministic $0 local Python SEO & AEO analyzers for tuik-seo-agent.

100% Python standard library (html.parser, json, re, urllib.parse, xml.etree.ElementTree).
Produces both Plain-English Simple Mode findings and Pro/Technical details.
"""
from __future__ import annotations

from collections import Counter, deque
from html.parser import HTMLParser
import json
import re
from typing import Any
import unicodedata
from urllib.parse import urljoin, urlparse
import xml.etree.ElementTree as ET

try:
    from .seo_http_utils import (
        normalize_domain,
        safe_fetch_text,
        sanitize_untrusted_text,
        validate_public_http_url,
    )
except ImportError:
    from seo_http_utils import (
        normalize_domain,
        safe_fetch_text,
        sanitize_untrusted_text,
        validate_public_http_url,
    )

# Proportional character width table for Google Desktop SERP titles (Arial ~20px, safe <= 580px)
_ARIAL_20PX_WIDTHS: dict[str, float] = {
    " ": 5.6,
    "!": 5.6,
    '"': 7.1,
    "#": 11.1,
    "$": 11.1,
    "%": 17.8,
    "&": 13.3,
    "'": 3.8,
    "(": 6.7,
    ")": 6.7,
    "*": 7.8,
    "+": 11.7,
    ",": 5.6,
    "-": 6.7,
    ".": 5.6,
    "/": 5.6,
    "0": 11.1,
    "1": 11.1,
    "2": 11.1,
    "3": 11.1,
    "4": 11.1,
    "5": 11.1,
    "6": 11.1,
    "7": 11.1,
    "8": 11.1,
    "9": 11.1,
    ":": 5.6,
    ";": 5.6,
    "<": 11.7,
    "=": 11.7,
    ">": 11.7,
    "?": 11.1,
    "@": 20.3,
    "A": 13.3,
    "B": 13.3,
    "C": 14.4,
    "D": 14.4,
    "E": 13.3,
    "F": 12.2,
    "G": 15.6,
    "H": 14.4,
    "I": 5.6,
    "J": 10.0,
    "K": 13.3,
    "L": 11.1,
    "M": 16.7,
    "N": 14.4,
    "O": 15.6,
    "P": 13.3,
    "Q": 15.6,
    "R": 14.4,
    "S": 13.3,
    "T": 12.2,
    "U": 14.4,
    "V": 13.3,
    "W": 18.9,
    "X": 13.3,
    "Y": 13.3,
    "Z": 12.2,
    "[": 5.6,
    "\\": 5.6,
    "]": 5.6,
    "^": 9.4,
    "_": 11.1,
    "`": 6.7,
    "a": 11.1,
    "b": 11.1,
    "c": 10.0,
    "d": 11.1,
    "e": 11.1,
    "f": 5.6,
    "g": 11.1,
    "h": 11.1,
    "i": 4.4,
    "j": 4.4,
    "k": 10.0,
    "l": 4.4,
    "m": 16.7,
    "n": 11.1,
    "o": 11.1,
    "p": 11.1,
    "q": 11.1,
    "r": 6.7,
    "s": 10.0,
    "t": 5.6,
    "u": 11.1,
    "v": 10.0,
    "w": 14.4,
    "x": 10.0,
    "y": 10.0,
    "z": 10.0,
    "{": 6.7,
    "|": 5.2,
    "}": 6.7,
    "~": 11.7,
    "—": 20.0,
    "–": 11.1,
    "·": 5.6,
    "•": 7.0,
}

_QA_HEADING_RE = re.compile(
    r"(?i)(?:^(?:what|why|how|when|where|who|which|can|could|does|do|is|are|should|will)\b|\?\s*$)"
)
_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'-]*")
_HTML_ENTITY_SEMI_RE = re.compile(r"&(?:#\d+|#x[0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]+);")
_EN_DASH_RANGE_RE = re.compile(r"(?<=\d)\s*–\s*(?=\d)")

_AI_PUFFERY_PHRASES: tuple[tuple[str, str], ...] = (
    (r"\bdelv(?:e|es|ed|ing)\b", "Use a direct verb like 'check', 'review', or 'look at'."),
    (r"\bunlock(?:s|ed|ing)?\b", "State the exact concrete outcome instead of 'unlock'."),
    (r"\belevat(?:e|es|ed|ing)\b", "Use a plain verb like 'improve' or 'raise'."),
    (r"\bgame[\s-]?changer\b", "Explain the measurable impact instead of 'game-changer'."),
    (r"\bseamless(?:ly)?\b", "Describe how it works in practice instead of 'seamless'."),
    (r"\btapestry\b", "Use concrete language instead of 'tapestry'."),
    (r"\bunleash(?:es|ed|ing)?\b", "Use a plain action verb."),
    (r"\bsupercharg(?:e|es|ed|ing)\b", "State the exact speed or volume gain."),
    (r"\brevolutioniz(?:e|es|ed|ing)\b", "Describe what changed specifically."),
    (r"\bcutting[\s-]?edge\b", "Name the exact feature or technology."),
    (r"\bnext[\s-]?level\b", "State the concrete difference."),
    (r"\btransformative\b", "Show the real before-and-after result."),
    (r"\bsynerg(?:y|ies|istic)\b", "Explain how the two pieces help each other."),
    (r"\bholistic\b", "List what is actually included."),
    (r"\brobust\b", "Describe what makes it reliable."),
    (r"\bharness(?:\s+the\s+power(?:\s+of)?)?\b", "Use 'use' or state the direct mechanism."),
    (r"\bembark\s+on\s+a\s+journey\b", "Cut the filler phrase."),
    (r"\bin\s+today'?s\s+(?:fast[\s-]?paced|digital|modern|ever[\s-]?evolving)\s+(?:world|landscape|era|environment)\b", "Start with the reader's problem directly."),
    (r"\bever[\s-]?evolving\b", "Drop the cliché filler."),
    (r"\bnavigate\s+the\s+complexities\b", "Say which exact task gets simpler."),
    (r"\bit(?:'s|\s+is)\s+(?:important|worth)\s+(?:to\s+note|noting)\b", "State the point directly."),
    (r"\bneedless\s+to\s+say\b", "Cut the filler phrase."),
    (r"\bat\s+the\s+end\s+of\s+the\s+day\b", "State the bottom line directly."),
    (r"\btestament\s+to\b", "Use direct evidence."),
    (r"\bdeep\s+dive\b", "Use 'breakdown', 'guide', or 'walkthrough'."),
)
_AI_PUFFERY_COMPILED = tuple((re.compile(pat, re.IGNORECASE), tip) for pat, tip in _AI_PUFFERY_PHRASES)
_NOT_JUST_BUT_RE = re.compile(r"(?i)\bnot\s+(?:just|only)\s+[^.!?\n]{2,80},\s*but\s+(?:also\s+)?")

_MONEY_PATH_HINTS = (
    "/pricing",
    "/plans",
    "/plan",
    "/use-cases",
    "/use-case",
    "/vs/",
    "/vs-",
    "/compare",
    "/alternative",
    "/tools",
    "/tool/",
    "/product",
    "/features",
    "/solutions",
    "/agents",
    "/signup",
    "/sign-up",
    "/register",
    "/demo",
    "/book",
    "/buy",
    "/checkout",
    "/templates",
)
_INFO_PATH_HINTS = (
    "/blog",
    "/guide",
    "/guides",
    "/learn",
    "/resources",
    "/articles",
    "/article",
    "/posts",
    "/post",
    "/wiki",
    "/glossary",
    "/tutorials",
    "/tutorial",
    "/how-to",
    "/docs",
)

_AI_CRAWLERS = (
    "GPTBot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "PerplexityBot",
    "ClaudeBot",
    "Google-Extended",
    "Googlebot",
    "Bingbot",
)

_CONCRETE_FACT_PATTERNS = (
    re.compile(r"(?:[$€£]\s?\d[\d,]*(?:\.\d+)?(?:\s*/\s*(?:mo|month|yr|year|seat|user))?)"),
    re.compile(r"\b\d+(?:\.\d+)?\s*%"),
    re.compile(r"\b\d+(?:\.\d+)?\s*(?:x\b|ms\b|sec(?:onds?)?\b|min(?:utes?)?\b|hours?\b|days?\b|weeks?\b|months?\b|pages?\b|users?\b|customers?\b|companies?\b)", re.IGNORECASE),
    re.compile(r"\b\d{1,3}(?:,\d{3})+\b"),
)

_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "from", "that", "this", "your", "you", "our",
        "are", "how", "what", "why", "best", "top", "guide", "about", "into", "more",
        "use", "using", "can", "get", "all", "new", "page", "site", "www", "http", "https",
        "com", "net", "org", "blog", "post", "posts", "article", "articles",
    }
)


def estimate_title_px(title: str) -> int:
    """Estimate rendered Google desktop SERP pixel width (Arial 20px, safe <= 580px)."""
    if not isinstance(title, str) or not title:
        return 0
    total = 0.0
    for ch in " ".join(title.split()):
        if ch in _ARIAL_20PX_WIDTHS:
            total += _ARIAL_20PX_WIDTHS[ch]
        elif unicodedata.east_asian_width(ch) in ("W", "F"):
            total += 20.0
        elif ch.isupper():
            total += 13.5
        else:
            total += 11.0
    return int(round(total))


class _PageDOMParser(HTMLParser):
    """Single-pass stdlib HTML parser extracting SEO, AEO, link-chrome, and JSON-LD metrics."""

    _SKIP_TEXT_TAGS = frozenset({"script", "style", "noscript", "svg", "template"})
    _CHROME_TAGS = frozenset({"header", "nav", "footer", "aside"})

    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.base_domain = normalize_domain(base_url)

        self.in_title = False
        self.title_parts: list[str] = []

        self.meta_description = ""
        self.meta_robots = ""
        self.canonical = ""
        self.og_tags: dict[str, str] = {}

        self._heading_tag: str | None = None
        self._heading_buf: list[str] = []
        self.h1_list: list[str] = []
        self.h2_list: list[str] = []
        self.h3_list: list[str] = []
        self.heading_order: list[int] = []

        self._skip_depth = 0
        self._chrome_depth = 0
        self._in_jsonld = False
        self._jsonld_buf: list[str] = []
        self.jsonld_raw_blocks: list[str] = []

        self._in_p = False
        self._p_buf: list[str] = []
        self.paragraphs: list[str] = []

        self._in_a = False
        self._a_href = ""
        self._a_in_chrome = False
        self._a_word_offset = 0
        self._a_buf: list[str] = []
        self.raw_links: list[dict[str, Any]] = []

        self.body_words: list[str] = []
        self.body_text_chunks: list[str] = []

        self.images_total = 0
        self.images_missing_alt = 0
        self.images_missing_alt_samples: list[str] = []

        self._table_stack: list[int] = []  # counts cells per active table
        self.html_table_count = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tl = tag.lower()
        attr_map = {str(k).lower(): (v or "") for k, v in attrs}

        if tl == "script":
            self._skip_depth += 1
            stype = attr_map.get("type", "").strip().lower()
            if "ld+json" in stype:
                self._in_jsonld = True
                self._jsonld_buf = []
            return
        if tl in self._SKIP_TEXT_TAGS:
            self._skip_depth += 1
            return

        if tl in self._CHROME_TAGS:
            self._chrome_depth += 1

        if tl == "title" and not self.title_parts:
            self.in_title = True
        elif tl == "meta":
            name = attr_map.get("name", "").strip().lower()
            prop = attr_map.get("property", "").strip().lower()
            content = attr_map.get("content", "").strip()
            if name == "description" and not self.meta_description:
                self.meta_description = content
            elif name in ("robots", "googlebot") and content:
                self.meta_robots = f"{self.meta_robots}, {content}".strip(", ")
            elif prop.startswith("og:") and content:
                self.og_tags[prop] = content
        elif tl == "link":
            rel_tokens = {r.strip().lower() for r in attr_map.get("rel", "").split()}
            href = attr_map.get("href", "").strip()
            if "canonical" in rel_tokens and href and not self.canonical:
                self.canonical = urljoin(self.base_url, href)
        elif tl in ("h1", "h2", "h3", "h4", "h5", "h6") and self._skip_depth == 0:
            self._heading_tag = tl
            self._heading_buf = []
            self.heading_order.append(int(tl[1]))
        elif tl == "p" and self._skip_depth == 0 and self._chrome_depth == 0:
            self._in_p = True
            self._p_buf = []
        elif tl == "a" and self._skip_depth == 0:
            href = attr_map.get("href", "").strip()
            if href:
                self._in_a = True
                self._a_href = href
                self._a_in_chrome = self._chrome_depth > 0
                self._a_word_offset = len(self.body_words)
                self._a_buf = []
        elif tl == "img" and self._skip_depth == 0:
            self.images_total += 1
            alt = attr_map.get("alt")
            if alt is None or not alt.strip():
                self.images_missing_alt += 1
                if len(self.images_missing_alt_samples) < 10:
                    src = attr_map.get("src") or attr_map.get("data-src") or ""
                    self.images_missing_alt_samples.append(sanitize_untrusted_text(src, 200))
        elif tl == "table" and self._skip_depth == 0:
            self._table_stack.append(0)
        elif tl in ("td", "th") and self._table_stack:
            self._table_stack[-1] += 1

    def handle_endtag(self, tag: str) -> None:
        tl = tag.lower()
        if tl == "script":
            if self._in_jsonld:
                raw_block = "".join(self._jsonld_buf).strip()
                if raw_block:
                    self.jsonld_raw_blocks.append(raw_block)
                self._in_jsonld = False
                self._jsonld_buf = []
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if tl in self._SKIP_TEXT_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if tl in self._CHROME_TAGS:
            self._chrome_depth = max(0, self._chrome_depth - 1)

        if tl == "title":
            self.in_title = False
        elif tl == self._heading_tag:
            text = sanitize_untrusted_text("".join(self._heading_buf), max_len=240)
            if text:
                if tl == "h1":
                    self.h1_list.append(text)
                elif tl == "h2":
                    self.h2_list.append(text)
                elif tl == "h3":
                    self.h3_list.append(text)
            self._heading_tag = None
            self._heading_buf = []
        elif tl == "p" and self._in_p:
            para = sanitize_untrusted_text("".join(self._p_buf), max_len=1200)
            if para:
                self.paragraphs.append(para)
            self._in_p = False
            self._p_buf = []
        elif tl == "a" and self._in_a:
            anchor = sanitize_untrusted_text("".join(self._a_buf), max_len=160)
            self.raw_links.append(
                {
                    "href": self._a_href,
                    "anchor": anchor,
                    "in_chrome": self._a_in_chrome,
                    "word_offset": self._a_word_offset,
                }
            )
            self._in_a = False
            self._a_href = ""
            self._a_buf = []
        elif tl == "table" and self._table_stack:
            cells = self._table_stack.pop()
            if cells >= 2:
                self.html_table_count += 1

    def handle_data(self, data: str) -> None:
        if not data:
            return
        if self._in_jsonld:
            self._jsonld_buf.append(data)
            return
        if self._skip_depth > 0:
            return
        if self.in_title:
            self.title_parts.append(data)
            return
        if self._heading_tag is not None:
            self._heading_buf.append(data)
        if self._in_p:
            self._p_buf.append(data)
        if self._in_a:
            self._a_buf.append(data)

        stripped = data.strip()
        if stripped:
            self.body_text_chunks.append(stripped)
            if self._chrome_depth == 0:
                self.body_words.extend(_WORD_RE.findall(stripped))


def _normalize_page_url(url: str) -> str:
    parsed = urlparse((url or "").strip())
    scheme = (parsed.scheme or "https").lower()
    host = (parsed.hostname or "").lower().removeprefix("www.")
    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    return f"{scheme}://{host}{path}"


def _extract_jsonld_info(blocks: list[str]) -> tuple[list[str], list[str]]:
    types: set[str] = set()
    errors: list[str] = []

    def _collect(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                _collect(item)
        elif isinstance(node, dict):
            t = node.get("@type")
            if isinstance(t, str) and t.strip():
                types.add(sanitize_untrusted_text(t, 80))
            elif isinstance(t, list):
                for sub_t in t:
                    if isinstance(sub_t, str) and sub_t.strip():
                        types.add(sanitize_untrusted_text(sub_t, 80))
            graph = node.get("@graph")
            if graph is not None:
                _collect(graph)

    for idx, raw in enumerate(blocks, start=1):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            errors.append(f"Block #{idx}: invalid JSON syntax ({exc.msg})")
            continue
        before = len(types)
        _collect(parsed)
        if len(types) == before:
            errors.append(f"Block #{idx}: missing @type field")
    return sorted(types), errors


def _classify_links(
    raw_links: list[dict[str, Any]],
    base_url: str,
    total_body_words: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    base_dom = normalize_domain(base_url)
    internal: list[dict[str, Any]] = []
    external: list[dict[str, Any]] = []
    upper_cutoff = max(1, int(total_body_words * 0.4))

    for link in raw_links:
        href = (link.get("href") or "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        resolved = urljoin(base_url, href)
        parsed = urlparse(resolved)
        if parsed.scheme.lower() not in ("http", "https"):
            continue
        target_dom = normalize_domain(resolved)
        item = {
            "url": _normalize_page_url(resolved) if target_dom == base_dom else resolved.split("#", 1)[0],
            "anchor": link.get("anchor", ""),
            "in_chrome": bool(link.get("in_chrome", False)),
            "in_upper_40_pct": (not bool(link.get("in_chrome", False)))
            and int(link.get("word_offset", 0)) <= upper_cutoff,
        }
        if base_dom and target_dom == base_dom:
            internal.append(item)
        else:
            external.append(item)
    return internal, external


def _parse_single_html(url: str, html: str) -> dict[str, Any]:
    parser = _PageDOMParser(url)
    if html:
        parser.feed(html)
        parser.close()

    title = sanitize_untrusted_text(" ".join(parser.title_parts), max_len=200)
    meta_desc = sanitize_untrusted_text(parser.meta_description, max_len=360)
    meta_robots = sanitize_untrusted_text(parser.meta_robots, max_len=120).lower()
    is_noindex = "noindex" in meta_robots
    is_nofollow = "nofollow" in meta_robots

    all_words = _WORD_RE.findall(" ".join(parser.body_text_chunks))
    word_count = len(parser.body_words) if parser.body_words else len(all_words)

    internal_links, external_links = _classify_links(parser.raw_links, url, word_count)
    jsonld_types, jsonld_errors = _extract_jsonld_info(parser.jsonld_raw_blocks)

    qa_headings = [h for h in (*parser.h2_list, *parser.h3_list) if _QA_HEADING_RE.search(h)]

    # Direct answer opening check: inspect first substantive paragraph (>= 15 words)
    opening_para = ""
    opening_words = 0
    for p in parser.paragraphs[:5]:
        wc = len(_WORD_RE.findall(p))
        if wc >= 15:
            opening_para = p
            opening_words = wc
            break
    if not opening_para and parser.paragraphs:
        opening_para = parser.paragraphs[0]
        opening_words = len(_WORD_RE.findall(opening_para))

    has_direct_lead = 30 <= opening_words <= 120

    heading_hierarchy_ok = len(parser.h1_list) == 1
    if heading_hierarchy_ok and parser.heading_order:
        prev = parser.heading_order[0]
        for lvl in parser.heading_order[1:]:
            if lvl - prev > 1:
                heading_hierarchy_ok = False
                break
            prev = lvl

    canonical_norm = _normalize_page_url(parser.canonical) if parser.canonical else ""
    url_norm = _normalize_page_url(url) if url else ""

    return {
        "title": title,
        "title_chars": len(title),
        "title_px": estimate_title_px(title),
        "meta_description": meta_desc,
        "meta_description_chars": len(meta_desc),
        "canonical": parser.canonical,
        "canonical_is_self": bool(canonical_norm and canonical_norm == url_norm),
        "meta_robots": meta_robots,
        "is_noindex": is_noindex,
        "is_nofollow": is_nofollow,
        "is_indexable": not is_noindex,
        "og_tags": {k: sanitize_untrusted_text(v, 300) for k, v in parser.og_tags.items()},
        "h1_list": parser.h1_list,
        "h1_count": len(parser.h1_list),
        "h1_text": parser.h1_list[0] if parser.h1_list else "",
        "h2_list": parser.h2_list[:40],
        "h3_list": parser.h3_list[:40],
        "heading_hierarchy_ok": heading_hierarchy_ok,
        "word_count": word_count,
        "html_chars": len(html or ""),
        "internal_links": internal_links,
        "external_links": external_links,
        "internal_link_count": len(internal_links),
        "contextual_internal_link_count": sum(1 for x in internal_links if not x["in_chrome"]),
        "external_link_count": len(external_links),
        "images_total": parser.images_total,
        "images_missing_alt": parser.images_missing_alt,
        "images_missing_alt_samples": parser.images_missing_alt_samples,
        "jsonld_blocks_count": len(parser.jsonld_raw_blocks),
        "jsonld_types": jsonld_types,
        "jsonld_errors": jsonld_errors,
        "qa_h2_count": len(qa_headings),
        "qa_headings": qa_headings[:20],
        "html_table_count": parser.html_table_count,
        "direct_answer_opening": {
            "has_direct_lead": has_direct_lead,
            "opening_words": opening_words,
            "opening_excerpt": opening_para[:400],
        },
        "body_text_excerpt": sanitize_untrusted_text(" ".join(parser.body_text_chunks), max_len=4000),
    }


def analyze_page_html(url: str, raw_html: str, js_html: str = "") -> dict[str, Any]:
    """Audit raw HTML (plus optional JS-rendered HTML for SSR parity) at $0 cost.

    Returns Plain-English + Pro issues, health_score_0_100, and grade_1_10.
    """
    raw_info = _parse_single_html(url, raw_html or "")
    issues: list[dict[str, str]] = []
    deductions = 0

    def _add_issue(
        code: str,
        severity: str,
        penalty: int,
        plain_title: str,
        plain_why: str,
        plain_fix: str,
        pro_detail: str,
    ) -> None:
        nonlocal deductions
        deductions += penalty
        dot = "🔴" if severity == "critical" else ("🟡" if severity == "warning" else "🔵")
        issues.append(
            {
                "code": code,
                "severity": severity,
                "status_emoji": dot,
                "plain_title": plain_title,
                "plain_why": plain_why,
                "plain_fix": plain_fix,
                "pro_detail": pro_detail,
            }
        )

    # SSR vs JS parity diff when js_html is provided
    ssr_parity: dict[str, Any] = {
        "checked": False,
        "ssr_parity_issue": False,
        "ssr_word_ratio": 1.0,
        "ssr_html_ratio": 1.0,
        "raw_word_count": raw_info["word_count"],
        "js_word_count": raw_info["word_count"],
        "missing_words_in_raw": 0,
        "missing_h1_in_raw": False,
        "missing_links_in_raw": 0,
        "missing_schema_in_raw": [],
    }
    if js_html and js_html.strip():
        js_info = _parse_single_html(url, js_html)
        js_words = js_info["word_count"]
        raw_words = raw_info["word_count"]
        word_ratio = round(raw_words / js_words, 3) if js_words > 0 else 1.0
        html_ratio = round(raw_info["html_chars"] / js_info["html_chars"], 3) if js_info["html_chars"] > 0 else 1.0
        missing_h1 = raw_info["h1_count"] == 0 and js_info["h1_count"] > 0
        missing_words = max(0, js_words - raw_words)
        missing_links = max(0, js_info["internal_link_count"] - raw_info["internal_link_count"])
        missing_schema = sorted(set(js_info["jsonld_types"]) - set(raw_info["jsonld_types"]))
        parity_issue = (
            missing_h1
            or (js_words >= 80 and word_ratio < 0.5)
            or (js_info["internal_link_count"] >= 5 and raw_info["internal_link_count"] == 0)
        )
        ssr_parity = {
            "checked": True,
            "ssr_parity_issue": parity_issue,
            "ssr_word_ratio": word_ratio,
            "ssr_html_ratio": html_ratio,
            "raw_word_count": raw_words,
            "js_word_count": js_words,
            "missing_words_in_raw": missing_words,
            "missing_h1_in_raw": missing_h1,
            "missing_links_in_raw": missing_links,
            "missing_schema_in_raw": missing_schema,
        }
        if parity_issue:
            _add_issue(
                "ssr_content_hidden",
                "critical",
                25,
                "Search engines and AI tools cannot read most of this page",
                "Your main text or headline only loads after JavaScript runs, so ChatGPT and search bots see an almost blank page.",
                "Ask your developer to pre-render or server-render this page so your headline, pricing, and main text appear in the initial HTML.",
                (
                    f"SSR parity failure: raw {raw_words}w vs JS {js_words}w (ratio {word_ratio}), "
                    f"missing_h1={missing_h1}, missing_links={missing_links}, missing_schema={missing_schema}."
                ),
            )

    if raw_info["is_noindex"]:
        _add_issue(
            "noindex_active",
            "critical",
            30,
            "This page is hidden from Google",
            "A hidden tag on this page tells search engines not to show it in search results.",
            "Remove the 'noindex' setting from this page in your site settings so Google can show it.",
            f"meta robots contains noindex: '{raw_info['meta_robots']}'.",
        )

    if not raw_info["title"]:
        _add_issue(
            "missing_title",
            "critical",
            15,
            "This page has no clickable search title",
            "Google has to guess what to show as the blue headline in search results, which hurts clicks.",
            "Add a clear 45 to 55 character page title explaining what you offer and who it helps.",
            "Missing <title> tag.",
        )
    elif raw_info["title_px"] > 580 or raw_info["title_chars"] > 60:
        _add_issue(
            "title_too_long",
            "warning",
            6,
            "Your Google search title gets cut off",
            "Long titles get chopped off with '...' on Google, hiding the reason someone should click.",
            "Trim the title to 55 characters or less with the clearest benefit at the front.",
            f"Title length {raw_info['title_chars']} chars / ~{raw_info['title_px']}px (desktop limit ~580px / 60 chars).",
        )
    elif raw_info["title_chars"] < 25:
        _add_issue(
            "title_too_short",
            "info",
            3,
            "Your Google search title is very short",
            "Short titles leave out useful words that help buyers recognize you match their search.",
            "Expand the title to 40 to 55 characters with what the page solves.",
            f"Title length {raw_info['title_chars']} chars / ~{raw_info['title_px']}px.",
        )

    if not raw_info["meta_description"]:
        _add_issue(
            "missing_meta_description",
            "warning",
            6,
            "No custom search summary text",
            "Google pulls random lines from your page instead of a clear pitch that earns clicks.",
            "Write a 130 to 155 character summary telling searchers what they get on this page.",
            "Missing <meta name='description'>.",
        )
    elif raw_info["meta_description_chars"] > 165:
        _add_issue(
            "meta_description_too_long",
            "info",
            2,
            "Your search summary text may get cut off",
            "Summaries longer than ~155 characters often truncate on desktop and mobile.",
            "Tighten the summary to 130 to 155 characters.",
            f"Meta description is {raw_info['meta_description_chars']} chars.",
        )

    if raw_info["h1_count"] == 0 and not ssr_parity["missing_h1_in_raw"]:
        _add_issue(
            "missing_h1",
            "critical",
            12,
            "Missing main page headline",
            "Without one clear main headline, Google and visitors struggle to tell what the page is about.",
            "Add one clear main headline at the top of the page matching what buyers search for.",
            "0 <h1> elements found in raw HTML.",
        )
    elif raw_info["h1_count"] > 1:
        _add_issue(
            "multiple_h1",
            "warning",
            5,
            "Multiple main headlines competing on one page",
            "Having more than one main headline blurs the main topic for search engines.",
            "Keep one main headline at the top and change the other section titles to subheadings.",
            f"{raw_info['h1_count']} <h1> tags found (target: 1).",
        )

    if raw_info["word_count"] < 150 and not ssr_parity["ssr_parity_issue"]:
        _add_issue(
            "thin_content",
            "warning",
            10,
            "Very little readable text on this page",
            "Pages with almost no text rarely rank on Google or get recommended by ChatGPT.",
            "Add a clear explanation of what you offer, who it is for, pricing or outcomes, and 2 to 3 common buyer questions.",
            f"Raw HTML word count is {raw_info['word_count']} words.",
        )

    if not raw_info["canonical"]:
        _add_issue(
            "missing_canonical",
            "warning",
            5,
            "Main page address is not explicitly marked",
            "If this page is reached with tracking parameters or www/non-www links, Google can split your credit across duplicates.",
            "Set the page's preferred web address so Google knows which URL is the main one.",
            "Missing <link rel='canonical'>.",
        )

    if raw_info["jsonld_errors"]:
        _add_issue(
            "jsonld_syntax_error",
            "warning",
            8,
            "Your site's structured business labels have a formatting error",
            "Broken labels are ignored by Google and AI tools.",
            "Fix the syntax error in the structured label block on this page.",
            "; ".join(raw_info["jsonld_errors"][:3]),
        )
    elif not raw_info["jsonld_types"]:
        _add_issue(
            "missing_jsonld",
            "warning",
            6,
            "Missing structured labels telling Google and AI what you sell",
            "Clear labels help Google and ChatGPT understand your brand, product, pricing, and FAQs without guessing.",
            "Add a clean business and FAQ label block to this page.",
            "0 JSON-LD <script type='application/ld+json'> blocks found.",
        )

    if raw_info["images_missing_alt"] > 0:
        _add_issue(
            "images_missing_alt",
            "warning",
            4,
            f"{raw_info['images_missing_alt']} image(s) missing descriptions",
            "Image descriptions help visually impaired visitors and give search engines extra context.",
            "Add short, plain descriptions to your key product and hero images.",
            f"{raw_info['images_missing_alt']}/{raw_info['images_total']} <img> tags missing non-empty alt.",
        )

    if not raw_info["og_tags"].get("og:title") or not raw_info["og_tags"].get("og:image"):
        _add_issue(
            "missing_og_tags",
            "info",
            3,
            "Links shared on social media or chat may look plain",
            "Missing share title or preview image makes your link less clickable when shared.",
            "Set a share title, description, and preview image for this page.",
            f"OG tags present: {sorted(raw_info['og_tags'].keys())}.",
        )

    if raw_info["qa_h2_count"] == 0:
        _add_issue(
            "no_qa_headings",
            "info",
            3,
            "No question-style subheadings for AI and Google answers",
            "ChatGPT and Google AI love pulling answers from headings phrased like real customer questions.",
            "Add 2 to 3 subheadings phrased as questions buyers actually ask, with direct 2-sentence answers right underneath.",
            "0 Q&A-formatted H2/H3 headings detected.",
        )

    if raw_info["html_table_count"] == 0:
        _add_issue(
            "no_comparison_table",
            "info",
            2,
            "No structured comparison or pricing table",
            "Clean tables make it much easier for buyers and AI tools to compare your offer and cite your numbers.",
            "Add a clean HTML comparison, feature, or pricing table where relevant.",
            "0 semantic HTML <table> elements detected.",
        )

    health_score = max(0, min(100, 100 - deductions))
    grade_1_10 = max(1, min(10, int(round(health_score / 10.0))))
    status_dot = "🟢" if health_score >= 80 else ("🟡" if health_score >= 55 else "🔴")

    return {
        "url": url,
        "title": raw_info["title"],
        "title_chars": raw_info["title_chars"],
        "title_px": raw_info["title_px"],
        "title_ok": bool(raw_info["title"] and 25 <= raw_info["title_chars"] <= 60 and raw_info["title_px"] <= 580),
        "meta_description": raw_info["meta_description"],
        "meta_description_chars": raw_info["meta_description_chars"],
        "canonical": raw_info["canonical"],
        "canonical_is_self": raw_info["canonical_is_self"],
        "meta_robots": raw_info["meta_robots"],
        "is_noindex": raw_info["is_noindex"],
        "is_nofollow": raw_info["is_nofollow"],
        "is_indexable": raw_info["is_indexable"],
        "og_tags": raw_info["og_tags"],
        "h1_list": raw_info["h1_list"],
        "h1_count": raw_info["h1_count"],
        "h1_text": raw_info["h1_text"],
        "h2_list": raw_info["h2_list"],
        "h3_list": raw_info["h3_list"],
        "heading_hierarchy_ok": raw_info["heading_hierarchy_ok"],
        "word_count": raw_info["word_count"],
        "raw_html_chars": raw_info["html_chars"],
        "ssr_parity": ssr_parity,
        "internal_links": raw_info["internal_links"],
        "external_links": raw_info["external_links"],
        "internal_link_count": raw_info["internal_link_count"],
        "contextual_internal_link_count": raw_info["contextual_internal_link_count"],
        "external_link_count": raw_info["external_link_count"],
        "images_total": raw_info["images_total"],
        "images_missing_alt": raw_info["images_missing_alt"],
        "images_missing_alt_samples": raw_info["images_missing_alt_samples"],
        "jsonld_blocks_count": raw_info["jsonld_blocks_count"],
        "jsonld_types": raw_info["jsonld_types"],
        "jsonld_errors": raw_info["jsonld_errors"],
        "qa_h2_count": raw_info["qa_h2_count"],
        "qa_headings": raw_info["qa_headings"],
        "html_table_count": raw_info["html_table_count"],
        "direct_answer_opening": raw_info["direct_answer_opening"],
        "body_text_excerpt": raw_info["body_text_excerpt"],
        "issues": issues,
        "health_score_0_100": health_score,
        "grade_1_10": grade_1_10,
        "status_dot": status_dot,
    }


def lint_ai_slop(text: str) -> dict[str, Any]:
    """Deterministic linter flagging em dashes, en-dash connectors, prose semicolons, and AI puffery."""
    if not isinstance(text, str) or not text:
        return {
            "clean": True,
            "total_hits": 0,
            "em_dash_count": 0,
            "en_dash_connector_count": 0,
            "semicolon_count": 0,
            "puffery_count": 0,
            "rhetorical_tic_count": 0,
            "hits": [],
            "plain_summary": "Clean, natural copy with zero robotic phrasing or punctuation tells.",
        }

    hits: list[dict[str, str]] = []

    em_dash_count = text.count("—")
    if em_dash_count:
        hits.append(
            {
                "category": "em_dash",
                "match": "—",
                "count": str(em_dash_count),
                "suggestion": "Replace em dashes with a period, comma, or colon.",
            }
        )

    # Ignore numeric ranges like 2025–2026 or 10–20; flag en dashes used as prose connectors
    text_no_ranges = _EN_DASH_RANGE_RE.sub("-", text)
    en_dash_connector_count = text_no_ranges.count("–")
    if en_dash_connector_count:
        hits.append(
            {
                "category": "en_dash_connector",
                "match": "–",
                "count": str(en_dash_connector_count),
                "suggestion": "Replace en-dash connectors with a period, comma, or hyphen.",
            }
        )

    # Ignore HTML character entities (&amp;, &nbsp;, &#39;) when counting prose semicolons
    text_no_entities = _HTML_ENTITY_SEMI_RE.sub("", text)
    semicolon_count = text_no_entities.count(";")
    if semicolon_count:
        hits.append(
            {
                "category": "semicolon",
                "match": ";",
                "count": str(semicolon_count),
                "suggestion": "Split into two short sentences instead of using a semicolon.",
            }
        )

    puffery_count = 0
    for pattern, suggestion in _AI_PUFFERY_COMPILED:
        matches = pattern.findall(text)
        if matches:
            puffery_count += len(matches)
            sample = matches[0] if isinstance(matches[0], str) else str(matches[0])
            hits.append(
                {
                    "category": "ai_puffery",
                    "match": sample,
                    "count": str(len(matches)),
                    "suggestion": suggestion,
                }
            )

    rhetorical_matches = _NOT_JUST_BUT_RE.findall(text)
    rhetorical_tic_count = len(rhetorical_matches)
    if rhetorical_tic_count:
        hits.append(
            {
                "category": "rhetorical_tic",
                "match": rhetorical_matches[0].strip()[:80],
                "count": str(rhetorical_tic_count),
                "suggestion": "State the benefit directly instead of 'not just X, but Y'.",
            }
        )

    total_hits = em_dash_count + en_dash_connector_count + semicolon_count + puffery_count + rhetorical_tic_count
    clean = total_hits == 0
    if clean:
        plain_summary = "Clean, natural copy with zero robotic phrasing or punctuation tells."
    else:
        parts: list[str] = []
        if em_dash_count:
            parts.append(f"{em_dash_count} em dash(es)")
        if en_dash_connector_count:
            parts.append(f"{en_dash_connector_count} en-dash connector(s)")
        if semicolon_count:
            parts.append(f"{semicolon_count} semicolon(s)")
        if puffery_count + rhetorical_tic_count:
            parts.append(f"{puffery_count + rhetorical_tic_count} cliché/AI phrase(s)")
        plain_summary = f"Found {total_hits} writing tell(s) to clean up: " + ", ".join(parts) + "."

    return {
        "clean": clean,
        "total_hits": total_hits,
        "em_dash_count": em_dash_count,
        "en_dash_connector_count": en_dash_connector_count,
        "semicolon_count": semicolon_count,
        "puffery_count": puffery_count,
        "rhetorical_tic_count": rhetorical_tic_count,
        "hits": hits,
        "plain_summary": plain_summary,
    }


def _score_aeo_opening(analysis: dict[str, Any], text_source: str, plain_fixes: list[str], pro_fixes: list[str]) -> int:
    opening_info = analysis.get("direct_answer_opening") or {}
    opening_words = int(opening_info.get("opening_words") or 0)
    if opening_words == 0 and text_source:
        first_para = next((p.strip() for p in re.split(r"\n\s*\n", text_source) if len(p.strip()) >= 40), "")
        opening_words = len(_WORD_RE.findall(first_para))
    if 35 <= opening_words <= 70:
        return 20
    if 25 <= opening_words <= 110:
        plain_fixes.append("Tighten your opening paragraph to 40 to 60 words that directly answer what you do and who it helps.")
        pro_fixes.append(f"Opening lead is {opening_words}w (sweet spot 40-60w direct answer block).")
        return 14
    plain_fixes.append("Add a clear 40 to 60 word summary right at the top of the page so ChatGPT and Google AI can quote you directly.")
    pro_fixes.append(f"Missing concise direct-answer lead (opening paragraph: {opening_words}w).")
    return 4 if opening_words > 0 else 0


def _score_aeo_qa_headings(analysis: dict[str, Any], raw_text: str, plain_fixes: list[str], pro_fixes: list[str]) -> int:
    qa_count = int(analysis.get("qa_h2_count") or 0)
    if qa_count == 0 and raw_text:
        md_headings = re.findall(r"(?m)^#{2,3}\s+(.+)$", raw_text)
        qa_count = sum(1 for h in md_headings if _QA_HEADING_RE.search(h.strip()))
    if qa_count >= 3:
        return 20
    if qa_count == 2:
        plain_fixes.append("Add 1 more question-style subheading answering a common customer objection.")
        pro_fixes.append("Only 2 Q&A H2/H3 headings found (target >= 3).")
        return 14
    if qa_count == 1:
        plain_fixes.append("Add 2 more subheadings phrased as real buyer questions with short direct answers.")
        pro_fixes.append("Only 1 Q&A H2/H3 heading found (target >= 3).")
        return 8
    plain_fixes.append("Add 3 subheadings phrased as real buyer questions (like 'How much does it cost?' or 'Who is it best for?').")
    pro_fixes.append("0 Q&A H2/H3 headings found.")
    return 0


def _score_aeo_schema(analysis: dict[str, Any], plain_fixes: list[str], pro_fixes: list[str]) -> int:
    jsonld_types = {str(t) for t in (analysis.get("jsonld_types") or [])}
    jsonld_errors = list(analysis.get("jsonld_errors") or [])
    high_value_types = {"FAQPage", "Product", "SoftwareApplication", "Offer", "HowTo", "Organization", "Article", "BlogPosting"}
    matched_hv = jsonld_types & high_value_types
    if len(matched_hv) >= 2 and not jsonld_errors:
        return 20
    if len(matched_hv) == 1 and not jsonld_errors:
        plain_fixes.append("Add FAQ or Product details to your page's structured labels so AI tools see your pricing and answers.")
        pro_fixes.append(f"Only {sorted(matched_hv)} JSON-LD found; add FAQPage / Product / SoftwareApplication.")
        return 14
    if jsonld_types and not jsonld_errors:
        plain_fixes.append("Upgrade your structured business labels with Product, Software, or FAQ details.")
        pro_fixes.append(f"Generic JSON-LD types only: {sorted(jsonld_types)}.")
        return 10
    if jsonld_errors:
        plain_fixes.append("Fix the formatting error in your page's structured business labels.")
        pro_fixes.append(f"JSON-LD validation errors: {jsonld_errors[:2]}.")
    else:
        plain_fixes.append("Add structured business and FAQ labels so Google and ChatGPT know exactly what you sell.")
        pro_fixes.append("No JSON-LD schema blocks found.")
    return 0


def _score_aeo_proof(text_source: str, plain_fixes: list[str], pro_fixes: list[str]) -> tuple[int, int]:
    fact_matches: set[str] = set()
    for pat in _CONCRETE_FACT_PATTERNS:
        for m in pat.findall(text_source):
            fact_matches.add(m.strip().lower())
    cnt = len(fact_matches)
    if cnt >= 5:
        return 20, cnt
    if cnt >= 3:
        plain_fixes.append("Add 2 more specific numbers (prices, setup time, or measurable results) to back up your claims.")
        pro_fixes.append(f"Found {cnt} concrete numeric facts (target >= 5 for high citation density).")
        return 14, cnt
    if cnt >= 1:
        plain_fixes.append("Replace vague claims with concrete numbers like exact pricing, time saved, or benchmark results.")
        pro_fixes.append(f"Low numeric fact density ({cnt} matches).")
        return 8, cnt
    plain_fixes.append("Add concrete numbers (pricing, timelines, limits, or test results) so AI tools have real facts to cite.")
    pro_fixes.append("0 concrete numeric/pricing/benchmark facts detected in text.")
    return 0, cnt


def score_aeo_readiness(page_analysis: dict[str, Any], raw_text: str = "") -> dict[str, Any]:
    """Score Answer-Engine citation readiness (0-100) with Plain-English and Pro fixes."""
    analysis = page_analysis or {}
    text_source = raw_text or str(analysis.get("body_text_excerpt") or "")
    plain_fixes: list[str] = []
    pro_fixes: list[str] = []

    lead_pts = _score_aeo_opening(analysis, text_source, plain_fixes, pro_fixes)
    qa_pts = _score_aeo_qa_headings(analysis, raw_text, plain_fixes, pro_fixes)
    table_count = int(analysis.get("html_table_count") or 0)
    has_md_table = bool(raw_text and re.search(r"(?m)^\|.+\|\s*\n\|[\s:-]+\|", raw_text))
    if table_count >= 1 or has_md_table:
        table_pts = 20
    else:
        table_pts = 0
        plain_fixes.append("Add a simple comparison or pricing table so buyers and AI tools can read your facts at a glance.")
        pro_fixes.append("No semantic HTML <table> detected for structured extraction.")
    schema_pts = _score_aeo_schema(analysis, plain_fixes, pro_fixes)
    proof_pts, concrete_fact_count = _score_aeo_proof(text_source, plain_fixes, pro_fixes)

    total_score = lead_pts + qa_pts + table_pts + schema_pts + proof_pts
    ssr_issue = bool((analysis.get("ssr_parity") or {}).get("ssr_parity_issue"))
    is_noindex = bool(analysis.get("is_noindex"))
    if is_noindex or ssr_issue:
        total_score = min(total_score, 35)
        if is_noindex:
            plain_fixes.insert(0, "Remove the hidden 'noindex' block first so Google and AI tools are allowed to read this page.")
            pro_fixes.insert(0, "Page is marked noindex; crawl/citation cap applied.")
        if ssr_issue:
            plain_fixes.insert(0, "Make sure your page text loads in plain HTML (without needing JavaScript) so AI tools can read it.")
            pro_fixes.insert(0, "SSR parity failure caps AEO readiness <= 35 until static/server rendering is fixed.")

    grade_1_10 = max(1, min(10, int(round(total_score / 10.0))))
    status_dot = "🟢" if total_score >= 75 else ("🟡" if total_score >= 50 else "🔴")
    return {
        "aeo_score_0_100": total_score,
        "grade_1_10": grade_1_10,
        "status_dot": status_dot,
        "breakdown": {
            "direct_answer_lead_20": lead_pts,
            "qa_headings_20": qa_pts,
            "structured_table_20": table_pts,
            "structured_labels_20": schema_pts,
            "concrete_proof_20": proof_pts,
        },
        "concrete_fact_count": concrete_fact_count,
        "plain_fixes": plain_fixes,
        "pro_fixes": pro_fixes,
    }


def _classify_page_type(url: str, word_count: int = 0, explicit_type: str = "") -> str:
    if explicit_type in ("home", "money", "vs", "blog", "docs", "tool", "other"):
        return explicit_type
    path = (urlparse(url).path or "/").lower().rstrip("/") or "/"
    if path == "/":
        return "home"
    if "/vs/" in f"{path}/" or path.startswith("/vs-") or "alternative" in path:
        return "vs"
    if any(hint in f"{path}/" or path.startswith(hint) for hint in _MONEY_PATH_HINTS):
        return "money"
    if any(hint in f"{path}/" or path.startswith(hint) for hint in _INFO_PATH_HINTS):
        return "blog"
    if word_count >= 400:
        return "blog"
    return "other"


def _url_topic_tokens(url: str, title: str = "") -> set[str]:
    path = urlparse(url).path or ""
    raw = f"{path.replace('/', ' ').replace('-', ' ').replace('_', ' ')} {title}"
    return {w.lower() for w in _WORD_RE.findall(raw) if len(w) >= 3 and w.lower() not in _STOPWORDS}


def _extract_page_links_and_meta(
    pages: list[dict[str, Any]],
    clean_domain: str,
) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]], Counter[str], Counter[str], Counter[str]]:
    page_meta: dict[str, dict[str, Any]] = {}
    contextual_out: dict[str, list[dict[str, Any]]] = {}
    total_in_counts: Counter[str] = Counter()
    contextual_in_counts: Counter[str] = Counter()
    anchor_counts: Counter[str] = Counter()

    for page in pages or []:
        raw_url = str(page.get("url") or "").strip()
        if not raw_url:
            continue
        norm_url = _normalize_page_url(raw_url)
        if clean_domain and normalize_domain(norm_url) != clean_domain:
            continue
        links = page.get("internal_links")
        word_count = int(page.get("word_count") or 0)
        title = sanitize_untrusted_text(str(page.get("title") or ""), 200)
        if links is None and (page.get("raw_html") or page.get("html")):
            parsed = _parse_single_html(raw_url, str(page.get("raw_html") or page.get("html") or ""))
            links = parsed["internal_links"]
            word_count = word_count or parsed["word_count"]
            title = title or parsed["title"]
        elif links is None:
            links = page.get("links") or page.get("outlinks") or []

        ptype = _classify_page_type(norm_url, word_count=word_count, explicit_type=str(page.get("page_type") or ""))
        page_meta[norm_url] = {
            "url": norm_url,
            "title": title,
            "word_count": word_count,
            "page_type": ptype,
            "tokens": _url_topic_tokens(norm_url, title),
        }
        seen_all: set[str] = set()
        seen_ctx: set[str] = set()
        contextual_out[norm_url] = []
        for lnk in links or []:
            if isinstance(lnk, str):
                target_raw, anchor, in_chrome = lnk, "", False
            elif isinstance(lnk, dict):
                target_raw = str(lnk.get("url") or lnk.get("href") or lnk.get("target_url") or "")
                anchor = sanitize_untrusted_text(str(lnk.get("anchor") or lnk.get("anchor_text") or ""), 120)
                in_chrome = bool(lnk.get("in_chrome", False))
            else:
                continue
            if not target_raw:
                continue
            resolved = urljoin(raw_url, target_raw)
            if clean_domain and normalize_domain(resolved) != clean_domain:
                continue
            target_norm = _normalize_page_url(resolved)
            if target_norm == norm_url:
                continue
            if target_norm not in seen_all:
                seen_all.add(target_norm)
                total_in_counts[target_norm] += 1
            if not in_chrome:
                if target_norm not in seen_ctx:
                    seen_ctx.add(target_norm)
                    contextual_in_counts[target_norm] += 1
                    contextual_out[norm_url].append({"target_url": target_norm, "anchor": anchor})
                if anchor:
                    anchor_counts[anchor.lower()] += 1
    return page_meta, contextual_out, total_in_counts, contextual_in_counts, anchor_counts


def _compute_click_depth(
    pages: list[dict[str, Any]],
    page_meta: dict[str, dict[str, Any]],
    contextual_out: dict[str, list[dict[str, Any]]],
) -> dict[str, int]:
    homepage = next((u for u, m in page_meta.items() if m["page_type"] == "home"), None)
    if homepage is None and page_meta:
        homepage = min(page_meta.keys(), key=len)
    if not homepage:
        return {}
    adj: dict[str, set[str]] = {u: set() for u in page_meta}
    for page in pages or []:
        raw_url = str(page.get("url") or "").strip()
        src = _normalize_page_url(raw_url) if raw_url else ""
        if src not in adj:
            continue
        for lnk in page.get("internal_links") or page.get("links") or []:
            t = lnk if isinstance(lnk, str) else str((lnk or {}).get("url") or (lnk or {}).get("href") or "")
            if t:
                tn = _normalize_page_url(urljoin(raw_url, t))
                if tn in page_meta and tn != src:
                    adj[src].add(tn)
    for src, edges in contextual_out.items():
        for edge in edges:
            if edge["target_url"] in page_meta:
                adj.setdefault(src, set()).add(edge["target_url"])
    click_depth: dict[str, int] = {homepage: 0}
    q: deque[str] = deque([homepage])
    while q:
        cur = q.popleft()
        d = click_depth[cur]
        for nxt in adj.get(cur, ()):
            if nxt not in click_depth:
                click_depth[nxt] = d + 1
                q.append(nxt)
    return click_depth


def _recommend_internal_links(
    underlinked_money_pages: list[dict[str, Any]],
    info_posts: list[dict[str, Any]],
    page_meta: dict[str, dict[str, Any]],
    contextual_out: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    recommendations: list[dict[str, Any]] = []
    for target in underlinked_money_pages[:10]:
        target_url = target["url"]
        target_tokens = page_meta[target_url]["tokens"]
        needed = max(1, 3 - target["contextual_inlinks"])
        candidates: list[tuple[int, int, dict[str, Any]]] = []
        for src in info_posts:
            src_url = src["url"]
            if src_url == target_url or any(e["target_url"] == target_url for e in contextual_out.get(src_url, [])):
                continue
            candidates.append((len(target_tokens & page_meta[src_url]["tokens"]), src["word_count"], src))
        candidates.sort(key=lambda item: (-item[0], -item[1]))
        suggested = [
            {
                "source_url": src["url"],
                "source_title": src["title"],
                "source_word_count": src["word_count"],
                "topic_overlap": overlap,
                "suggested_placement": "Add a natural link in the first half of the post pointing readers here.",
            }
            for overlap, _, src in candidates[: max(3, needed)]
        ]
        if suggested:
            recommendations.append(
                {
                    "target_url": target_url,
                    "target_title": target["title"],
                    "target_page_type": target["page_type"],
                    "current_contextual_inlinks": target["contextual_inlinks"],
                    "recommended_sources": suggested,
                }
            )
    return recommendations


def analyze_internal_link_graph(pages: list[dict[str, Any]], domain: str) -> dict[str, Any]:
    """Compute contextual internal link graph, orphan/under-linked money pages, and link-routing suggestions."""
    clean_domain = normalize_domain(domain)
    page_meta, contextual_out, total_in_counts, contextual_in_counts, anchor_counts = _extract_page_links_and_meta(
        pages, clean_domain
    )
    click_depth = _compute_click_depth(pages, page_meta, contextual_out)

    orphan_pages: list[dict[str, Any]] = []
    money_pages: list[dict[str, Any]] = []
    underlinked_money_pages: list[dict[str, Any]] = []
    info_posts: list[dict[str, Any]] = []

    for u, meta in page_meta.items():
        ctx_in = int(contextual_in_counts.get(u, 0))
        tot_in = int(total_in_counts.get(u, 0))
        summary = {
            "url": u,
            "title": meta["title"],
            "page_type": meta["page_type"],
            "word_count": meta["word_count"],
            "contextual_inlinks": ctx_in,
            "total_inlinks": tot_in,
            "click_depth": click_depth.get(u),
        }
        if meta["page_type"] != "home" and ctx_in == 0:
            orphan_pages.append(summary)
        if meta["page_type"] in ("money", "vs", "tool"):
            money_pages.append(summary)
            if ctx_in < 3:
                underlinked_money_pages.append(summary)
        elif meta["page_type"] in ("blog", "docs", "other") and meta["word_count"] >= 200:
            info_posts.append(summary)

    underlinked_money_pages.sort(key=lambda x: (x["contextual_inlinks"], x["total_inlinks"], x["url"]))
    orphan_pages.sort(key=lambda x: (x["total_inlinks"], x["url"]))
    info_posts.sort(key=lambda x: (-x["word_count"], x["url"]))

    recommendations = _recommend_internal_links(underlinked_money_pages, info_posts, page_meta, contextual_out)
    overused_anchors = [{"anchor": anc, "count": cnt} for anc, cnt in anchor_counts.most_common(15) if cnt > 3]
    total_edges = sum(len(v) for v in contextual_out.values())
    if underlinked_money_pages:
        plain_summary = (
            f"Found {len(underlinked_money_pages)} important signup or pricing page(s) with too few links "
            f"from your articles, and {len(orphan_pages)} page(s) with zero in-body links."
        )
    elif orphan_pages:
        plain_summary = f"Found {len(orphan_pages)} page(s) with zero in-body links from other pages on your site."
    else:
        plain_summary = f"Healthy link structure across {len(page_meta)} analyzed page(s) with {total_edges} in-body links."

    return {
        "domain": clean_domain,
        "total_pages": len(page_meta),
        "total_contextual_edges": total_edges,
        "inbound_counts": {u: int(contextual_in_counts.get(u, 0)) for u in page_meta},
        "total_inbound_counts": {u: int(total_in_counts.get(u, 0)) for u in page_meta},
        "click_depth": click_depth,
        "money_pages": money_pages,
        "orphan_pages": orphan_pages,
        "underlinked_money_pages": underlinked_money_pages,
        "overused_anchors": overused_anchors,
        "recommendations": recommendations,
        "plain_summary": plain_summary,
    }


def _parse_robots_txt(robots_text: str) -> dict[str, Any]:
    """Parse robots.txt user-agent rules and Sitemap directives."""
    groups: list[tuple[list[str], list[tuple[str, str]]]] = []
    cur_agents: list[str] = []
    cur_rules: list[tuple[str, str]] = []
    sitemaps: list[str] = []

    for raw_line in (robots_text or "").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        field, value = [part.strip() for part in line.split(":", 1)]
        fl = field.lower()
        if fl == "user-agent":
            if cur_rules:
                groups.append((cur_agents, cur_rules))
                cur_agents = []
                cur_rules = []
            cur_agents.append(value.lower())
        elif fl in ("allow", "disallow"):
            if cur_agents:
                cur_rules.append((fl, value))
        elif fl == "sitemap" and value:
            sitemaps.append(value)
    if cur_agents:
        groups.append((cur_agents, cur_rules))

    def _is_bot_allowed_root(bot_name: str) -> bool:
        bl = bot_name.lower()
        matched_rules: list[tuple[str, str]] = []
        wildcard_rules: list[tuple[str, str]] = []
        for agents, rules in groups:
            if bl in agents:
                matched_rules.extend(rules)
            elif "*" in agents:
                wildcard_rules.extend(rules)
        effective = matched_rules if matched_rules else wildcard_rules
        if not effective:
            return True

        # Longest path-prefix match for "/" (Allow wins ties)
        best_len = -1
        best_allow = True
        for directive, path in effective:
            if not path:
                # Empty Disallow means allow everything
                if directive == "disallow" and best_len < 0:
                    best_allow = True
                continue
            if path == "/" or path == "/*":
                plen = len(path)
                if plen > best_len or (plen == best_len and directive == "allow"):
                    best_len = plen
                    best_allow = directive == "allow"
        return best_allow

    ai_crawlers = {bot: ("allowed" if _is_bot_allowed_root(bot) else "blocked") for bot in _AI_CRAWLERS}
    blocked = [bot for bot, state in ai_crawlers.items() if state == "blocked"]
    return {
        "ai_crawlers": ai_crawlers,
        "blocked_crawlers": blocked,
        "sitemaps": sitemaps[:20],
    }


def _parse_sitemap_xml(xml_text: str) -> dict[str, Any]:
    """Parse <urlset> or <sitemapindex> XML safely using stdlib ElementTree."""
    if not xml_text or not xml_text.strip():
        return {"kind": "empty", "url_count": 0, "child_sitemaps": [], "sample_urls": [], "lastmod_count": 0}
    if re.search(r"<!(?:DOCTYPE|ENTITY)\b", xml_text, re.IGNORECASE):
        locs = re.findall(r"<loc>\s*([^<]+?)\s*</loc>", xml_text, re.IGNORECASE)
        return {
            "kind": "regex_fallback",
            "url_count": len(locs),
            "child_sitemaps": [],
            "sample_urls": [sanitize_untrusted_text(u, 300) for u in locs[:50]],
            "lastmod_count": 0,
        }
    try:
        root = ET.fromstring(xml_text.strip())  # noqa: S314  # nosec B314
    except ET.ParseError:
        locs = re.findall(r"<loc>\s*([^<]+?)\s*</loc>", xml_text, re.IGNORECASE)
        return {
            "kind": "regex_fallback",
            "url_count": len(locs),
            "child_sitemaps": [],
            "sample_urls": [sanitize_untrusted_text(u, 300) for u in locs[:50]],
            "lastmod_count": 0,
        }

    tag_local = root.tag.split("}", 1)[-1].lower()
    if tag_local == "sitemapindex":
        child_sitemaps: list[str] = []
        for elem in root.iter():
            if elem.tag.split("}", 1)[-1].lower() == "loc" and elem.text:
                child_sitemaps.append(elem.text.strip())
        return {
            "kind": "sitemapindex",
            "url_count": 0,
            "child_sitemaps": child_sitemaps[:50],
            "sample_urls": [],
            "lastmod_count": 0,
        }

    urls: list[str] = []
    lastmods: list[str] = []
    for elem in root.iter():
        local = elem.tag.split("}", 1)[-1].lower()
        if local == "loc" and elem.text:
            urls.append(elem.text.strip())
        elif local == "lastmod" and elem.text:
            lastmods.append(elem.text.strip())

    unique_lastmods = len(set(lastmods))
    return {
        "kind": "urlset",
        "url_count": len(urls),
        "child_sitemaps": [],
        "sample_urls": [sanitize_untrusted_text(u, 300) for u in urls[:50]],
        "lastmod_count": len(lastmods),
        "unique_lastmod_dates": unique_lastmods,
    }


def fetch_domain_osint(domain: str, *, timeout: float = 10.0) -> dict[str, Any]:
    """Safely inspect robots.txt (AI crawler rules), sitemap.xml URL count, and llms.txt presence at $0 cost."""
    clean_domain = normalize_domain(domain)
    if not clean_domain:
        return {"ok": False, "domain": str(domain or ""), "error": "Invalid domain name."}

    base_url = f"https://{clean_domain}"
    try:
        validate_public_http_url(base_url)
    except ValueError as exc:
        return {"ok": False, "domain": clean_domain, "error": str(exc)}

    # 1. robots.txt
    robots_resp = safe_fetch_text(f"{base_url}/robots.txt", timeout=timeout, max_bytes=512_000)
    robots_found = bool(robots_resp.get("ok") and robots_resp.get("status") == 200)
    robots_text = robots_resp.get("text", "") if robots_found else ""
    # Guard against HTML soft-404 returned for robots.txt
    if robots_found and re.match(r"^\s*<(?:!doctype|html)\b", robots_text, re.IGNORECASE):
        robots_found = False
        robots_text = ""

    robots_parsed = _parse_robots_txt(robots_text)

    # 2. sitemap.xml (prefer Sitemap: URL declared in robots.txt if on same/public host)
    sitemap_url = f"{base_url}/sitemap.xml"
    for cand in robots_parsed["sitemaps"]:
        if cand.startswith(("http://", "https://")):
            sitemap_url = cand
            break

    sm_resp = safe_fetch_text(sitemap_url, timeout=timeout, max_bytes=2_000_000)
    sitemap_found = bool(sm_resp.get("ok") and sm_resp.get("status") == 200)
    sm_parsed = _parse_sitemap_xml(sm_resp.get("text", "")) if sitemap_found else {
        "kind": "missing",
        "url_count": 0,
        "child_sitemaps": [],
        "sample_urls": [],
        "lastmod_count": 0,
    }

    # If sitemapindex, safely sample up to 3 child sitemaps to estimate total URL count
    total_sitemap_urls = int(sm_parsed.get("url_count") or 0)
    sample_urls = list(sm_parsed.get("sample_urls") or [])
    if sm_parsed.get("kind") == "sitemapindex" and sm_parsed.get("child_sitemaps"):
        for child_url in sm_parsed["child_sitemaps"][:3]:
            child_resp = safe_fetch_text(child_url, timeout=timeout, max_bytes=2_000_000)
            if child_resp.get("ok"):
                child_parsed = _parse_sitemap_xml(child_resp.get("text", ""))
                total_sitemap_urls += int(child_parsed.get("url_count") or 0)
                if len(sample_urls) < 50:
                    sample_urls.extend(child_parsed.get("sample_urls", [])[: 50 - len(sample_urls)])

    # 3. llms.txt
    llms_resp = safe_fetch_text(f"{base_url}/llms.txt", timeout=timeout, max_bytes=512_000)
    llms_text = llms_resp.get("text", "") if (llms_resp.get("ok") and llms_resp.get("status") == 200) else ""
    llms_is_html_soft404 = bool(re.match(r"^\s*<(?:!doctype|html)\b", llms_text, re.IGNORECASE))
    llms_present = bool(llms_text.strip() and not llms_is_html_soft404)

    issues: list[dict[str, str]] = []
    blocked_ai = [b for b in ("GPTBot", "OAI-SearchBot", "PerplexityBot", "ClaudeBot", "Google-Extended") if robots_parsed["ai_crawlers"].get(b) == "blocked"]
    if blocked_ai:
        issues.append(
            {
                "code": "ai_crawlers_blocked",
                "severity": "critical",
                "status_emoji": "🔴",
                "plain_title": "Your site is blocking AI tools from reading it",
                "plain_why": f"Your robots.txt file blocks {', '.join(blocked_ai)}, which stops ChatGPT, Perplexity, or Claude from quoting your pages.",
                "plain_fix": "Allow OAI-SearchBot, PerplexityBot, and ClaudeBot in your robots.txt file.",
                "pro_detail": f"Blocked AI user-agents in robots.txt: {', '.join(blocked_ai)}.",
            }
        )
    if not sitemap_found:
        issues.append(
            {
                "code": "missing_sitemap",
                "severity": "warning",
                "status_emoji": "🟡",
                "plain_title": "No page map (sitemap) found",
                "plain_why": "Without a clear list of your pages, Google can take much longer to find new or updated pages.",
                "plain_fix": "Enable an automatic sitemap.xml on your site and link it inside robots.txt.",
                "pro_detail": f"GET {sitemap_url} returned HTTP {sm_resp.get('status', 0)}.",
            }
        )

    if blocked_ai:
        plain_summary = f"Found a blocker: robots.txt blocks {len(blocked_ai)} AI crawler(s) ({', '.join(blocked_ai)})."
    elif not sitemap_found:
        plain_summary = "AI crawlers are allowed, but no sitemap.xml was found to guide Google to all your pages."
    else:
        plain_summary = (
            f"All checked AI crawlers are allowed, sitemap lists {total_sitemap_urls} page(s), "
            f"and llms.txt is {'present' if llms_present else 'not set (optional)'}."
        )

    return {
        "ok": True,
        "domain": clean_domain,
        "robots": {
            "found": robots_found,
            "status": robots_resp.get("status", 0),
            "url": robots_resp.get("final_url") or f"{base_url}/robots.txt",
            "declared_sitemaps": robots_parsed["sitemaps"],
            "excerpt": sanitize_untrusted_text(robots_text, max_len=1500),
        },
        "ai_crawlers": robots_parsed["ai_crawlers"],
        "blocked_ai_crawlers": blocked_ai,
        "sitemap": {
            "found": sitemap_found,
            "status": sm_resp.get("status", 0),
            "url": sm_resp.get("final_url") or sitemap_url,
            "kind": sm_parsed.get("kind", "missing"),
            "url_count": total_sitemap_urls,
            "child_sitemap_count": len(sm_parsed.get("child_sitemaps") or []),
            "sample_urls": sample_urls[:50],
        },
        "llms_txt": {
            "present": llms_present,
            "status": llms_resp.get("status", 0),
            "line_count": len(llms_text.splitlines()) if llms_present else 0,
            "excerpt": sanitize_untrusted_text(llms_text, max_len=1000) if llms_present else "",
        },
        "issues": issues,
        "plain_summary": plain_summary,
    }


__all__ = [
    "analyze_internal_link_graph",
    "analyze_page_html",
    "estimate_title_px",
    "fetch_domain_osint",
    "lint_ai_slop",
    "score_aeo_readiness",
]
