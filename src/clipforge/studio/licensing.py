"""Per-buyer HMAC-SHA256 signed offline licensing with Machine-ID binding and CF3 expiry support."""

from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
import os
import platform
import re
import uuid


def _resolve_default_secret() -> str:
    env_val = os.environ.get("CLIPFORGE_LICENSE_SECRET", "").strip()
    if env_val:
        return env_val
    try:
        from ._private_secret import PRIVATE_SIGNING_SECRET  # type: ignore

        if PRIVATE_SIGNING_SECRET and str(PRIVATE_SIGNING_SECRET).strip():
            return str(PRIVATE_SIGNING_SECRET).strip()
    except Exception:
        pass
    return "ClipForgeStudio-v2-Commercial-HMAC-948271"


# Secret salt used for HMAC-SHA256 signing; buyers never receive Seller KeyGen or _private_secret.py.
DEFAULT_SIGNING_SECRET = _resolve_default_secret()

# Revoked keys can be added before rebuilding commercial releases.
REVOKED_KEYS: set[str] = set()


def get_machine_fingerprint() -> str:
    """Return a deterministic 12-char uppercase machine ID for this PC."""
    raw_id = ""
    if os.name == "nt":
        try:
            import winreg  # type: ignore

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Cryptography",
            ) as key:
                val, _ = winreg.QueryValueEx(key, "MachineGuid")
                if val:
                    raw_id = str(val).strip()
        except Exception:
            raw_id = ""

    if not raw_id:
        raw_id = f"{platform.node()}:{uuid.getnode()}:{platform.machine()}"

    return hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:12].upper()


def _sanitize_customer(customer_name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]", "", (customer_name or "USER").upper())
    return (cleaned or "USER")[:12]


def _sign_payload_v2(tier: str, cust: str, machine_token: str, secret: str) -> str:
    msg = f"{tier}|{cust}|{machine_token}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()[:12].upper()


def _sign_payload_v3(tier: str, cust: str, machine_token: str, expiry_token: str, secret: str) -> str:
    msg = f"CF3|{tier}|{cust}|{machine_token}|{expiry_token}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()[:12].upper()


def _normalize_expiry_token(days_valid: int | None = None, expiry_date: str | None = None) -> str:
    """Return 'LIFE' or 'YYYYMMDD' token for CF3 license keys."""
    if expiry_date:
        digits = re.sub(r"[^0-9]", "", expiry_date.strip())
        if len(digits) == 8:
            datetime.strptime(digits, "%Y%m%d")
            return digits
        if expiry_date.strip().upper() in {"LIFE", "LIFETIME", "*"}:
            return "LIFE"
        raise ValueError(f"Invalid expiry_date '{expiry_date}'. Expected YYYYMMDD or LIFE.")
    if days_valid is None or int(days_valid) <= 0:
        return "LIFE"
    exp = datetime.now(timezone.utc).date() + timedelta(days=int(days_valid))
    return exp.strftime("%Y%m%d")


def generate_license_key(
    customer_name: str,
    machine_id: str = "*",
    tier: str = "PRO",
    secret: str | None = None,
    days_valid: int | None = None,
    expiry_date: str | None = None,
    version: int = 2,
) -> str:
    """Issue a signed CF2 (legacy) or CF3 (expiry-capable) license key."""
    active_secret = secret if secret is not None else _resolve_default_secret()
    clean_tier = re.sub(r"[^A-Z0-9]", "", (tier or "PRO").upper())[:8] or "PRO"
    clean_cust = _sanitize_customer(customer_name)
    m_raw = (machine_id or "*").strip().upper()
    machine_token = "ALL" if m_raw in ("*", "ALL", "") else re.sub(r"[^A-Z0-9]", "", m_raw)[:12]

    use_v3 = version == 3 or days_valid is not None or expiry_date is not None
    if use_v3:
        exp_token = _normalize_expiry_token(days_valid=days_valid, expiry_date=expiry_date)
        sig = _sign_payload_v3(clean_tier, clean_cust, machine_token, exp_token, active_secret)
        return f"CF3-{clean_tier}-{clean_cust}-{machine_token}-{exp_token}-{sig}"

    sig = _sign_payload_v2(clean_tier, clean_cust, machine_token, active_secret)
    return f"CF2-{clean_tier}-{clean_cust}-{machine_token}-{sig}"


def verify_license_key(
    license_key: str,
    machine_id: str | None = None,
    secret: str | None = None,
    revoked_keys: set[str] | None = None,
    today: date | None = None,
) -> tuple[bool, dict]:
    """Verify CF2 or CF3 key format, revocation, HMAC signature, Machine-ID lock, and expiry."""
    active_secret = secret if secret is not None else _resolve_default_secret()
    raw = (license_key or "").strip().upper()
    if not raw:
        return False, {"reason": "License key is empty."}

    revoked = REVOKED_KEYS if revoked_keys is None else revoked_keys
    if raw in {r.strip().upper() for r in revoked}:
        return False, {"reason": "This license key has been revoked."}

    parts = raw.split("-")
    prefix = parts[0] if parts else ""
    expiry_label = "LIFETIME"

    if prefix == "CF2" and len(parts) == 5:
        _, tier, cust, machine_token, sig = parts
        expected_sig = _sign_payload_v2(tier, cust, machine_token, active_secret)
    elif prefix == "CF3" and len(parts) == 6:
        _, tier, cust, machine_token, exp_token, sig = parts
        expected_sig = _sign_payload_v3(tier, cust, machine_token, exp_token, active_secret)
        if not hmac.compare_digest(sig, expected_sig):
            return False, {"reason": "Invalid license signature."}
        if exp_token != "LIFE":
            try:
                exp_dt = datetime.strptime(exp_token, "%Y%m%d").date()
            except ValueError:
                return False, {"reason": "Corrupted license expiry date."}
            ref_today = today or datetime.now(timezone.utc).date()
            if ref_today > exp_dt:
                return False, {
                    "reason": f"License expired on {exp_dt.isoformat()}. Contact seller to renew.",
                    "expired": True,
                    "expires_at": exp_dt.isoformat(),
                }
            expiry_label = exp_dt.isoformat()
    else:
        return False, {"reason": "Invalid license key format (expected CF2-... or CF3-...)."}

    if not hmac.compare_digest(sig, expected_sig):
        return False, {"reason": "Invalid license signature."}

    current_fp = (machine_id or get_machine_fingerprint()).strip().upper()
    if machine_token != "ALL" and machine_token != current_fp:
        return False, {"reason": f"License is bound to another machine ({machine_token}). Current PC: {current_fp}"}

    return True, {
        "license_key": raw,
        "version": 3 if prefix == "CF3" else 2,
        "tier": tier,
        "customer": cust,
        "machine": "*" if machine_token == "ALL" else machine_token,
        "expires_at": expiry_label,
        "reason": "License activated successfully.",
    }
