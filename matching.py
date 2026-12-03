"""Ranking replacement cleaners for a visit. Pure logic, no database.

Hard rules exclude a cleaner (every failing rule is reported, not just the first):
    sick, outside shift, time conflict incl. travel buffer, pet allergy, daily hour limit.
Soft rules only affect the score, and each one is explained to the user:
    familiar to the customer (+3), travel from previous location (+2 same area, +1 nearby),
    spare hours left after the job (+0.25 per hour).
"""
from __future__ import annotations

from dataclasses import dataclass, field

TRAVEL_BUFFER_MIN = 30
SCORE_FAMILIAR = 3
SCORE_SAME_AREA = 2
SCORE_NEARBY = 1
SCORE_PER_SPARE_HOUR = 0.25

PET_FI = {"cat": "kissa", "dog": "koira"}

# Areas that count as "nearby" for travel. Kept symmetric (checked in tests).
NEIGHBOURS: dict[str, set[str]] = {
    "Kallio": {"Sörnäinen", "Pasila", "Kamppi"},
    "Sörnäinen": {"Kallio", "Herttoniemi"},
    "Töölö": {"Kamppi", "Pasila", "Munkkiniemi"},
    "Kamppi": {"Töölö", "Kallio"},
    "Pasila": {"Kallio", "Töölö"},
    "Munkkiniemi": {"Töölö", "Pitäjänmäki"},
    "Pitäjänmäki": {"Munkkiniemi"},
    "Herttoniemi": {"Sörnäinen"},
}


def to_minutes(hhmm: str) -> int:
    hours, minutes = hhmm.split(":")
    h, m = int(hours), int(minutes)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(f"Invalid time: {hhmm!r}")
    return h * 60 + m


def fmt_minutes(total: int) -> str:
    return f"{total // 60:02d}:{total % 60:02d}"


def fmt_date(iso: str, with_year: bool = False) -> str:
    """"2026-12-07" -> "7.12." (or "7.12.2026")."""
    y, m, d = (int(x) for x in iso.split("-"))
    return f"{d}.{m}.{y}" if with_year else f"{d}.{m}."


def fmt_hours(minutes: int) -> str:
    h = minutes / 60
    return f"{int(h)} h" if h.is_integer() else f"{h:.1f} h".replace(".", ",")


@dataclass
class Cleaner:
    id: str
    name: str
    home_area: str
    shift_start: str
    shift_end: str
    max_hours: float
    allergies: set[str] = field(default_factory=set)


@dataclass
class Customer:
    id: str
    name: str
    area: str
    pets: set[str] = field(default_factory=set)
    previous_cleaner_ids: set[str] = field(default_factory=set)
    notes: str = ""


@dataclass
class Visit:
    id: str
    customer_id: str
    cleaner_id: str | None
    original_cleaner_id: str
    start: str
    duration_min: int
    service: str
    status: str = "scheduled"

    @property
    def start_min(self) -> int:
        return to_minutes(self.start)

    @property
    def end_min(self) -> int:
        return self.start_min + self.duration_min


@dataclass
class Day:
    date: str
    cleaners: dict[str, Cleaner]
    customers: dict[str, Customer]
    visits: dict[str, Visit]
    sick: set[str] = field(default_factory=set)

    def assigned(self, cleaner_id: str, except_visit: str | None = None) -> list[Visit]:
        return [
            v for v in self.visits.values()
            if v.cleaner_id == cleaner_id and v.id != except_visit
        ]


def conflicts(a: Visit, b: Visit, buffer: int = TRAVEL_BUFFER_MIN) -> bool:
    """True if the visits overlap or are closer than `buffer` minutes apart."""
    return a.start_min < b.end_min + buffer and b.start_min < a.end_min + buffer


def _reason(code: str, tone: str, text: str) -> dict:
    return {"code": code, "tone": tone, "text": text}


def _previous_area(day: Day, cleaner: Cleaner, own: list[Visit], start_min: int) -> str:
    """Where the cleaner comes from: the area of their previous job that day, or home."""
    before = sorted((v for v in own if v.end_min <= start_min), key=lambda v: v.start_min)
    return day.customers[before[-1].customer_id].area if before else cleaner.home_area


