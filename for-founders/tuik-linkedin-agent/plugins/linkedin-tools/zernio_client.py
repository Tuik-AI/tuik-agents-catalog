"""Zernio LinkedIn publishing, OAuth connect, and analytics client (stdlib only).

Verified against https://docs.zernio.com/platforms/linkedin:
- Base URL: https://zernio.com/api/v1
- Auth: Authorization: Bearer <key> (normalizes an accidental leading ``Sk_``)
- OAuth connect: GET /v1/connect/linkedin?profileId=...&scopes=...
- Accounts: GET /v1/accounts, GET /v1/profiles
- Publish / Schedule / Draft: POST /v1/posts
- List / Cancel: GET /v1/posts, DELETE /v1/posts/{postId}
- Analytics: GET /v1/analytics?platform=linkedin
"""

from __future__ import annotations

import contextlib
import json
import mimetypes
from pathlib import Path
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from http_utils import load_env_var, read_bounded, urlopen_checked
from li_rules import normalize_mode, strip_quote_block
import store
from zernio_media import (
    IMAGE_MIME_BY_EXT,
    MAX_IMAGE_BYTES,
    allowed_media_roots,
    validate_local_media_path,
)

ZERNIO_BASE = "https://zernio.com/api/v1"
ZERNIO_SETUP_URL = "https://zernio.link/marco-rodrigues"
_IMAGE_MIME_BY_EXT = IMAGE_MIME_BY_EXT
_allowed_media_roots = allowed_media_roots
_strip_telegram_quote_block = store._strip_telegram_quote_block

__all__ = [
    "MAX_IMAGE_BYTES",
    "cancel_post",
    "get_analytics",
    "get_connect_url",
    "get_linkedin_status",
    "list_posts",
    "normalize_zernio_key",
    "publish_post",
    "upload_image",
    "validate_local_media_path",
]


def normalize_zernio_key(raw_key: str) -> str:
    key = (raw_key or "").strip()
    return "sk_" + key[3:] if key.startswith("Sk_") else key


def _handle_zernio_http_error(exc: urllib.error.HTTPError) -> dict[str, Any]:
    err_json: dict[str, Any] = {}
    err_msg = ""
    with contextlib.suppress(Exception):
        raw = exc.read().decode("utf-8", errors="replace")
        err_json = json.loads(raw) if raw.strip() else {}
        err_msg = str(err_json.get("error") or err_json.get("message") or raw[:200])
    code = str(err_json.get("code") or "")
    if exc.code == 422 and "duplicate" in err_msg.lower():
        return {"ok": False, "error": "LinkedIn rejected this post because it duplicates a previously published post."}
    if exc.code == 401:
        return {"ok": False, "error": "Publishing credentials were rejected. Please check your Zernio key in /keys."}
    if code in {"reconnect_required", "linkedin_reconnect_required"}:
        return {"ok": False, "reconnect_required": True, "error": "Your LinkedIn connection expired. Tap /connect to sign back in."}
    return {"ok": False, "status": exc.code, "code": code, "error": err_msg or "The publishing service couldn't complete that request right now. Please try again."}


def _zernio_request(
    path: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    query: dict[str, Any] | None = None,
    timeout: int = 25,
) -> dict[str, Any]:
    api_key = normalize_zernio_key(load_env_var("ZERNIO_API_KEY"))
    if not api_key:
        return {
            "ok": False,
            "needs_setup": True,
            "setup_url": ZERNIO_SETUP_URL,
            "error": f"LinkedIn publishing isn't connected yet. Connect Zernio here: {ZERNIO_SETUP_URL}",
        }

    url = f"{ZERNIO_BASE}/{path.lstrip('/')}"
    if query:
        clean_q = {k: v for k, v in query.items() if v is not None and str(v).strip() != ""}
        if clean_q:
            url = f"{url}?{urllib.parse.urlencode(clean_q)}"

    headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())  # noqa: S310
    try:
        with urlopen_checked(req, timeout=timeout) as resp:
            raw = read_bounded(resp).decode("utf-8", errors="replace")
            payload = json.loads(raw) if raw.strip() else {}
            return {"ok": True, "status": resp.status, "data": payload}
    except urllib.error.HTTPError as exc:
        return _handle_zernio_http_error(exc)
    except Exception:
        return {"ok": False, "error": "Couldn't reach the publishing service right now. Please try again shortly."}


