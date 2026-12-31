"""Plain-English Simple Mode Telegram cards and inline keyboards for Tuik SEO.

Strict style rules:
- Zero unsolicited SEO/AEO/GEO acronyms in default Simple Mode.
- Zero em dashes, zero en-dash connectors, zero semicolons.
- Zero mention of default daily spending caps (only /budget discusses optional caps).
"""

from __future__ import annotations

from typing import Any

from . import _db
from ._constants import HEX12_LEAK_RE, MAX_USER_CRONS
from ._text import truncate_label


def rows_to_markup(rows: list[list[dict[str, str]]]) -> Any:
    if not rows:
        return None
    try:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    except Exception:
        return None
    buttons: list[list[Any]] = []
    for row in rows:
        built = []
        for btn in row:
            label = str(btn.get("text") or "").strip()
            cb = str(btn.get("callback_data") or "").strip()
            url = str(btn.get("url") or "").strip()
            if not label:
                continue
            if url:
                built.append(InlineKeyboardButton(label, url=url))
            elif cb:
                built.append(InlineKeyboardButton(label, callback_data=cb))
        if built:
            buttons.append(built)
    return InlineKeyboardMarkup(buttons) if buttons else None


def _mode_badge(mode: str) -> str:
    return "🛠️ Pro / Technical" if mode == "pro" else "🗣️ Plain English"


def _site_pill(chat_id: str, *, db_path: Any = None) -> str:
    proj = _db.get_active_project(chat_id, db_path=db_path)
    mode = _db.get_ux_mode(chat_id, db_path=db_path)
    if proj:
        return f"🌐 Active site: **{proj.get('name')}** (`{proj.get('domain')}`) · {_mode_badge(mode)}"
    return f"🌐 Active site: None yet · {_mode_badge(mode)}"


def build_welcome_card(chat_id: str = "", *, db_path: Any = None) -> tuple[str, list[list[dict[str, str]]]]:
    proj = _db.get_active_project(chat_id, db_path=db_path)
    mode = _db.get_ux_mode(chat_id, db_path=db_path)

    if not proj:
        text = (
            "👋 **Welcome to Tuik SEO!**\n\n"
            "I help you bring more customers from Google and AI assistants like ChatGPT and Google AI, "
            "explained in plain everyday English.\n\n"
            "Paste your website link right here to run a **60-second Website Checkup**. "
            "You'll get your top 3 quick fixes with exact copy-paste wording.\n\n"
            f"Current style: **{_mode_badge(mode)}** (switch anytime with `/mode`)."
        )
        rows = [
            [
                {"text": "🔎 Website Checkup", "callback_data": "seo:checkup"},
                {"text": "🤖 Check AI Search", "callback_data": "seo:ai"},
            ],
            [
                {"text": "🔗 Free Google Data", "callback_data": "seo:connect_google"},
                {"text": "🛠️ Pro Mode" if mode == "simple" else "🗣️ Plain English", "callback_data": "seo:mode:pro" if mode == "simple" else "seo:mode:simple"},
            ],
        ]
        return text, rows

    score = _db.get_latest_score(int(proj["id"]), db_path=db_path)
    streak = int(proj.get("streak_weeks") or 0)
    score_line = ""
    if score and score.get("total_score") is not None:
        score_line = f"\n📈 Latest Growth Score: **{int(score['total_score'])} / 100**"
    if streak > 0:
        score_line += f" · 🔥 {streak}-week streak"

    text = (
        f"👋 **Welcome back to Tuik SEO!**\n\n"
        f"{_site_pill(chat_id, db_path=db_path)}"
        f"{score_line}\n\n"
        "Pick what you'd like to do next, or just message me in plain English."
    )
    rows = [
        [
            {"text": "🔎 Website Checkup", "callback_data": "seo:checkup"},
            {"text": "🎯 Weekly Mission", "callback_data": "seo:mission"},
        ],
        [
            {"text": "🤖 AI Search Check", "callback_data": "seo:ai"},
            {"text": "📊 Growth Scorecard", "callback_data": "seo:scorecard"},
        ],
    ]
    return text, rows


