"""Zernio social outreach client for Lead Sourcing Agent (stdlib only, SSRF-checked).

Supports OAuth connect URLs, connected account listing, and confirm-first social outreach
(DMs, post comments, and publishing/scheduling) via Zernio v1 REST API:
- Base URL: https://zernio.com/api/v1
- Auth: Authorization: Bearer <ZERNIO_API_KEY> (normalizes accidental leading ``Sk_``)
- Profiles / Accounts: GET /v1/profiles, GET /v1/accounts
- OAuth connect: GET /v1/connect/{platform}?profileId=...
- Inbox DMs: GET /v1/inbox/conversations, POST /v1/inbox/conversations/{id}/messages,
  POST /v1/inbox/comments/{postId}/{commentId}/private-reply, POST /v1/inbox/messages
- Comments: POST /v1/inbox/comments/{postId}
- Posts: POST /v1/posts
"""
from __future__ import annotations

from typing import Any
from urllib.parse import quote, urlencode

from ls_http_utils import get_env_var, http_json_request, sanitize_untrusted_text, validate_public_http_url

ZERNIO_BASE = "https://zernio.com/api/v1"
ZERNIO_SETUP_URL = "https://zernio.link/marco-rodrigues"

ALLOWED_PLATFORMS: dict[str, str] = {
    "linkedin": "LinkedIn",
    "twitter": "X",
    "instagram": "Instagram",
    "facebook": "Facebook",
    "threads": "Threads",
    "bluesky": "Bluesky",
    "tiktok": "TikTok",
}

_PLATFORM_ALIASES: dict[str, str] = {
    "x": "twitter",
    "x.com": "twitter",
    "twitter.com": "twitter",
    "li": "linkedin",
    "linkedin.com": "linkedin",
    "ig": "instagram",
    "fb": "facebook",
}

ALLOWED_ACTIONS = frozenset({
    "connect_url",
    "list_accounts",
    "send_dm",
    "send_comment",
    "publish_post",
})


def normalize_zernio_key(raw_key: str) -> str:
    key = (raw_key or "").strip()
    return "sk_" + key[3:] if key.startswith("Sk_") else key


def normalize_platform(platform: str) -> str:
    tok = (platform or "").strip().lower().lstrip("@")
    return _PLATFORM_ALIASES.get(tok, tok)


def _friendly_http_error(res: dict[str, Any], *, platform_label: str = "social") -> dict[str, Any]:
    status = int(res.get("status") or 0)
    raw_err = str(res.get("error") or "")
    low = raw_err.lower()
    if res.get("credits_exhausted") or status == 402:
        return {
            "ok": False,
            "credits_exhausted": True,
            "provider": "zernio",
            "message": "Your Zernio plan limit or credits were reached. Please check your Zernio billing to continue.",
        }
    if status == 401:
        return {
            "ok": False,
            "message": "Social outreach credentials were rejected. Ask your workspace admin to update the Zernio key with /keys.",
        }
    if "reconnect_required" in low or "token expired" in low or "expired" in low:
        return {
            "ok": False,
            "reconnect_required": True,
            "message": f"Your {platform_label} connection expired. Ask me for a fresh sign-in link to reconnect.",
        }
    if status == 422 and "duplicate" in low:
        return {
            "ok": False,
            "message": f"{platform_label} rejected this post because it duplicates a previous post.",
        }
    if status == 403:
        return {
            "ok": False,
            "message": f"Your connected {platform_label} account doesn't have permission for this action. Try reconnecting it with a fresh sign-in link.",
        }
    if status == 404:
        return {
            "ok": False,
            "message": f"Couldn't find that {platform_label} conversation or post. Please double-check the post or conversation ID.",
        }
    if status == 0:
        return {
            "ok": False,
            "message": "Couldn't reach the social outreach service right now. Please try again shortly.",
        }
    return {
        "ok": False,
        "message": f"Couldn't complete the {platform_label} action right now. Please verify your connected account and try again.",
    }


