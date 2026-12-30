#!/usr/bin/env python3
"""
tools/audit_anonymize_ips.py — IP-Adressen im Audit-Protokoll kürzen, die älter
sind als die Einstellung audit_ip_anonymize_days (Vorgabe 30).

Im Container läuft das täglich über den Scheduler. Ohne Container als Cron:
    30 3 * * * python3 source/tools/audit_anonymize_ips.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from helpers.env_loader import load_env  # noqa: E402

load_env()

from helpers.audit import anonymize_old_ips  # noqa: E402
from helpers.auth_utils import _get_setting_int  # noqa: E402

if __name__ == "__main__":
    count = anonymize_old_ips(_get_setting_int("audit_ip_anonymize_days", 30))
    if count is None:
        sys.exit(1)
    print(f"{count} IP-Adressen gekürzt")
