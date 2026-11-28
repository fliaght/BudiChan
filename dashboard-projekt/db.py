import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "telemetry.db"

# Fallback map coordinates for Kaiserslautern demo/presentation display
DEVICE_LOCATIONS = {
    "track2:4": {
        "name": "Kit 4 (Track2 Gateway, Kaiserslautern)",
        "lat": 49.4440,
        "lon": 7.7687,
    },
    "1": {
        "name": "Stiftsplatz, Kaiserslautern",
        "lat": 49.4447,
        "lon": 7.7690,
    },
    "2": {
        "name": "Mainzer Tor, Kaiserslautern",
        "lat": 49.4401,
        "lon": 7.7560,
    },
    "3": {
        "name": "University Campus, Kaiserslautern",
        "lat": 49.4254,
        "lon": 7.7536,
    },
}


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS api_readings (
                id INTEGER PRIMARY KEY,
                device_id TEXT NOT NULL,
                metric TEXT NOT NULL,
                ts TEXT NOT NULL,
                value REAL,
                value_text TEXT,
                unit TEXT,
                ingested_at TEXT,
                UNIQUE(device_id, metric, ts)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sync_state (
                key TEXT PRIMARY KEY,
                last_id INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            "INSERT OR IGNORE INTO sync_state (key, last_id) VALUES ('readings', 0);"
        )
        conn.commit()


def get_last_id() -> int:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT last_id FROM sync_state WHERE key = 'readings'"
        ).fetchone()
        return int(row["last_id"]) if row else 0


def set_last_id(last_id: int) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE sync_state SET last_id = ? WHERE key = 'readings'",
            (last_id,),
        )
        conn.commit()