def _zernio_request(
    path: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    query: dict[str, Any] | None = None,
    timeout: int = 25,
    platform_label: str = "social",
) -> dict[str, Any]:
    api_key = normalize_zernio_key(get_env_var("ZERNIO_API_KEY"))
    if not api_key:
        return {
            "ok": False,
            "needs_setup": True,
            "setup_url": ZERNIO_SETUP_URL,
            "message": (
                f"Social outreach isn't set up yet. Connect your Zernio account here ({ZERNIO_SETUP_URL}) "
                "and add your key using /keys."
            ),
        }

    url = f"{ZERNIO_BASE}/{path.lstrip('/')}"
    if query:
        clean_q = {k: v for k, v in query.items() if v is not None and str(v).strip() != ""}
        if clean_q:
            url = f"{url}?{urlencode(clean_q)}"

    res = http_json_request(
        url,
        method=method.upper(),
        headers={"Authorization": f"Bearer {api_key}"},
        payload=body,
        timeout=timeout,
    )
    if not res.get("ok"):
        return _friendly_http_error(res, platform_label=platform_label)
    data = res.get("data")
    return {
        "ok": True,
        "status": int(res.get("status") or 200),
        "data": data if isinstance(data, (dict, list)) else {},
    }


def _resolve_profile_id() -> str:
    configured = get_env_var("ZERNIO_PROFILE_ID")
    if configured:
        return configured
    res = _zernio_request("profiles")
    if not res.get("ok"):
        return ""
    data = res.get("data")
    profiles = data.get("profiles") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    for profile in profiles or []:
        if isinstance(profile, dict) and profile.get("isDefault") and (profile.get("_id") or profile.get("id")):
            return str(profile.get("_id") or profile.get("id"))
    for profile in profiles or []:
        if isinstance(profile, dict) and (profile.get("_id") or profile.get("id")):
            return str(profile.get("_id") or profile.get("id"))
    return ""


def _normalize_account(account: dict[str, Any]) -> dict[str, Any]:
    raw_plat = normalize_platform(str(account.get("platform") or ""))
    label = ALLOWED_PLATFORMS.get(raw_plat, raw_plat.title() if raw_plat else "Social")
    return {
        "account_id": str(account.get("_id") or account.get("id") or ""),
        "platform": raw_plat,
        "platform_label": label,
        "name": sanitize_untrusted_text(
            str(account.get("displayName") or account.get("username") or account.get("name") or f"{label} Account"),
            100,
        ),
        "username": sanitize_untrusted_text(str(account.get("username") or ""), 80),
        "account_type": str(account.get("accountType") or "personal"),
        "is_active": bool(account.get("isActive", True)),
    }


def list_accounts(*, platform: str = "") -> dict[str, Any]:
    plat = normalize_platform(platform) if (platform or "").strip() else ""
    if plat and plat not in ALLOWED_PLATFORMS:
        supported = ", ".join(ALLOWED_PLATFORMS.values())
        return {"ok": False, "message": f"Unsupported social platform '{platform}'. Supported platforms: {supported}."}

    acc_res = _zernio_request("accounts", platform_label=ALLOWED_PLATFORMS.get(plat, "social"))
    if not acc_res.get("ok"):
        return acc_res
    data = acc_res.get("data")
    raw_accounts = data.get("accounts") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    accounts: list[dict[str, Any]] = []
    for item in raw_accounts or []:
        if not isinstance(item, dict):
            continue
        norm = _normalize_account(item)
        if plat and norm["platform"] != plat:
            continue
        accounts.append(norm)
    profile_id = _resolve_profile_id()
    return {
        "ok": True,
        "connected": len(accounts) > 0,
        "platform": plat or "all",
        "account_count": len(accounts),
        "accounts": accounts,
        "profile_id": profile_id,
    }


def get_connect_url(
    platform: str = "linkedin",
    *,
    scopes: str = "",
    redirect_url: str = "",
) -> dict[str, Any]:
    plat = normalize_platform(platform or "linkedin")
    if plat not in ALLOWED_PLATFORMS:
        supported = ", ".join(ALLOWED_PLATFORMS.values())
        return {"ok": False, "message": f"Unsupported social platform '{platform}'. Supported platforms: {supported}."}
    label = ALLOWED_PLATFORMS[plat]

    api_key = normalize_zernio_key(get_env_var("ZERNIO_API_KEY"))
    if not api_key:
        return {
            "ok": False,
            "needs_setup": True,
            "platform": plat,
            "platform_label": label,
            "setup_url": ZERNIO_SETUP_URL,
            "message": (
                f"{label} outreach isn't set up yet. Connect your Zernio account here ({ZERNIO_SETUP_URL}) "
                "and add your key using /keys."
            ),
        }

    profile_id = _resolve_profile_id()
    if not profile_id:
        return {"ok": False, "message": f"Couldn't find an active Zernio profile to start {label} sign-in."}

    query: dict[str, Any] = {"profileId": profile_id}
    eff_scopes = (scopes or "").strip() or ("posting,analytics,comments" if plat == "linkedin" else "")
    if eff_scopes:
        query["scopes"] = eff_scopes
    if (redirect_url or "").strip():
        url_err = validate_public_http_url(redirect_url.strip())
        if url_err:
            return {"ok": False, "message": f"Invalid redirect URL: {url_err}"}
        query["redirect_url"] = redirect_url.strip()

    res = _zernio_request(f"connect/{quote(plat, safe='')}", method="GET", query=query, platform_label=label)
    if not res.get("ok"):
        return res
    data = res.get("data") if isinstance(res.get("data"), dict) else {}
    auth_url = str(data.get("authUrl") or data.get("url") or "").strip()
    if not auth_url:
        return {"ok": False, "message": f"Couldn't generate a {label} sign-in link right now."}
    return {
        "ok": True,
        "platform": plat,
        "platform_label": label,
        "auth_url": auth_url,
        "connect_url": auth_url,
        "profile_id": profile_id,
        "message": f"Tap the link to connect {label}: [Connect {label}]({auth_url})",
    }


