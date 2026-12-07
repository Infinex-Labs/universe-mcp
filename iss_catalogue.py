"""A single educational ISS catalogue summary, with durable request pacing."""
import csv
from datetime import datetime, timezone
import io
import re
import sqlite3
import time
from contextlib import closing

from core import DATA_DIR, UpstreamError, http_bytes

URL = "https://celestrak.org/NORAD/elements/gp.php"
DOC = "https://celestrak.org/NORAD/documentation/gp-data-formats.php"
POLICY = "https://celestrak.org/usage-policy.php"
MIN_INTERVAL = 7200
_FIELDS = {"OBJECT_NAME", "NORAD_CAT_ID", "EPOCH"}


def _decode(raw):
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
        columns = reader.fieldnames or []
        row = next(reader)
        if (not _FIELDS.issubset(columns) or len(columns) != len(set(columns))
                or None in row or any(row.get(k) is None for k in _FIELDS)
                or next(reader, None) is not None
                or row.get("NORAD_CAT_ID") != "25544"
                or row.get("OBJECT_NAME") not in {"ISS", "ISS (ZARYA)"}):
            raise ValueError
        epoch = row["EPOCH"]
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?", epoch):
            raise ValueError
        return datetime.fromisoformat(epoch).replace(tzinfo=timezone.utc).isoformat()
    except (StopIteration, ValueError, csv.Error):
        raise UpstreamError("unexpected_response", 200) from None


def catalogue_epoch():
    """Use a fixed upstream and cache only its UTC epoch, never the payload."""
    try:
        DATA_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(DATA_DIR / "celestrak-iss.sqlite3", timeout=2)) as con:
            with con:
                con.execute("CREATE TABLE IF NOT EXISTS iss (id INTEGER PRIMARY KEY, attempted REAL, epoch TEXT, failed INTEGER, http_status INTEGER)")
                # Serializes separate clients sharing this installation. A crash also leaves a lease.
                con.execute("BEGIN IMMEDIATE")
                last = con.execute("SELECT attempted, epoch, failed, http_status FROM iss WHERE id = 1").fetchone()
                now = time.time()
                if last:
                    attempted, epoch, failed, http_status = last
                    if failed:
                        raise UpstreamError("provider_review_required", http_status)
                    if now - attempted < MIN_INTERVAL:
                        if epoch:
                            return epoch, True
                        raise UpstreamError("provider_refresh_pending")
                con.execute("INSERT OR REPLACE INTO iss VALUES (1, ?, NULL, 0, NULL)", (now,))
            try:
                raw = http_bytes(URL, params={"CATNR": "25544", "FORMAT": "CSV"},
                                 headers={"Accept": "text/csv"}, cap=8192)
                epoch = _decode(raw)
            except UpstreamError as err:
                with con:
                    con.execute("UPDATE iss SET failed=1, http_status=? WHERE id=1 AND attempted=?",
                                (err.http_status, now))
                raise UpstreamError("provider_review_required", err.http_status) from None
            with con:
                con.execute("UPDATE iss SET epoch=? WHERE id=1 AND attempted=?", (epoch, now))
            return epoch, False
    except (OSError, sqlite3.Error):
        raise UpstreamError("provider_state_unavailable") from None
