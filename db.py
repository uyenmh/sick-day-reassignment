"""SQLite storage: schema, seeding, loading a Day and the state-changing actions."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

import seed
from matching import Visit, Cleaner, Customer, Day, fmt_date, rank_candidates, reschedule_message

MAX_SICK_DAYS = 30
# Bump when SCHEMA changes: an existing database with another version is rebuilt.
SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS cleaners (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, home_area TEXT NOT NULL,
    shift_start TEXT NOT NULL, shift_end TEXT NOT NULL, max_hours REAL NOT NULL,
    allergies TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sick_periods (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cleaner_id TEXT NOT NULL REFERENCES cleaners(id),
    start_date TEXT NOT NULL,  -- ISO dates, both inclusive
    end_date TEXT NOT NULL,
    CHECK (start_date <= end_date)
);
CREATE TABLE IF NOT EXISTS customers (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, area TEXT NOT NULL,
    pets TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS customer_history (
    customer_id TEXT NOT NULL REFERENCES customers(id),
    cleaner_id TEXT NOT NULL REFERENCES cleaners(id),
    PRIMARY KEY (customer_id, cleaner_id)
);
CREATE TABLE IF NOT EXISTS visits (
    id TEXT PRIMARY KEY,
    date TEXT NOT NULL,
    customer_id TEXT NOT NULL REFERENCES customers(id),
    cleaner_id TEXT REFERENCES cleaners(id),
    original_cleaner_id TEXT NOT NULL REFERENCES cleaners(id),
    start TEXT NOT NULL, duration_min INTEGER NOT NULL, service TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        -- unassigned: released, waiting for the dispatcher to offer it
        CHECK (status IN ('scheduled', 'unassigned', 'offered', 'reschedule-sent'))
);
-- Shift offers the dispatcher sent to cleaners for a visit without a cleaner. Cleaners answer in
-- their own app, which is outside this dispatcher prototype; here an offer is pending until it is
-- withdrawn.
CREATE TABLE IF NOT EXISTS offers (
    visit_id TEXT NOT NULL REFERENCES visits(id),
    cleaner_id TEXT NOT NULL REFERENCES cleaners(id),
    status TEXT NOT NULL CHECK (status IN ('pending', 'withdrawn')),
    sent_at TEXT NOT NULL,
    PRIMARY KEY (visit_id, cleaner_id)
);
-- Notices the system sent to customers automatically. In this demo nothing is actually sent.
CREATE TABLE IF NOT EXISTS notices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visit_id TEXT NOT NULL REFERENCES visits(id),
    sent_at TEXT NOT NULL, text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, text TEXT NOT NULL
);
"""

class ActionError(Exception):
    """A request that conflicts with the current state (shown to the user as-is)."""


class InputError(Exception):
    """A request with invalid input (shown to the user as-is)."""


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _split(value: str) -> set[str]:
    return {v for v in value.split(",") if v}


def _now() -> str:
    return datetime.now().strftime("%H:%M:%S")


def log(conn: sqlite3.Connection, text: str) -> None:
    conn.execute("INSERT INTO events (at, text) VALUES (?, ?)", (_now(), text))


