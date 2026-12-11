#!/usr/bin/env python3
"""Owner-only Admin Key Generator for issuing per-buyer ClipForge Studio licenses."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clipforge.studio.licensing import generate_license_key, get_machine_fingerprint


def main() -> int:
    parser = argparse.ArgumentParser(description="ClipForge Studio Admin License Key Generator")
    parser.add_argument("--customer", required=True, help="Buyer name or short identifier")
    parser.add_argument(
        "--machine",
        default="*",
        help="Buyer Machine-ID shown on their activation screen (or '*' for non-locked key)",
    )
    parser.add_argument("--tier", default="PRO", choices=["PRO", "AGENCY", "BETA"], help="License tier")
    args = parser.parse_args()

    key = generate_license_key(customer_name=args.customer, machine_id=args.machine, tier=args.tier)
    print(f"Customer   : {args.customer}")
    print(f"Tier       : {args.tier}")
    print(f"Machine ID : {args.machine} (local sample: {get_machine_fingerprint()})")
    print(f"License Key: {key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