def _resolve_account(platform: str, account_id: str = "") -> tuple[str, dict[str, Any] | None]:
    plat = normalize_platform(platform or "linkedin")
    if plat not in ALLOWED_PLATFORMS:
        supported = ", ".join(ALLOWED_PLATFORMS.values())
        return "", {"ok": False, "message": f"Unsupported social platform '{platform}'. Supported platforms: {supported}."}
    label = ALLOWED_PLATFORMS[plat]
    explicit = (account_id or "").strip()
    if explicit:
        return explicit, None

    status = list_accounts(platform=plat)
    if not status.get("ok"):
        return "", status
    accounts = list(status.get("accounts") or [])
    active = [a for a in accounts if a.get("is_active")]
    chosen = active or accounts
    if not chosen:
        conn = get_connect_url(plat)
        auth_url = str(conn.get("auth_url") or "")
        msg = f"No {label} account is connected yet."
        if auth_url:
            msg += f" Tap here to sign in: [Connect {label}]({auth_url})"
        return "", {
            "ok": False,
            "needs_connect": True,
            "platform": plat,
            "platform_label": label,
            "connect_url": auth_url,
            "auth_url": auth_url,
            "message": msg,
        }
    return str(chosen[0]["account_id"]), None


def _extract_conversation_fields(conv: dict[str, Any]) -> list[str]:
    fields = [
        str(conv.get("participantId") or ""),
        str(conv.get("participantUsername") or ""),
        str(conv.get("participantName") or ""),
    ]
    for part in conv.get("participants") or []:
        if isinstance(part, dict):
            fields.extend(str(part.get(k) or "") for k in ("id", "username", "handle", "name"))
    return [f.strip().lower().lstrip("@") for f in fields if f.strip()]


def _match_conversation_for_recipient(platform: str, account_id: str, recipient_id: str) -> str:
    needle = (recipient_id or "").strip().lower().lstrip("@")
    if not needle:
        return ""
    res = _zernio_request(
        "inbox/conversations",
        method="GET",
        query={"platform": platform, "accountId": account_id},
        platform_label=ALLOWED_PLATFORMS.get(platform, "social"),
    )
    if not res.get("ok"):
        return ""
    data = res.get("data")
    convs = data.get("conversations") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    for conv in convs or []:
        if not isinstance(conv, dict):
            continue
        cid = str(conv.get("_id") or conv.get("id") or conv.get("conversationId") or "").strip()
        if cid and needle in _extract_conversation_fields(conv):
            return cid
    return ""


def _dispatch_dm_request(
    *,
    plat: str,
    label: str,
    target_account: str,
    clean_msg: str,
    conv_id: str,
    pid: str,
    cid: str,
    recip: str,
) -> dict[str, Any]:
    if conv_id:
        return _zernio_request(
            f"inbox/conversations/{quote(conv_id, safe='')}/messages",
            method="POST",
            body={"accountId": target_account, "message": clean_msg},
            platform_label=label,
        )
    if pid and cid:
        return _zernio_request(
            f"inbox/comments/{quote(pid, safe='')}/{quote(cid, safe='')}/private-reply",
            method="POST",
            body={"accountId": target_account, "message": clean_msg},
            platform_label=label,
        )
    if recip:
        return _zernio_request(
            "inbox/messages",
            method="POST",
            body={"accountId": target_account, "platform": plat, "recipientId": recip, "message": clean_msg},
            platform_label=label,
        )
    return {
        "ok": False,
        "message": "Provide a conversation_id, a recipient_id, or both post_id and comment_id to send a DM.",
    }


