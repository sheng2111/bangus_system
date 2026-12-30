import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS mortality_events (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id        TEXT    NOT NULL,
    track_id      INTEGER NOT NULL,
    detected_at   TEXT    NOT NULL,   -- local time, ISO format
    hour          INTEGER NOT NULL,   -- 0-23, used for time-of-day trends
    frame_number  INTEGER,
    video_seconds REAL,
    x1 REAL, y1 REAL, x2 REAL, y2 REAL,
    source        TEXT,
    snapshot_path TEXT,
    UNIQUE (run_id, track_id)
);

CREATE INDEX IF NOT EXISTS idx_events_time
    ON mortality_events (detected_at);

-- ---------- Review workflow ----------
-- The original detection record is never edited. The columns below only
-- describe how a human reviewer judged the event, and review_audit keeps
-- the full history of every change.

-- ---------- System activity ----------
CREATE TABLE IF NOT EXISTS system_logs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    logged_at  TEXT NOT NULL,
    severity   TEXT NOT NULL,   -- info | warning | error | critical
    category   TEXT NOT NULL,   -- camera | detection | tracking | analysis
                                -- | database | notification | session | system
    message    TEXT NOT NULL,
    detail     TEXT
);

CREATE INDEX IF NOT EXISTS idx_logs_time ON system_logs (logged_at);
CREATE INDEX IF NOT EXISTS idx_logs_sev  ON system_logs (severity);