def reset(conn: sqlite3.Connection) -> None:
    """Drop everything and load the fictional demo week.

    Drops every table that exists, not just today's: a database from an older version may have
    tables with other names. Foreign-key checks are off meanwhile, so the drop order doesn't
    matter (SQLite only allows switching them outside a transaction)."""
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        with conn:
            tables = [name for (name,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
            for table in tables:
                conn.execute(f'DROP TABLE "{table}"')
            _create_and_seed(conn)
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _create_and_seed(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.executemany("INSERT INTO cleaners (id, name, home_area, shift_start, shift_end, max_hours, allergies) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?)", seed.CLEANERS)
    for cid, name, area, pets, previous, notes in seed.CUSTOMERS:
        conn.execute("INSERT INTO customers VALUES (?, ?, ?, ?, ?)", (cid, name, area, pets, notes))
        conn.executemany("INSERT INTO customer_history VALUES (?, ?)", [(cid, c) for c in _split(previous)])
    for i, day in enumerate(seed.DEMO_DATES, start=1):
        conn.executemany(
            "INSERT INTO visits (id, date, customer_id, cleaner_id, original_cleaner_id, start, duration_min, service) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(f"d{i}-{bid}", day, cu, cl, cl, start, dur, svc) for bid, cu, cl, start, dur, svc in seed.VISITS],
        )
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    log(conn, "Demoviikko ladattu")


def ensure_seeded(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version != SCHEMA_VERSION:  # no database yet (0), or one from another version of the demo
        reset(conn)


def sick_period(conn: sqlite3.Connection, cleaner_id: str, start: str, end: str | None = None) -> tuple[str, str] | None:
    """The (start, end) of a sick period that overlaps start..end (or covers the single date `start`), if any."""
    r = conn.execute("SELECT start_date, end_date FROM sick_periods "
                     "WHERE cleaner_id = ? AND start_date <= ? AND end_date >= ?",
                     (cleaner_id, end or start, start)).fetchone()
    return (r["start_date"], r["end_date"]) if r else None


def load_day(conn: sqlite3.Connection, on: str) -> Day:
    if on not in seed.DEMO_DATES:
        raise KeyError(on)
    cleaners = {
        r["id"]: Cleaner(r["id"], r["name"], r["home_area"], r["shift_start"], r["shift_end"],
                         r["max_hours"], _split(r["allergies"]))
        for r in conn.execute("SELECT * FROM cleaners")
    }
    customers = {
        r["id"]: Customer(r["id"], r["name"], r["area"], _split(r["pets"]), set(), r["notes"])
        for r in conn.execute("SELECT * FROM customers")
    }
    for r in conn.execute("SELECT * FROM customer_history"):
        customers[r["customer_id"]].previous_cleaner_ids.add(r["cleaner_id"])
    visits = {
        r["id"]: Visit(r["id"], r["customer_id"], r["cleaner_id"], r["original_cleaner_id"],
                         r["start"], r["duration_min"], r["service"], r["status"])
        for r in conn.execute("SELECT * FROM visits WHERE date = ? ORDER BY start", (on,))
    }
    sick = {r["cleaner_id"] for r in conn.execute(
        "SELECT cleaner_id FROM sick_periods WHERE start_date <= ? AND end_date >= ?", (on, on))}
    return Day(on, cleaners, customers, visits, sick)


def day_of_visit(conn: sqlite3.Connection, visit_id: str) -> tuple[Day, Visit]:
    r = conn.execute("SELECT date FROM visits WHERE id = ?", (visit_id,)).fetchone()
    if r is None:
        raise KeyError(visit_id)
    day = load_day(conn, r["date"])
    return day, day.visits[visit_id]


def open_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """Number of visits without a cleaner (not yet offered, or offered and waiting), per demo date."""
    counts = dict(conn.execute("SELECT date, COUNT(*) FROM visits "
                               "WHERE status IN ('unassigned', 'offered') GROUP BY date"))
    return {d: counts.get(d, 0) for d in seed.DEMO_DATES}


def _parse_days(days) -> int:
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= MAX_SICK_DAYS:
        raise InputError(f"Sairausjakson pituuden pitää olla 1–{MAX_SICK_DAYS} päivää")
    return days


def _parse_date(value) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise InputError(f"Virheellinen päivämäärä: {value!r}") from None


def _visit_label(day: Day, visit: Visit) -> str:
    """Short description of a visit for the event log."""
    return f"{fmt_date(day.date)} {day.customers[visit.customer_id].name} klo {visit.start}"


def _pending(conn: sqlite3.Connection, visit_id: str) -> set[str]:
    """Cleaners with a pending offer for the visit."""
    return {cid for (cid,) in conn.execute(
        "SELECT cleaner_id FROM offers WHERE visit_id = ? AND status = 'pending'", (visit_id,))}


def reconcile(conn: sqlite3.Connection, on: str) -> int:
    """Bring visits without a cleaner in line with the schedule of date `on`. Runs inside the
    caller's transaction after every sick report and withdrawn offer. Offers are never sent
    automatically; for each such visit this:
      - withdraws pending offers from cleaners who can no longer take it (they fell sick),
      - sets the status: 'offered' while an offer is pending, otherwise 'unassigned' if
        someone could still take it (the dispatcher decides whom to offer it to),
      - and if nobody can take it at all, sends the customer a reschedule notice.
    Returns how many customers were notified."""
    day = load_day(conn, on)
    notified = 0
    for v in day.visits.values():
        if v.cleaner_id is not None or v.status == "reschedule-sent":
            continue
        eligible = {e["cleaner_id"] for e in rank_candidates(day, v.id)["eligible"]}
        pending = _pending(conn, v.id)

        for cid in sorted(pending):
            if cid not in eligible:
                conn.execute("UPDATE offers SET status = 'withdrawn' WHERE visit_id = ? AND cleaner_id = ?", (v.id, cid))
                log(conn, f"{_visit_label(day, v)}: tarjous {day.cleaners[cid].name} peruttu – ei enää käytettävissä")
        still_pending = [cid for cid in pending if cid in eligible]

        if still_pending:
            conn.execute("UPDATE visits SET status = 'offered' WHERE id = ?", (v.id,))
        elif eligible:
            conn.execute("UPDATE visits SET status = 'unassigned' WHERE id = ?", (v.id,))
        else:
            conn.execute("UPDATE visits SET status = 'reschedule-sent' WHERE id = ?", (v.id,))
            conn.execute("INSERT INTO notices (visit_id, sent_at, text) VALUES (?, ?, ?)",
                         (v.id, _now(), reschedule_message(day, v)))
            log(conn, f"{_visit_label(day, v)}: ei tuuraajaa – uudelleenajoitusilmoitus lähetetty asiakkaalle automaattisesti")
            notified += 1
    return notified


def offer(conn: sqlite3.Connection, visit_id: str, cleaner_ids) -> None:
    """The dispatcher offers a visit without a cleaner to one or more cleaners at once.
    Every cleaner is checked against the rules: the client is not trusted."""
    if not isinstance(cleaner_ids, list) or not cleaner_ids or not all(isinstance(c, str) for c in cleaner_ids):
        raise InputError("Valitse vähintään yksi siivooja")
    day, visit = day_of_visit(conn, visit_id)
    for cid in cleaner_ids:
        if cid not in day.cleaners:
            raise KeyError(cid)
    if visit.status not in ("unassigned", "offered"):
        raise ActionError("Vuoroa voi tarjota vain käynnille, jolla ei ole tekijää")

    ranking = rank_candidates(day, visit_id)
    blocked = [e for e in ranking["excluded"] if e["cleaner_id"] in cleaner_ids]
    if blocked:
        raise ActionError("Ei voi tarjota: " + "; ".join(
            f"{e['cleaner_name']} ({', '.join(r['text'] for r in e['blockers'])})" for e in blocked))
    already = _pending(conn, visit_id)
    if already & set(cleaner_ids):
        raise ActionError("Vuoro on jo tarjottu: " + ", ".join(day.cleaners[c].name for c in sorted(already & set(cleaner_ids))))

    new = list(dict.fromkeys(cleaner_ids))  # drop duplicates, keep order
    with conn:
        for cid in new:
            # A cleaner whose earlier offer was withdrawn can be offered the visit again.
            conn.execute("INSERT INTO offers (visit_id, cleaner_id, status, sent_at) VALUES (?, ?, 'pending', ?) "
                         "ON CONFLICT (visit_id, cleaner_id) DO UPDATE SET status = 'pending', sent_at = excluded.sent_at",
                         (visit_id, cid, _now()))
        conn.execute("UPDATE visits SET status = 'offered' WHERE id = ?", (visit_id,))
        log(conn, f"{_visit_label(day, visit)}: vuoro tarjottu – " + ", ".join(day.cleaners[c].name for c in new))


def withdraw_offer(conn: sqlite3.Connection, visit_id: str, cleaner_id: str) -> None:
    """The dispatcher withdraws a pending offer (e.g. sent by mistake). If it was the last one,
    the visit goes back to 'unassigned' and can be offered again."""
    day, visit = day_of_visit(conn, visit_id)
    if cleaner_id not in day.cleaners:
        raise KeyError(cleaner_id)
    if cleaner_id not in _pending(conn, visit_id):
        raise ActionError(f"{day.cleaners[cleaner_id].name}: ei avointa tarjousta tälle vuorolle")
    with conn:
        conn.execute("UPDATE offers SET status = 'withdrawn' WHERE visit_id = ? AND cleaner_id = ?",
                     (visit_id, cleaner_id))
        log(conn, f"{_visit_label(day, visit)}: tarjous {day.cleaners[cleaner_id].name} peruttu")
        reconcile(conn, day.date)  # sets 'offered' or 'unassigned'


def mark_sick(conn: sqlite3.Connection, cleaner_id: str, start_date: str, days: int = 1) -> dict:
    """Record a sick period (calendar days, start inclusive) and release the cleaner's visits in it.

    This cannot be undone: a cleaner who has reported sick does not return to work before the
    period ends. Released visits wait for the dispatcher to offer them; visits nobody can take
    get a reschedule notice automatically. Returns counts of released visits and notified customers."""
    name = conn.execute("SELECT name FROM cleaners WHERE id = ?", (cleaner_id,)).fetchone()
    if name is None:
        raise KeyError(cleaner_id)
    name = name[0]
    days = _parse_days(days)
    start = _parse_date(start_date)
    end = start + timedelta(days=days - 1)
    start_iso, end_iso = start.isoformat(), end.isoformat()

    overlap = sick_period(conn, cleaner_id, start_iso, end_iso)
    if overlap:
        raise ActionError(f"{name} on jo kirjattu sairaaksi ajalle {fmt_date(overlap[0])}–{fmt_date(overlap[1])}")
    with conn:
        conn.execute("INSERT INTO sick_periods (cleaner_id, start_date, end_date) VALUES (?, ?, ?)",
                     (cleaner_id, start_iso, end_iso))
        released = conn.execute(
            "UPDATE visits SET cleaner_id = NULL, status = 'unassigned' "
            "WHERE cleaner_id = ? AND date BETWEEN ? AND ?",
            (cleaner_id, start_iso, end_iso),
        ).rowcount
        period = fmt_date(start_iso) if days == 1 else f"{fmt_date(start_iso)}–{fmt_date(end_iso)}"
        log(conn, f"{name} kirjattu sairaaksi {period} ({days} pv) – {released} käyntiä ilman tekijää")
        notified = sum(reconcile(conn, d) for d in seed.DEMO_DATES if start_iso <= d <= end_iso)
    return {"released": released, "notified": notified}


def list_offers(conn: sqlite3.Connection, visit_id: str) -> dict[str, dict]:
    """Offers for a visit, by cleaner id."""
    return {r["cleaner_id"]: {"status": r["status"], "sent_at": r["sent_at"]}
            for r in conn.execute("SELECT cleaner_id, status, sent_at FROM offers WHERE visit_id = ?", (visit_id,))}


def get_notice(conn: sqlite3.Connection, visit_id: str) -> dict | None:
    r = conn.execute("SELECT sent_at, text FROM notices WHERE visit_id = ? ORDER BY id DESC LIMIT 1",
                     (visit_id,)).fetchone()
    return dict(r) if r else None


def events(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT at, text FROM events ORDER BY id DESC LIMIT 50")]