def build_help_card(chat_id: str = "", *, db_path: Any = None) -> tuple[str, list[list[dict[str, str]]]]:
    text = (
        "🧭 **How Tuik SEO Helps You Grow**\n\n"
        f"{_site_pill(chat_id, db_path=db_path)}\n\n"
        "Just chat naturally, or tap any command below:\n\n"
        "• `/checkup` Run a 60-second check on any page and get 3 copy-paste fixes\n"
        "• `/mission` Get your 1 high-impact weekly task and verify it live when done\n"
        "• `/ai` See how ChatGPT, Google AI, Gemini, and Perplexity talk about your brand\n"
        "• `/threads` Find real buyer questions on Reddit, X, and YouTube with draft replies\n"
        "• `/competitor` Compare a rival's top pages, pricing, and comparison gaps\n"
        "• `/scorecard` View your 0-100 Growth Score visual card and completed wins\n"
        "• `/connect_google` Connect free read-only Google search and traffic data in 1 tap\n"
        "• `/sites` Add or switch between your tracked websites\n"
        "• `/mode` Switch between Plain English (default) and Pro / Technical details\n"
        "• `/reminders` Turn on, pause, or delete weekly Mon / Wed / Fri check-ins"
    )
    rows = [
        [
            {"text": "🔎 Website Checkup", "callback_data": "seo:checkup"},
            {"text": "🎯 Weekly Mission", "callback_data": "seo:mission"},
        ],
        [
            {"text": "💬 Buyer Questions", "callback_data": "seo:threads"},
            {"text": "📊 Growth Scorecard", "callback_data": "seo:scorecard"},
        ],
    ]
    return text, rows


def build_sites_card(chat_id: str = "", *, db_path: Any = None) -> tuple[str, list[list[dict[str, str]]]]:
    projects = _db.list_projects(db_path=db_path)
    active = _db.get_active_project(chat_id, db_path=db_path)
    active_id = int(active["id"]) if active else None

    if not projects:
        text = (
            "🌐 **Your Tracked Websites**\n\n"
            "You haven't added a website yet.\n\n"
            "Send your website link right here (for example `mysite.com`) and I'll save it "
            "and run your first 60-second Website Checkup."
        )
        rows = [
            [
                {"text": "➕ Add My Website", "callback_data": "seo:add_site"},
                {"text": "🔎 Run Quick Checkup", "callback_data": "seo:checkup"},
            ]
        ]
        return text, rows

    lines = ["🌐 **Your Tracked Websites**", ""]
    switch_buttons: list[dict[str, str]] = []
    for idx, proj in enumerate(projects[:6], start=1):
        pid = int(proj["id"])
        is_act = pid == active_id
        badge = "✅ Active" if is_act else "Tap below to switch"
        google_tag = " · Free Google data connected" if (proj.get("gsc_site_url") or proj.get("ga4_property_id")) else ""
        lines.append(f"{idx}. **{proj.get('name')}** (`{proj.get('domain')}`): {badge}{google_tag}")
        prefix = "✅ " if is_act else "🌐 "
        switch_buttons.append({
            "text": f"{prefix}{truncate_label(str(proj.get('name') or proj.get('domain')), 16)}",
            "callback_data": f"seo:site:{pid}",
        })

    lines.extend(["", "Tap a site below to switch your active focus, or add another website."])
    rows: list[list[dict[str, str]]] = []
    for i in range(0, len(switch_buttons), 2):
        rows.append(switch_buttons[i : i + 2])
    rows.append([
        {"text": "➕ Add Another Site", "callback_data": "seo:add_site"},
        {"text": "🔎 Check Active Site", "callback_data": "seo:checkup"},
    ])
    return "\n".join(lines), rows


def build_mode_card(chat_id: str = "", *, db_path: Any = None) -> tuple[str, list[list[dict[str, str]]]]:
    mode = _db.get_ux_mode(chat_id, db_path=db_path)
    simple_check = "✅ " if mode == "simple" else ""
    pro_check = "✅ " if mode == "pro" else ""

    text = (
        "⚙️ **Choose Your Explanation Style**\n\n"
        f"Current setting: **{_mode_badge(mode)}**\n\n"
        "**🗣️ Plain English (Default)**\n"
        "Clear everyday language with zero jargon. Every finding shows what we spotted, "
        "why it matters for customers, and the exact copy-paste fix.\n\n"
        "**🛠️ Pro / Technical**\n"
        "Includes full developer specs, raw page speed metrics, structured code snippets, "
        "and technical search terminology alongside every recommendation."
    )
    rows = [
        [
            {"text": f"{simple_check}🗣️ Plain English", "callback_data": "seo:mode:simple"},
            {"text": f"{pro_check}🛠️ Pro / Technical", "callback_data": "seo:mode:pro"},
        ],
        [
            {"text": "🛠️ Dev / Pro Details on Last Reply", "callback_data": "seo:pro_details"},
        ],
    ]
    return text, rows


