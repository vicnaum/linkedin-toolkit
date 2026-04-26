#!/usr/bin/env python3
"""Smoke test for LinkedInClient.fetch_profile.

Reads cookies from env vars LINKEDIN_LI_AT / LINKEDIN_JSESSIONID and prints the
normalized profile dict for a small set of public identifiers.

Usage:
    LINKEDIN_LI_AT=... LINKEDIN_JSESSIONID='ajax:...' \\
        python3 linkedin-toolkit/scripts/test_fetch_profile.py [public_id ...]

Defaults to the canary set if no args are given. This script is intended to be
run interactively when you have valid cookies — it will gracefully exit if
they are missing so it can sit safely in version control.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Allow running directly without installing the package
sys.path.insert(0, str(Path(__file__).parent))

from linkedin_extract import LinkedInClient  # noqa: E402

DEFAULT_TARGETS = ["vicnaum", "noah-farrar-8132073a0", "prjb"]


def main() -> int:
    li_at = os.environ.get("LINKEDIN_LI_AT")
    jsessionid = os.environ.get("LINKEDIN_JSESSIONID")
    if not li_at or not jsessionid:
        print(
            "LINKEDIN_LI_AT / LINKEDIN_JSESSIONID env vars are required. "
            "Extract them from a logged-in browser session.",
            file=sys.stderr,
        )
        return 2

    targets = sys.argv[1:] or DEFAULT_TARGETS
    client = LinkedInClient(li_at=li_at, jsessionid=jsessionid)

    results = {}
    for pid in targets:
        print(f"\n--- {pid} ---", flush=True)
        prof = client.fetch_profile(pid)
        results[pid] = prof
        print(json.dumps(prof, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
