"""Official Meta Graph API publisher for Instagram Reels & Facebook Pages (zero browser, zero CAPTCHA)."""

from pathlib import Path
import httpx


GRAPH_BASE = "https://graph.facebook.com/v21.0"


def verify_meta_token(access_token: str, page_id: str = "", ig_user_id: str = "") -> tuple[bool, str]:
    """Validate an official Meta Graph API Page/User access token against /me."""
    token = (access_token or "").strip()
    if not token:
        return False, "Meta access token is empty."
    try:
        resp = httpx.get(f"{GRAPH_BASE}/me", params={"fields": "id,name", "access_token": token}, timeout=12.0)
        if resp.status_code != 200:
            return False, f"Meta Graph API error ({resp.status_code}): {resp.text[:160]}"
        data = resp.json()
        label = data.get("name") or data.get("id") or "Connected"
        extra = []
        if page_id.strip():
            extra.append(f"Page {page_id.strip()}")
        if ig_user_id.strip():
            extra.append(f"IG {ig_user_id.strip()}")
        return True, f"✓ Official Meta Graph API connected ({label}{(' · ' + ', '.join(extra)) if extra else ''})."
    except Exception as exc:
        return False, f"Network error verifying Meta token: {exc}"


def publish_facebook_page_video_api(
    video_path: Path | str,
    caption: str,
    page_id: str,
    access_token: str,
) -> dict:
    """Publish a local MP4 directly to a Facebook Page via official Graph API (multipart upload)."""
    vid = Path(video_path).resolve()
    if not vid.exists():
        raise FileNotFoundError(f"Video not found: {vid}")
    if not page_id.strip() or not access_token.strip():
        raise ValueError("Facebook Page ID and Meta Access Token are required.")

    url = f"https://graph-video.facebook.com/v21.0/{page_id.strip()}/videos"
    with vid.open("rb") as fh:
        resp = httpx.post(
            url,
            data={"description": caption.strip(), "access_token": access_token.strip()},
            files={"source": (vid.name, fh, "video/mp4")},
            timeout=180.0,
        )
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"Meta Graph API Facebook publish failed ({resp.status_code}): {resp.text[:220]}")
    return resp.json()


def publish_instagram_reel_api(
    public_video_url: str,
    caption: str,
    ig_user_id: str,
    access_token: str,
) -> dict:
    """Create and publish an Instagram Reel via official Content Publishing Graph API (requires public HTTPS URL)."""
    if not ig_user_id.strip() or not access_token.strip():
        raise ValueError("Instagram Business/Creator User ID and Meta Access Token are required.")
    if not public_video_url.strip().startswith("https://"):
        raise ValueError("Official Instagram Graph API requires a publicly reachable HTTPS video URL.")

    c_resp = httpx.post(
        f"{GRAPH_BASE}/{ig_user_id.strip()}/media",
        data={
            "media_type": "REELS",
            "video_url": public_video_url.strip(),
            "caption": caption.strip()[:2200],
            "access_token": access_token.strip(),
        },
        timeout=30.0,
    )
    if c_resp.status_code not in (200, 201):
        raise RuntimeError(f"Instagram container creation failed ({c_resp.status_code}): {c_resp.text[:220]}")
    creation_id = c_resp.json().get("id")
    if not creation_id:
        raise RuntimeError("Instagram Graph API did not return a creation_id.")

    p_resp = httpx.post(
        f"{GRAPH_BASE}/{ig_user_id.strip()}/media_publish",
        data={"creation_id": creation_id, "access_token": access_token.strip()},
        timeout=30.0,
    )
    if p_resp.status_code not in (200, 201):
        raise RuntimeError(f"Instagram Reel publish failed ({p_resp.status_code}): {p_resp.text[:220]}")
    return p_resp.json()