def _validate_dm_message(message: str) -> tuple[str, dict[str, Any] | None]:
    clean_msg = (message or "").strip()
    if not clean_msg:
        return "", {"ok": False, "message": "Message text is required to send a DM."}
    if len(clean_msg) > 2000:
        return "", {"ok": False, "message": f"DM is {len(clean_msg)} characters. Keep direct messages under 2,000 characters."}
    return clean_msg, None


def _format_dm_response(
    res: dict[str, Any],
    *,
    plat: str,
    label: str,
    target_account: str,
    conv_id: str,
) -> dict[str, Any]:
    if not res.get("ok"):
        return res
    data = res.get("data") if isinstance(res.get("data"), dict) else {}
    return {
        "ok": True,
        "action": "send_dm",
        "platform": plat,
        "platform_label": label,
        "account_id": target_account,
        "conversation_id": conv_id or str(data.get("conversationId") or ""),
        "message_id": str(data.get("messageId") or data.get("_id") or data.get("id") or ""),
    }


def send_dm(
    *,
    platform: str = "linkedin",
    message: str = "",
    conversation_id: str = "",
    recipient_id: str = "",
    post_id: str = "",
    comment_id: str = "",
    account_id: str = "",
) -> dict[str, Any]:
    plat = normalize_platform(platform or "linkedin")
    label = ALLOWED_PLATFORMS.get(plat, "social")
    clean_msg, msg_err = _validate_dm_message(message)
    if msg_err is not None:
        return msg_err

    target_account, err = _resolve_account(plat, account_id)
    if err is not None:
        return err

    conv_id = (conversation_id or "").strip()
    pid = (post_id or "").strip()
    cid = (comment_id or "").strip()
    recip = (recipient_id or "").strip()
    if not conv_id and recip and not (pid and cid):
        conv_id = _match_conversation_for_recipient(plat, target_account, recip)

    res = _dispatch_dm_request(
        plat=plat,
        label=label,
        target_account=target_account,
        clean_msg=clean_msg,
        conv_id=conv_id,
        pid=pid,
        cid=cid,
        recip=recip,
    )
    return _format_dm_response(res, plat=plat, label=label, target_account=target_account, conv_id=conv_id)


def send_comment(
    *,
    platform: str = "linkedin",
    post_id: str = "",
    message: str = "",
    comment_id: str = "",
    account_id: str = "",
) -> dict[str, Any]:
    plat = normalize_platform(platform or "linkedin")
    label = ALLOWED_PLATFORMS.get(plat, "social")
    pid = (post_id or "").strip()
    clean_msg = (message or "").strip()
    if not pid:
        return {"ok": False, "message": "post_id is required to post a comment."}
    if not clean_msg:
        return {"ok": False, "message": "Comment message cannot be empty."}
    if len(clean_msg) > 1500:
        return {"ok": False, "message": f"Comment is {len(clean_msg)} characters. Keep comments under 1,500 characters."}

    target_account, err = _resolve_account(plat, account_id)
    if err is not None:
        return err

    body: dict[str, Any] = {"accountId": target_account, "message": clean_msg}
    if (comment_id or "").strip():
        body["commentId"] = comment_id.strip()

    res = _zernio_request(
        f"inbox/comments/{quote(pid, safe='')}",
        method="POST",
        body=body,
        platform_label=label,
    )
    if not res.get("ok"):
        return res
    data = res.get("data") if isinstance(res.get("data"), dict) else {}
    return {
        "ok": True,
        "action": "send_comment",
        "platform": plat,
        "platform_label": label,
        "account_id": target_account,
        "post_id": pid,
        "comment_id": str(data.get("commentId") or data.get("_id") or data.get("id") or ""),
    }


def _validate_publish_post_inputs(
    plat: str,
    label: str,
    content: str,
    mode: str,
    scheduled_for: str,
) -> tuple[str, str, dict[str, Any] | None]:
    clean_text = (content or "").strip()
    if not clean_text:
        return "", "", {"ok": False, "message": "Post content cannot be empty."}
    max_len = 3000 if plat == "linkedin" else 4000
    if len(clean_text) > max_len:
        return "", "", {"ok": False, "message": f"Post is {len(clean_text)} characters. {label}'s limit is {max_len:,}."}
    clean_mode = (mode or "now").strip().lower()
    if clean_mode not in {"draft", "now", "schedule"}:
        return "", "", {"ok": False, "message": "mode must be 'draft', 'now', or 'schedule'."}
    if clean_mode == "schedule" and not (scheduled_for or "").strip():
        return "", "", {"ok": False, "message": "scheduled_for (ISO-8601 timestamp) is required when mode is 'schedule'."}
    return clean_text, clean_mode, None