def _resolve_profile_id() -> str:
    configured = load_env_var("ZERNIO_PROFILE_ID")
    if configured:
        return configured
    res = _zernio_request("profiles")
    if not res.get("ok"):
        return ""
    profiles = (res.get("data") or {}).get("profiles") or []
    for profile in profiles:
        if isinstance(profile, dict) and profile.get("isDefault") and profile.get("_id"):
            return str(profile["_id"])
    for profile in profiles:
        if isinstance(profile, dict) and profile.get("_id"):
            return str(profile["_id"])
    return ""


def _normalize_account(account: dict[str, Any]) -> dict[str, Any]:
    return {
        "account_id": str(account.get("_id") or account.get("id") or ""),
        "name": str(account.get("displayName") or account.get("username") or account.get("name") or "LinkedIn Account"),
        "username": str(account.get("username") or ""),
        "account_type": str(account.get("accountType") or "personal"),
        "is_active": bool(account.get("isActive", True)),
    }


def get_linkedin_status() -> dict[str, Any]:
    acc_res = _zernio_request("accounts")
    if not acc_res.get("ok"):
        return acc_res
    accounts = (acc_res.get("data") or {}).get("accounts") or []
    li_accounts = [
        _normalize_account(account)
        for account in accounts
        if isinstance(account, dict) and str(account.get("platform") or "").lower() == "linkedin"
    ]
    profile_id = _resolve_profile_id()
    return {
        "ok": True,
        "connected": len(li_accounts) > 0,
        "account_count": len(li_accounts),
        "accounts": li_accounts,
        "profile_id": profile_id,
        "has_analytics_access": bool((acc_res.get("data") or {}).get("hasAnalyticsAccess", False)),
    }


def get_connect_url(*, scopes: str = "posting,analytics,comments", redirect_url: str = "") -> dict[str, Any]:
    profile_id = _resolve_profile_id()
    if not profile_id:
        return {"ok": False, "error": "Couldn't find an active workspace profile to start LinkedIn sign-in."}
    query: dict[str, Any] = {"profileId": profile_id, "scopes": scopes}
    if redirect_url:
        query["redirect_url"] = redirect_url
    res = _zernio_request("connect/linkedin", method="GET", query=query)
    if not res.get("ok"):
        return res
    data = res.get("data") or {}
    auth_url = str(data.get("authUrl") or data.get("url") or "").strip()
    if not auth_url:
        return {"ok": False, "error": "Couldn't generate a LinkedIn sign-in link right now."}
    return {"ok": True, "auth_url": auth_url, "profile_id": profile_id}


def _presign_image(resolved: Path, mime: str, data: bytes) -> dict[str, Any]:
    presign_res = _zernio_request(
        "media/presign",
        method="POST",
        body={"filename": resolved.name, "contentType": mime, "size": len(data)},
        timeout=25,
    )
    if not presign_res.get("ok"):
        return presign_res
    pdata = presign_res.get("data") or {}
    upload_url = str(pdata.get("uploadUrl") or "").strip()
    public_url = str(pdata.get("publicUrl") or "").strip()
    if not upload_url or not public_url:
        return {"ok": False, "error": "Media upload service did not return upload and public URLs."}
    return {"ok": True, "upload_url": upload_url, "public_url": public_url}


def _put_image(upload_url: str, mime: str, data: bytes) -> dict[str, Any]:
    put_req = urllib.request.Request(  # noqa: S310
        upload_url,
        data=data,
        headers={"Content-Type": mime, "Content-Length": str(len(data))},
        method="PUT",
    )
    try:
        with urlopen_checked(put_req, timeout=60, block_private_ips=True) as resp:
            if not 200 <= resp.status < 300:
                return {"ok": False, "error": "Image upload didn't complete. Please try again."}
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    except urllib.error.HTTPError:
        return {"ok": False, "error": "Image upload failed. Please try again."}
    except Exception:
        return {"ok": False, "error": "Failed uploading image to publishing storage. Please try again."}
    return {"ok": True}