def evaluate(day: Day, visit: Visit, cleaner: Cleaner) -> dict:
    customer = day.customers[visit.customer_id]
    own = day.assigned(cleaner.id, except_visit=visit.id)
    blockers: list[dict] = []
    notes: list[dict] = []

    # --- Hard rules ---
    if cleaner.id in day.sick:
        blockers.append(_reason("sick", "bad", "Sairaana"))

    if visit.start_min < to_minutes(cleaner.shift_start) or visit.end_min > to_minutes(cleaner.shift_end):
        blockers.append(_reason("outside-shift", "bad", f"Työvuoro {cleaner.shift_start}–{cleaner.shift_end}"))

    for other in sorted(own, key=lambda v: v.start_min):
        if conflicts(visit, other):
            name = day.customers[other.customer_id].name
            blockers.append(_reason(
                "time-conflict", "bad",
                f"Päällekkäin (sis. {TRAVEL_BUFFER_MIN} min siirtymä): {other.start}–{fmt_minutes(other.end_min)} {name}",
            ))

    allergens = sorted(customer.pets & cleaner.allergies)
    if allergens:
        blockers.append(_reason("allergy", "bad", "Allergia: " + ", ".join(PET_FI.get(p, p) for p in allergens)))

    load_after = sum(v.duration_min for v in own) + visit.duration_min
    max_min = int(cleaner.max_hours * 60)
    if load_after > max_min:
        blockers.append(_reason("over-hours", "bad", f"Ylittäisi tuntikaton ({fmt_hours(load_after)} / {fmt_hours(max_min)})"))

    # --- Soft rules ---
    score = 0.0
    if cleaner.id in customer.previous_cleaner_ids:
        score += SCORE_FAMILIAR
        notes.append(_reason("familiar", "good", "Tuttu asiakkaalle"))
    else:
        notes.append(_reason("unfamiliar", "bad", "Ei käynyt asiakkaalla aiemmin"))

    origin = _previous_area(day, cleaner, own, visit.start_min)
    if origin == customer.area:
        score += SCORE_SAME_AREA
        notes.append(_reason("same-area", "good", f"Sama alue ({origin})"))
    elif customer.area in NEIGHBOURS.get(origin, set()):
        score += SCORE_NEARBY
        notes.append(_reason("nearby", "good", f"Lähialueelta ({origin} → {customer.area})"))
    else:
        notes.append(_reason("far", "bad", f"Pitkä siirtymä ({origin} → {customer.area})"))

    spare = max(0, max_min - load_after)
    score += spare / 60 * SCORE_PER_SPARE_HOUR
    if spare == 0:
        notes.append(_reason("at-limit", "bad", f"Täyttää päivän tuntikaton ({fmt_hours(load_after)})"))
    else:
        notes.append(_reason("workload", "good", f"Kuormitus {fmt_hours(load_after)} / {fmt_hours(max_min)}"))

    return {
        "cleaner_id": cleaner.id,
        "cleaner_name": cleaner.name,
        "eligible": not blockers,
        "score": round(score, 2),
        "blockers": blockers,
        "notes": notes,
    }


def rank_candidates(day: Day, visit_id: str) -> dict:
    """Evaluate every other cleaner: eligible ones best first, then the excluded ones by name."""
    visit = day.visits[visit_id]
    evaluations = [
        evaluate(day, visit, c)
        for c in day.cleaners.values()
        if c.id != visit.cleaner_id
    ]
    eligible = sorted((e for e in evaluations if e["eligible"]), key=lambda e: (-e["score"], e["cleaner_name"]))
    excluded = sorted((e for e in evaluations if not e["eligible"]), key=lambda e: e["cleaner_name"])
    return {"eligible": eligible, "excluded": excluded}


def reschedule_message(day: Day, visit: Visit) -> str:
    """Ready-to-send message for a customer whose visit could not be covered."""
    customer = day.customers[visit.customer_id]
    return (
        f"Hei {customer.name},\n\n"
        f"valitettavasti siivoojamme on sairastunut, emmekä löytäneet hänelle tuuraajaa "
        f"käynnillenne {fmt_date(day.date, with_year=True)} klo {visit.start}–{fmt_minutes(visit.end_min)}.\n\n"
        "Pahoittelemme tilannetta. Vastaathan tähän viestiin, niin sovitaan teille sopiva uusi aika.\n\n"
        "Ystävällisin terveisin,\nSiivouspalvelu (demo)"
    )