def build_missions_card(chat_id: str = "", *, db_path: Any = None) -> tuple[str, list[list[dict[str, str]]]]:
    proj = _db.get_active_project(chat_id, db_path=db_path)
    if not proj:
        text = (
            "🎯 **Your Weekly Growth Mission**\n\n"
            "Add your website first so I can pick this week's single highest-impact task for you.\n\n"
            "Just send your site URL or tap below to run a 60-second Website Checkup."
        )
        rows = [
            [
                {"text": "➕ Add My Website", "callback_data": "seo:add_site"},
                {"text": "🔎 Website Checkup", "callback_data": "seo:checkup"},
            ]
        ]
        return text, rows

    missions = _db.get_missions(int(proj["id"]), db_path=db_path)
    active_m = next((m for m in missions if str(m.get("status") or "") in {"active", "queued", "shipped"}), None)

    if not active_m:
        text = (
            f"🎯 **Weekly Growth Mission for {proj.get('name')}**\n\n"
            "You don't have an active mission queued for this week yet.\n\n"
            "Tap below and I'll pick the single highest-impact 15-minute fix for your site, "
            "complete with copy-paste text."
        )
        rows = [
            [
                {"text": "🎯 Pick This Week's Task", "callback_data": "seo:mission"},
                {"text": "🔎 Website Checkup", "callback_data": "seo:checkup"},
            ]
        ]
        return text, rows

    mid = int(active_m["id"])
    title = str(active_m.get("title") or "This week's growth improvement").strip()
    target = str(active_m.get("target_url") or proj.get("base_url") or proj.get("domain") or "").strip()
    status = str(active_m.get("status") or "active").replace("_", " ").title()
    week = str(active_m.get("week_iso") or "").strip()
    week_note = f" ({week})" if week else ""

    text = (
        f"🎯 **Active Weekly Mission{week_note}**\n\n"
        f"**Site:** {proj.get('name')}\n"
        f"**Task:** {title}\n"
        f"**Page:** `{target}`\n"
        f"**Status:** {status}\n\n"
        "Once you publish the update on your site, tap **Verify Live** below and I'll confirm it "
        "immediately and boost your Growth Score."
    )
    rows = [
        [
            {"text": "✅ I Shipped It, Verify Live", "callback_data": f"seo:verify:{mid}"},
        ],
        [
            {"text": "🛠️ Dev / Pro Details", "callback_data": "seo:pro_details"},
            {"text": "🔄 Pick Fresh Task", "callback_data": "seo:mission"},
        ],
    ]
    return text, rows


def _schedule_display(job: dict[str, Any]) -> str:
    sched = job.get("schedule")
    if isinstance(sched, dict):
        return str(sched.get("display") or sched.get("expr") or "Scheduled")
    return str(job.get("schedule_display") or sched or "Scheduled")