def upload_image(
    image_path: str,
    *,
    allowed_roots: list[Path] | None = None,
) -> dict[str, Any]:
    ok, err, resolved = validate_local_media_path(image_path, allowed_roots=allowed_roots)
    if not ok or resolved is None:
        return {"ok": False, "error": err or "Invalid image path."}

    ext = resolved.suffix.lower()
    mime = _IMAGE_MIME_BY_EXT.get(ext) or mimetypes.guess_type(resolved.name)[0] or ""
    if not mime or not mime.startswith("image/"):
        return {"ok": False, "error": "Could not determine a valid image MIME type."}

    data = resolved.read_bytes()
    presign = _presign_image(resolved, mime, data)
    if not presign.get("ok"):
        return presign
    uploaded = _put_image(str(presign["upload_url"]), mime, data)
    if not uploaded.get("ok"):
        return uploaded
    public_url = str(presign["public_url"])
    return {
        "ok": True,
        "public_url": public_url,
        "media_item": {"url": public_url, "type": "image"},
        "content_type": mime,
        "size": len(data),
    }


def _resolve_publish_account(account_id: str) -> tuple[str | None, dict[str, Any] | None]:
    target_account = (account_id or "").strip()
    if target_account:
        return target_account, None
    status = get_linkedin_status()
    if not status.get("ok"):
        return None, status
    accounts = status.get("accounts") or []
    if not accounts:
        conn = get_connect_url()
        msg = "No LinkedIn account is connected yet."
        if conn.get("ok") and conn.get("auth_url"):
            msg += f" → [Tap here to connect LinkedIn]({conn['auth_url']})"
        return None, {"ok": False, "needs_connect": True, "error": msg, "auth_url": conn.get("auth_url", "")}
    return str(accounts[0]["account_id"]), None


def _platform_specific(
    *,
    first_comment: str,
    organization_urn: str,
    poll: dict[str, Any] | None,
    disable_link_preview: bool,
) -> dict[str, Any]:
    data: dict[str, Any] = {}
    if first_comment.strip():
        data["firstComment"] = first_comment.strip()
    if organization_urn.strip():
        data["organizationUrn"] = organization_urn.strip()
    if disable_link_preview:
        data["disableLinkPreview"] = True
    if poll and isinstance(poll, dict):
        data["poll"] = poll
    return data


