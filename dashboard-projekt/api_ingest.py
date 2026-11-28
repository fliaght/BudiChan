import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from db import get_conn, init_db, get_last_id, set_last_id

BERLIN_TZ = ZoneInfo("Europe/Berlin")
API_BASE_URL = os.getenv(
    "API_BASE_URL", "https://42hack-ttn.yiluo-stratergy.com/api/v1"
).rstrip("/")
API_KEY = os.getenv("API_KEY", "").strip()
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL_SECONDS", "30"))


def build_headers() -> dict[str, str]:
    headers = {"Accept": "application/json"}
    if API_KEY:
        headers["X-API-Key"] = API_KEY
    return headers


def save_rows(rows: list[dict]) -> int:
    if not rows:
        return 0
    inserted = 0
    with get_conn() as conn:
        for row in rows:
            if not isinstance(row, dict):
                continue
            val = row.get("value")
            num_val = float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else None
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO api_readings (
                    id, device_id, metric, ts, value, value_text, unit, ingested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row.get("id"),
                    str(row.get("device_id", "")),
                    str(row.get("metric", "")),
                    str(row.get("ts", "")),
                    num_val,
                    row.get("value_text"),
                    str(row.get("unit") or ""),
                    row.get("ingested_at"),
                ),
            )
            if cur.rowcount and cur.rowcount > 0:
                inserted += 1
        conn.commit()
    return inserted


def sync_once() -> int:
    cursor = get_last_id()
    total_added = 0

    while True:
        resp = requests.get(
            f"{API_BASE_URL}/readings",
            headers=build_headers(),
            params={"after_id": cursor, "limit": 5000},
            timeout=25,
        )
        resp.raise_for_status()
        body = resp.json()

        rows = body.get("data") or []
        total_added += save_rows(rows)

        meta = body.get("meta") or {}
        if rows and isinstance(rows[-1], dict) and rows[-1].get("id") is not None:
            cursor = int(rows[-1]["id"])
            set_last_id(cursor)
        elif meta.get("next_after_id") is not None:
            cursor = int(meta["next_after_id"])
            set_last_id(cursor)

        if not meta.get("has_more"):
            break

    return total_added


def main() -> None:
    init_db()
    print(f"Polling {API_BASE_URL}/readings every {POLL_INTERVAL}s ...")
    while True:
        now_txt = datetime.now(BERLIN_TZ).strftime("%Y-%m-%d %H:%M:%S")
        try:
            added = sync_once()
            print(f"[{now_txt}] Synced {added} new reading(s) (cursor id={get_last_id()}).")
        except Exception as exc:
            print(f"[{now_txt}] Sync error: {exc}")
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