def _build_publish_post_payload(
    *,
    plat: str,
    target_account: str,
    clean_text: str,
    clean_mode: str,
    scheduled_for: str,
    first_comment: str,
) -> dict[str, Any]:
    platform_entry: dict[str, Any] = {"platform": plat, "accountId": target_account}
    if (first_comment or "").strip():
        platform_entry["platformSpecificData"] = {"firstComment": first_comment.strip()}
    payload: dict[str, Any] = {"content": clean_text, "platforms": [platform_entry]}
    if clean_mode == "now":
        payload["publishNow"] = True
    elif clean_mode == "schedule":
        payload["scheduledFor"] = scheduled_for.strip()
    else:
        payload["isDraft"] = True
    return payload


def _format_published_post_response(
    raw_data: Any,
    *,
    plat: str,
    label: str,
    target_account: str,
    clean_mode: str,
    scheduled_for: str,
) -> dict[str, Any]:
    data_dict = raw_data if isinstance(raw_data, dict) else {}
    post = data_dict.get("post") if isinstance(data_dict.get("post"), dict) else data_dict
    platforms = post.get("platforms") or []
    post_url = str(platforms[0].get("platformPostUrl") or "") if platforms and isinstance(platforms[0], dict) else ""
    return {
        "ok": True,
        "action": "publish_post",
        "platform": plat,
        "platform_label": label,
        "account_id": target_account,
        "post_id": str(post.get("_id") or post.get("id") or ""),
        "status": str(post.get("status") or clean_mode),
        "scheduled_for": str(post.get("scheduledFor") or scheduled_for or ""),
        "post_url": post_url,
    }


def publish_post(
    *,
    platform: str = "linkedin",
    content: str = "",
    mode: str = "now",
    scheduled_for: str = "",
    first_comment: str = "",
    account_id: str = "",
) -> dict[str, Any]:
    plat = normalize_platform(platform or "linkedin")
    label = ALLOWED_PLATFORMS.get(plat, "social")
    clean_text, clean_mode, val_err = _validate_publish_post_inputs(plat, label, content, mode, scheduled_for)
    if val_err is not None:
        return val_err

    target_account, err = _resolve_account(plat, account_id)
    if err is not None:
        return err

    payload = _build_publish_post_payload(
        plat=plat,
        target_account=target_account,
        clean_text=clean_text,
        clean_mode=clean_mode,
        scheduled_for=scheduled_for,
        first_comment=first_comment,
    )
    res = _zernio_request("posts", method="POST", body=payload, platform_label=label)
    if not res.get("ok"):
        return res
    return _format_published_post_response(
        res.get("data"),
        plat=plat,
        label=label,
        target_account=target_account,
        clean_mode=clean_mode,
        scheduled_for=scheduled_for,
    )


def social_outreach(
    *,
    action: str = "list_accounts",
    platform: str = "linkedin",
    message: str = "",
    content: str = "",
    conversation_id: str = "",
    recipient_id: str = "",
    post_id: str = "",
    comment_id: str = "",
    mode: str = "now",
    scheduled_for: str = "",
    first_comment: str = "",
    account_id: str = "",
    scopes: str = "",
    redirect_url: str = "",
) -> dict[str, Any]:
    act = (action or "list_accounts").strip().lower()
    if act == "list_accounts":
        return list_accounts(platform=platform if platform and platform.lower() != "all" else "")
    if act == "connect_url":
        return get_connect_url(platform=platform or "linkedin", scopes=scopes, redirect_url=redirect_url)
    if act == "send_dm":
        return send_dm(
            platform=platform or "linkedin",
            message=message or content,
            conversation_id=conversation_id,
            recipient_id=recipient_id,
            post_id=post_id,
            comment_id=comment_id,
            account_id=account_id,
        )
    if act == "send_comment":
        return send_comment(
            platform=platform or "linkedin",
            post_id=post_id,
            message=message or content,
            comment_id=comment_id,
            account_id=account_id,
        )
    if act == "publish_post":
        return publish_post(
            platform=platform or "linkedin",
            content=content or message,
            mode=mode,
            scheduled_for=scheduled_for,
            first_comment=first_comment,
            account_id=account_id,
        )
    return {
        "ok": False,
        "message": f"Unknown social outreach action '{act}'. Use connect_url, list_accounts, send_dm, send_comment, or publish_post.",
    }
