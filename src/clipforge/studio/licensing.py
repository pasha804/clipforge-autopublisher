"""Per-buyer HMAC-SHA256 signed offline licensing with Machine-ID binding."""

import hashlib
import hmac
import os
import platform
import re
import uuid


# Secret salt used for HMAC-SHA256 signing; buyers never receive tools/keygen.py.
DEFAULT_SIGNING_SECRET = os.environ.get(
    "CLIPFORGE_LICENSE_SECRET",
    "ClipForgeStudio-v2-Commercial-HMAC-948271",
)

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


def _sign_payload(tier: str, cust: str, machine_token: str, secret: str) -> str:
    msg = f"{tier}|{cust}|{machine_token}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()[:12].upper()


def generate_license_key(
    customer_name: str,
    machine_id: str = "*",
    tier: str = "PRO",
    secret: str = DEFAULT_SIGNING_SECRET,
) -> str:
    """Issue a signed CF2 license key bound to a customer name and optional machine ID."""
    clean_tier = re.sub(r"[^A-Z0-9]", "", (tier or "PRO").upper())[:8] or "PRO"
    clean_cust = _sanitize_customer(customer_name)
    m_raw = (machine_id or "*").strip().upper()
    machine_token = "ALL" if m_raw in ("*", "ALL", "") else re.sub(r"[^A-Z0-9]", "", m_raw)[:12]
    sig = _sign_payload(clean_tier, clean_cust, machine_token, secret)
    return f"CF2-{clean_tier}-{clean_cust}-{machine_token}-{sig}"


def verify_license_key(
    license_key: str,
    machine_id: str | None = None,
    secret: str = DEFAULT_SIGNING_SECRET,
    revoked_keys: set[str] | None = None,
) -> tuple[bool, dict]:
    """Verify key format, revocation status, HMAC signature, and Machine-ID lock."""
    raw = (license_key or "").strip().upper()
    if not raw:
        return False, {"reason": "License key is empty."}

    revoked = REVOKED_KEYS if revoked_keys is None else revoked_keys
    if raw in {r.strip().upper() for r in revoked}:
        return False, {"reason": "This license key has been revoked."}

    parts = raw.split("-")
    if len(parts) != 5 or parts[0] != "CF2":
        return False, {"reason": "Invalid license key format (expected CF2-...)."}

    _, tier, cust, machine_token, sig = parts
    expected_sig = _sign_payload(tier, cust, machine_token, secret)
    if not hmac.compare_digest(sig, expected_sig):
        return False, {"reason": "Invalid license signature."}

    current_fp = (machine_id or get_machine_fingerprint()).strip().upper()
    if machine_token != "ALL" and machine_token != current_fp:
        return False, {"reason": f"License is bound to another machine ({machine_token}). Current PC: {current_fp}"}

    return True, {
        "license_key": raw,
        "tier": tier,
        "customer": cust,
        "machine": "*" if machine_token == "ALL" else machine_token,
        "reason": "License activated successfully.",
    }