def build_reminders_card(
    chat_id: str = "",
    *,
    cron_file: Any = None,
    db_path: Any = None,
) -> tuple[str, list[list[dict[str, str]]]]:
    rems = _db.list_user_reminders(cron_file=cron_file)
    if rems is None:
        return "⚠️ I couldn't read your saved weekly check-ins right now. Try again in a moment.", []

    shown = rems[:MAX_USER_CRONS]
    if not shown:
        text = (
            f"⏰ **Weekly Growth Check-Ins** (0/{MAX_USER_CRONS} active)\n\n"
            f"{_site_pill(chat_id, db_path=db_path)}\n\n"
            "You have no scheduled check-ins turned on yet.\n\n"
            "Turn on our light **Mon / Wed / Fri rhythm** anytime:\n"
            "• **Monday:** Your 1 focused task for the week\n"
            "• **Wednesday:** Fresh real-buyer questions you can answer\n"
            "• **Friday:** Your visual Growth Score recap\n\n"
            "Tap below to set it up, or tell me your own schedule."
        )
        rows = [
            [
                {"text": "⏰ Turn On Mon / Wed / Fri", "callback_data": "seo:setup_rhythm"},
                {"text": "🎯 Weekly Mission", "callback_data": "seo:mission"},
            ]
        ]
        return text, rows

    lines = [f"⏰ **Weekly Growth Check-Ins** ({len(shown)}/{MAX_USER_CRONS})", ""]
    rows = []
    for idx, job in enumerate(shown, start=1):
        jid = str(job.get("id") or "").strip()
        name = HEX12_LEAK_RE.sub("", str(job.get("name") or f"Check-in #{idx}")).strip() or f"Check-in #{idx}"
        enabled = job.get("enabled", True) is not False
        status = "Active" if enabled else "Paused"
        lines.append(f"{idx}. **{name}**: `{_schedule_display(job)}` ({status})")
        if jid and idx <= 3:
            toggle = (
                {"text": f"⏸ Pause #{idx}", "callback_data": f"rem_pause:{jid}"}
                if enabled
                else {"text": f"▶️ Resume #{idx}", "callback_data": f"rem_resume:{jid}"}
            )
            rows.append([toggle, {"text": f"🗑 Delete #{idx}", "callback_data": f"rem_del:{jid}"}])

    lines.extend(["", "Tap a button below to pause, resume, or remove any check-in."])
    return "\n".join(lines), rows


def build_connect_google_card(chat_id: str = "", *, db_path: Any = None) -> tuple[str, list[list[dict[str, str]]]]:
    proj = _db.get_active_project(chat_id, db_path=db_path)
    gsc = str(proj.get("gsc_site_url") or "").strip() if proj else ""
    ga4 = str(proj.get("ga4_property_id") or "").strip() if proj else ""

    if gsc or ga4:
        status_block = (
            f"**Status:** ✅ Connected for **{proj.get('name')}**\n"
            f"• Google Search data: `{gsc or 'Not linked yet'}`\n"
            f"• Website traffic data: `{ga4 or 'Not linked yet'}`"
        )
        btn_label = "🔄 Refresh Google Connection"
    else:
        status_block = "**Status:** Not connected yet (100% free and read-only)"
        btn_label = "🔗 Get 1-Tap Google Link"

    text = (
        "🔗 **Connect Your Free Google Search & Traffic Data**\n\n"
        f"{status_block}\n\n"
        "Connecting Google Search Console and Google Analytics lets me see which real Google "
        "searches already bring clicks to your site, which pages people visit from AI chat links, "
        "and where small headline fixes will bring the fastest wins.\n\n"
        "• **Cost:** $0 (completely free)\n"
        "• **Access:** Read-only (I can never change your site or Google account)\n"
        "• **Setup:** One tap, takes under 30 seconds"
    )
    rows = [
        [
            {"text": btn_label, "callback_data": "seo:connect_google"},
            {"text": "📊 Growth Scorecard", "callback_data": "seo:scorecard"},
        ]
    ]
    return text, rows


def build_budget_card(chat_id: str = "", *, db_path: Any = None) -> tuple[str, list[list[dict[str, str]]]]:
    proj = _db.get_active_project(chat_id, db_path=db_path)
    pid = int(proj["id"]) if proj else None
    spend = _db.get_spend_summary(pid, db_path=db_path)
    cap = proj.get("daily_budget_usd") if proj else None
    cap_line = f"${float(cap):.2f} / day (set by you)" if cap else "None (no default cap)"

    text = (
        "📊 **Transparent Data Usage**\n\n"
        f"{_site_pill(chat_id, db_path=db_path)}\n\n"
        f"• **Today:** `${spend['today_usd']:.4f}`\n"
        f"• **Last 7 days:** `${spend['week_usd']:.4f}`\n"
        f"• **Last 30 days:** `${spend['month_usd']:.4f}`\n"
        f"• **Optional daily cap:** {cap_line}\n\n"
        "There is **no default spending cap**. If you ever want me to enforce a custom daily limit "
        "(or remove one), just message me, for example: `Set a $2 daily cap` or `Remove my daily cap`."
    )
    rows = [
        [
            {"text": "📊 Growth Scorecard", "callback_data": "seo:scorecard"},
            {"text": "🔎 Website Checkup", "callback_data": "seo:checkup"},
        ]
    ]
    return text, rows