-- ---------- Cameras ----------
CREATE TABLE IF NOT EXISTS cameras (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    source     TEXT NOT NULL,
    location   TEXT,
    enabled    INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

-- ---------- Editable settings ----------
CREATE TABLE IF NOT EXISTS system_settings (
    key        TEXT PRIMARY KEY,
    value      TEXT,
    updated_at TEXT NOT NULL
);

-- ---------- Audit trail ----------
CREATE TABLE IF NOT EXISTS review_audit (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    INTEGER NOT NULL,
    action      TEXT NOT NULL,
    from_status TEXT,
    to_status   TEXT,
    note        TEXT,
    actor       TEXT,
    created_at  TEXT NOT NULL,
    FOREIGN KEY (event_id) REFERENCES mortality_events (id)
);

CREATE INDEX IF NOT EXISTS idx_audit_event ON review_audit (event_id);
"""

# Columns added after the first version of the schema. Existing rows keep
# their values; new rows get the default.
MIGRATIONS = [
    ("mortality_events", "classification", "suspected_mortality"),
    ("mortality_events", "review_status", "pending"),
    ("mortality_events", "review_note", None),
    ("mortality_events", "reviewed_by", None),
    ("mortality_events", "reviewed_at", None),
    ("mortality_events", "camera_name", None),
    ("mortality_events", "is_synthetic", "0"),
]

CLASSIFICATIONS = ("suspected_mortality", "confirmed_mortality", "false_positive")
REVIEW_STATUSES = ("pending", "confirmed", "dismissed")
SEVERITIES = ("info", "warning", "error", "critical")
LOG_CATEGORIES = (
    "camera", "detection", "tracking", "analysis",
    "database", "notification", "session", "system",
)


class Database:
    """Stores confirmed bangus mortality events in SQLite.

    All raw SQL lives in this module. Everything else in the project talks
    to the data through these functions.
    """

    def __init__(self, db_path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            conn.execute("PRAGMA journal_mode=WAL")  # lets the dashboard read while the detector writes
            conn.executescript(SCHEMA)
            self._migrate(conn)
            conn.commit()

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _migrate(self, conn):
        """Add the newer columns to databases created by an earlier version."""
        for table, column, default in MIGRATIONS:
            existing = {
                row["name"] for row in conn.execute(f"PRAGMA table_info({table})")
            }
            if column in existing:
                continue
            if default is None:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
            else:
                conn.execute(
                    f"ALTER TABLE {table} ADD COLUMN {column} TEXT NOT NULL DEFAULT '{default}'"
                )

        # Rows written by the demo seeder are synthetic research-data stand-ins
        # and must never be presented as real detection results.
        conn.execute(
            "UPDATE mortality_events SET is_synthetic = 1 "
            "WHERE is_synthetic = 0 AND (source = 'demo' OR run_id = 'run_demo')"
        )

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    @staticmethod
    def new_run_id():
        return datetime.now().strftime("run_%Y%m%d_%H%M%S")

    def add_event(self, event, run_id, source=None, detected_at=None,
                  snapshot_path=None, camera_name=None, classification=None,
                  review_status=None, is_synthetic=0):
        """Save one event from MortalityMonitor.update().

        Returns the new row id, or None if this fish was already saved
        in this run.
        """
        when = detected_at or datetime.now()
        x1, y1, x2, y2 = event["box"]

        with closing(self._connect()) as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO mortality_events
                (run_id, track_id, detected_at, hour, frame_number,
                 video_seconds, x1, y1, x2, y2, source, snapshot_path,
                 classification, review_status, camera_name, is_synthetic)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    event["track_id"],
                    when.isoformat(timespec="seconds"),
                    when.hour,
                    event.get("frame_number"),
                    event.get("video_seconds"),
                    x1, y1, x2, y2,
                    source,
                    snapshot_path,
                    classification or "suspected_mortality",
                    review_status or "pending",
                    camera_name,
                    1 if is_synthetic else 0,
                ),
            )
            conn.commit()
            return cur.lastrowid if cur.rowcount == 1 else None

    def _event_filters(self, since=None, until=None, classification=None,
                       review_status=None, camera=None, search=None,
                       include_synthetic=True):
        clauses = []
        params = []
        if since:
            clauses.append("detected_at >= ?")
            params.append(since)
        if until:
            clauses.append("detected_at < ?")
            params.append(until)
        if classification:
            clauses.append("classification = ?")
            params.append(classification)
        if review_status:
            clauses.append("review_status = ?")
            params.append(review_status)
        if camera:
            clauses.append("camera_name = ?")
            params.append(camera)
        if search:
            clauses.append(
                "(CAST(id AS TEXT) LIKE ? OR CAST(track_id AS TEXT) LIKE ? "
                "OR IFNULL(run_id, '') LIKE ? OR IFNULL(source, '') LIKE ?)"
            )
            like = f"%{search}%"
            params.extend([like, like, like, like])
        if not include_synthetic:
            clauses.append("is_synthetic = 0")
        return clauses, params

    def get_events(self, limit=100, since=None, until=None, classification=None,
                   review_status=None, camera=None, search=None, offset=0,
                   include_synthetic=True):
        """Newest first. `since` is an ISO string like '2026-11-02'."""
        query = "SELECT * FROM mortality_events"
        clauses, params = self._event_filters(
            since, until, classification, review_status, camera, search,
            include_synthetic,
        )
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY detected_at DESC, id DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with closing(self._connect()) as conn:
            return [dict(row) for row in conn.execute(query, params)]

    def count_events(self, since=None, until=None, classification=None,
                     review_status=None, camera=None, search=None,
                     include_synthetic=True):
        query = "SELECT COUNT(*) FROM mortality_events"
        clauses, params = self._event_filters(
            since, until, classification, review_status, camera, search,
            include_synthetic,
        )
        if clauses:
            query += " WHERE " + " AND ".join(clauses)

        with closing(self._connect()) as conn:
            return conn.execute(query, params).fetchone()[0]

    def get_event(self, event_id):
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM mortality_events WHERE id = ?", (event_id,)
            ).fetchone()
            return dict(row) if row else None

    def get_last_event(self):
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM mortality_events ORDER BY detected_at DESC, id DESC LIMIT 1"
            ).fetchone()
            return dict(row) if row else None

    def update_review(self, event_id, status, note=None, actor="operator"):
        """Set the review status of an event and keep an audit trail.

        The original detection values (track id, time, box, photo) are never
        touched. Returns the updated event, or None when the id is unknown
        or the status is not allowed.
        """
        if status not in REVIEW_STATUSES:
            raise ValueError(f"Unknown review status: {status}")

        classification = {
            "confirmed": "confirmed_mortality",
            "dismissed": "false_positive",
            "pending": "suspected_mortality",
        }[status]

        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM mortality_events WHERE id = ?", (event_id,)
            ).fetchone()
            if row is None:
                return None

            now = datetime.now().isoformat(timespec="seconds")
            conn.execute(
                """
                UPDATE mortality_events
                SET review_status = ?, classification = ?, review_note = ?,
                    reviewed_by = ?, reviewed_at = ?
                WHERE id = ?
                """,
                (status, classification, note, actor, now, event_id),
            )
            conn.execute(
                """
                INSERT INTO review_audit
                (event_id, action, from_status, to_status, note, actor, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    "set_review_status",
                    row["review_status"],
                    status,
                    note,
                    actor,
                    now,
                ),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM mortality_events WHERE id = ?", (event_id,)
            ).fetchone()
            return dict(updated)

    def get_audit(self, event_id=None, limit=200):
        query = "SELECT * FROM review_audit"
        params = []
        if event_id is not None:
            query += " WHERE event_id = ?"
            params.append(event_id)
        query += " ORDER BY created_at DESC, id DESC LIMIT ?"
        params.append(limit)

        with closing(self._connect()) as conn:
            return [dict(row) for row in conn.execute(query, params)]

    # ------------------------------------------------------------------
    # System logs
    # ------------------------------------------------------------------

    def add_log(self, message, severity="info", category="system", detail=None):
        if severity not in SEVERITIES:
            raise ValueError(f"Unknown severity: {severity}")
        if category not in LOG_CATEGORIES:
            raise ValueError(f"Unknown log category: {category}")

        with closing(self._connect()) as conn:
            cur = conn.execute(
                """
                INSERT INTO system_logs (logged_at, severity, category, message, detail)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    datetime.now().isoformat(timespec="seconds"),
                    severity,
                    category,
                    message,
                    detail,
                ),
            )
            conn.commit()
            return cur.lastrowid

    def get_logs(self, limit=200, severity=None, category=None, since=None,
                 until=None, search=None, offset=0):
        clauses = []
        params = []
        if severity:
            clauses.append("severity = ?")
            params.append(severity)
        if category:
            clauses.append("category = ?")
            params.append(category)
        if since:
            clauses.append("logged_at >= ?")
            params.append(since)
        if until:
            clauses.append("logged_at < ?")
            params.append(until)
        if search:
            clauses.append(
                "(message LIKE ? OR IFNULL(detail, '') LIKE ?)"
            )
            like = f"%{search}%"
            params.extend([like, like])
        if clauses:
            query = "SELECT * FROM system_logs WHERE " + " AND ".join(clauses)
        else:
            query = "SELECT * FROM system_logs"
        query += " ORDER BY logged_at DESC, id DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with closing(self._connect()) as conn:
            return [dict(row) for row in conn.execute(query, params)]

    def count_logs(self, severity=None, category=None, since=None, until=None,
                   search=None):
        clauses = []
        params = []
        if severity:
            clauses.append("severity = ?")
            params.append(severity)
        if category:
            clauses.append("category = ?")
            params.append(category)
        if since:
            clauses.append("logged_at >= ?")
            params.append(since)
        if until:
            clauses.append("logged_at < ?")
            params.append(until)
        if search:
            clauses.append("(message LIKE ? OR IFNULL(detail, '') LIKE ?)")
            like = f"%{search}%"
            params.extend([like, like])
        query = "SELECT COUNT(*) FROM system_logs"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)

        with closing(self._connect()) as conn:
            return conn.execute(query, params).fetchone()[0]

    # ------------------------------------------------------------------
    # Cameras and settings
    # ------------------------------------------------------------------

    def get_cameras(self, enabled_only=False):
        query = "SELECT * FROM cameras"
        if enabled_only:
            query += " WHERE enabled = 1"
        query += " ORDER BY name"

        with closing(self._connect()) as conn:
            return [dict(row) for row in conn.execute(query)]

    def get_camera(self, name):
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM cameras WHERE name = ?", (name,)
            ).fetchone()
            return dict(row) if row else None

    def upsert_camera(self, name, source, location="", enabled=True):
        now = datetime.now().isoformat(timespec="seconds")
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO cameras (name, source, location, enabled, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    source = excluded.source,
                    location = excluded.location,
                    enabled = excluded.enabled
                """,
                (name, source, location, 1 if enabled else 0, now),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM cameras WHERE name = ?", (name,)
            ).fetchone()
            return dict(row)

    def delete_camera(self, name):
        with closing(self._connect()) as conn:
            cur = conn.execute("DELETE FROM cameras WHERE name = ?", (name,))
            conn.commit()
            return cur.rowcount > 0

    def get_settings(self):
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT key, value FROM system_settings")
            return {row["key"]: row["value"] for row in rows}

    def set_settings(self, values):
        """Store a {key: value} mapping. Values are stored as text."""
        now = datetime.now().isoformat(timespec="seconds")
        with closing(self._connect()) as conn:
            for key, value in values.items():
                if value is None:
                    continue
                if not isinstance(value, str):
                    value = str(value)
                conn.execute(
                    """
                    INSERT INTO system_settings (key, value, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value = excluded.value,
                        updated_at = excluded.updated_at
                    """,
                    (key, value, now),
                )
            conn.commit()
        return self.get_settings()

    def delete_setting(self, key):
        with closing(self._connect()) as conn:
            conn.execute("DELETE FROM system_settings WHERE key = ?", (key,))
            conn.commit()