def _build_publish_payload(
    *,
    clean_text: str,
    target_account: str,
    clean_mode: str,
    scheduled_for: str,
    first_comment: str,
    organization_urn: str,
    poll: dict[str, Any] | None,
    disable_link_preview: bool,
    resolved_media: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    platform_entry: dict[str, Any] = {"platform": "linkedin", "accountId": target_account}
    specific = _platform_specific(
        first_comment=first_comment,
        organization_urn=organization_urn,
        poll=poll,
        disable_link_preview=disable_link_preview,
    )
    if specific:
        platform_entry["platformSpecificData"] = specific

    payload: dict[str, Any] = {"content": clean_text, "platforms": [platform_entry]}
    if resolved_media:
        payload["mediaItems"] = resolved_media
    if clean_mode == "now":
        payload["publishNow"] = True
    elif clean_mode == "schedule":
        if not scheduled_for.strip():
            return None, {"ok": False, "error": "Please pick a date and time before scheduling this post."}
        payload["scheduledFor"] = scheduled_for.strip()
    else:
        payload["isDraft"] = True
    return payload, None


def _validate_publish(content: str, mode: str, approved_by_user: bool) -> tuple[str, str, dict[str, Any] | None]:
    clean_text = strip_quote_block(content)
    if not clean_text:
        return "", "", {"ok": False, "error": "Post content cannot be empty."}
    if len(clean_text) > 3000:
        return "", "", {"ok": False, "error": f"Post is {len(clean_text)} characters, and LinkedIn's limit is 3,000."}
    clean_mode = normalize_mode(mode)
    if clean_mode not in {"draft", "now", "schedule"}:
        return "", "", {"ok": False, "error": "mode must be 'draft', 'now', or 'schedule'."}
    if clean_mode in {"now", "schedule"} and not approved_by_user:
        return "", "", {
            "ok": False,
            "approval_required": True,
            "error": "Please show the draft to the user and get their explicit approval before publishing or scheduling.",
        }
    return clean_text, clean_mode, None


def _resolve_publish_media(image_path: str, media_items: list[dict[str, Any]] | None) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    resolved_media = list(media_items or [])
    clean_image = (image_path or "").strip()
    if clean_image and not resolved_media:
        uploaded = upload_image(clean_image)
        if not uploaded.get("ok"):
            return [], uploaded
        resolved_media = [uploaded["media_item"]]
    return resolved_media, None


def _extract_publish_result(post: dict[str, Any], *, clean_mode: str, scheduled_for: str) -> dict[str, Any]:
    platforms = post.get("platforms") or []
    platform_url = ""
    if platforms and isinstance(platforms[0], dict):
        platform_url = str(platforms[0].get("platformPostUrl") or "")
    return {
        "ok": True,
        "post_id": str(post.get("_id") or post.get("id") or ""),
        "status": str(post.get("status") or clean_mode),
        "scheduled_for": str(post.get("scheduledFor") or scheduled_for or ""),
        "post_url": platform_url,
    }


def publish_post(
    *,
    content: str,
    mode: str = "draft",
    scheduled_for: str = "",
    first_comment: str = "",
    account_id: str = "",
    organization_urn: str = "",
    poll: dict[str, Any] | None = None,
    disable_link_preview: bool = False,
    image_path: str = "",
    media_items: list[dict[str, Any]] | None = None,
    approved_by_user: bool = False,
) -> dict[str, Any]:
    clean_text, clean_mode, err = _validate_publish(content, mode, approved_by_user)
    if err:
        return err

    target_account, acc_err = _resolve_publish_account(account_id)
    if not target_account:
        return acc_err or {"ok": False, "error": "No LinkedIn account available."}

    resolved_media, media_err = _resolve_publish_media(image_path, media_items)
    if media_err:
        return media_err

    payload, payload_err = _build_publish_payload(
        clean_text=clean_text,
        target_account=target_account,
        clean_mode=clean_mode,
        scheduled_for=scheduled_for,
        first_comment=first_comment,
        organization_urn=organization_urn,
        poll=poll,
        disable_link_preview=disable_link_preview,
        resolved_media=resolved_media,
    )
    if payload_err or payload is None:
        return payload_err or {"ok": False, "error": "Invalid publish payload."}

    res = _zernio_request("posts", method="POST", body=payload)
    if not res.get("ok"):
        return res
    post = (res.get("data") or {}).get("post") or res.get("data") or {}
    result = _extract_publish_result(post, clean_mode=clean_mode, scheduled_for=scheduled_for)
    result["media_attached"] = len(resolved_media) > 0
    return result


def _trim_listed_post(post: dict[str, Any]) -> dict[str, Any]:
    return {
        "post_id": str(post.get("_id") or post.get("id") or ""),
        "status": str(post.get("status") or ""),
        "scheduled_for": str(post.get("scheduledFor") or ""),
        "preview": " ".join(str(post.get("content") or "").split())[:140],
    }


def list_posts(*, status: str = "", limit: int = 10) -> dict[str, Any]:
    clean_limit = max(1, min(int(limit or 10), 25))
    q: dict[str, Any] = {"platform": "linkedin", "limit": clean_limit}
    if status and status.strip().lower() in {"draft", "scheduled", "published", "failed"}:
        q["status"] = status.strip().lower()
    res = _zernio_request("posts", method="GET", query=q)
    if not res.get("ok"):
        return res
    data = res.get("data") or {}
    raw_posts = data.get("posts") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    items = [_trim_listed_post(post) for post in (raw_posts or [])[:clean_limit] if isinstance(post, dict)]
    return {"ok": True, "count": len(items), "posts": items}


def cancel_post(post_id: str, *, approved_by_user: bool = False) -> dict[str, Any]:
    if not approved_by_user:
        return {"ok": False, "approval_required": True, "error": "Please confirm with the user before cancelling a scheduled post."}
    pid = (post_id or "").strip()
    if not pid:
        return {"ok": False, "error": "post_id is required."}
    res = _zernio_request(f"posts/{urllib.parse.quote(pid, safe='')}", method="DELETE")
    if not res.get("ok"):
        return res
    return {"ok": True, "cancelled_post_id": pid}


def get_analytics(*, limit: int = 15) -> dict[str, Any]:
    res = _zernio_request("analytics", method="GET", query={"platform": "linkedin", "limit": max(1, min(int(limit or 15), 30))})
    if not res.get("ok"):
        return res
    return {"ok": True, "analytics": res.get("data") or {}}
