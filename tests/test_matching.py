import pytest

import db
from seed import DEMO_DATES
from matching import NEIGHBOURS, conflicts, rank_candidates, reschedule_message, to_minutes

MON = DEMO_DATES[0]


def names(evals):
    return [e["cleaner_name"] for e in evals]


def blocker_codes(ranking, name):
    e = next(e for e in ranking["excluded"] if e["cleaner_name"] == name)
    return {b["code"] for b in e["blockers"]}


def test_neighbours_are_symmetric():
    for area, near in NEIGHBOURS.items():
        for other in near:
            assert area in NEIGHBOURS[other], f"{other} should list {area}"


def test_travel_buffer_counts_as_conflict(conn):
    day = db.load_day(conn, MON)
    b1, b2 = day.visits["d1-b1"], day.visits["d1-b2"]  # 08:00-10:00 and 10:30
    assert not conflicts(b1, b2, buffer=30)
    assert conflicts(b1, b2, buffer=31)


def test_seed_has_no_double_visits(conn):
    day = db.load_day(conn, MON)
    for c in day.cleaners.values():
        own = sorted(day.assigned(c.id), key=lambda b: b.start_min)
        for a, b in zip(own, own[1:]):
            assert not conflicts(a, b), f"{c.name}: {a.id} and {b.id}"
        assert all(to_minutes(c.shift_start) <= b.start_min and b.end_min <= to_minutes(c.shift_end) for b in own)


def test_first_job_has_ranked_candidates_with_familiar_cleaner_first(conn):
    db.mark_sick(conn, "c1", MON)
    ranking = rank_candidates(db.load_day(conn, MON), "d1-b1")
    assert len(ranking["eligible"]) >= 2
    assert ranking["eligible"][0]["cleaner_name"] == "Mikko Lehtinen"
    assert "familiar" in {n["code"] for n in ranking["eligible"][0]["notes"]}


def test_second_job_has_exactly_one_candidate(conn):
    db.mark_sick(conn, "c1", MON)
    ranking = rank_candidates(db.load_day(conn, MON), "d1-b2")
    assert names(ranking["eligible"]) == ["Sara Nieminen"]
    assert "allergy" in blocker_codes(ranking, "Jussi Mäkelä")
    assert "sick" in blocker_codes(ranking, "Aino Virtanen")


def test_third_job_has_nobody_and_every_reason_is_reported(conn):
    db.mark_sick(conn, "c1", MON)
    ranking = rank_candidates(db.load_day(conn, MON), "d1-b3")
    assert ranking["eligible"] == []
    assert {"allergy", "time-conflict"} <= blocker_codes(ranking, "Mikko Lehtinen")
    assert {"allergy", "time-conflict"} <= blocker_codes(ranking, "Elias Heikkinen")
    assert "outside-shift" in blocker_codes(ranking, "Linnea Korhonen")
    assert "time-conflict" in blocker_codes(ranking, "Sara Nieminen")


def test_a_cleaners_other_visits_affect_their_ranking(conn):
    db.mark_sick(conn, "c1", MON)
    day = db.load_day(conn, MON)
    day.visits["d1-b2"].cleaner_id = "c3"  # give Sara Laaksonen too: she is now at her 7 h limit
    ranking = rank_candidates(day, "d1-b1")
    assert "Sara Nieminen" not in names(ranking["eligible"])
    assert {"time-conflict", "over-hours"} <= blocker_codes(ranking, "Sara Nieminen")


def test_reschedule_message_mentions_date_and_time(conn):
    day = db.load_day(conn, MON)
    msg = reschedule_message(day, day.visits["d1-b3"])
    assert "Rantanen" in msg and "7.12.2026" in msg and "14:00–16:00" in msg


def test_invalid_times_are_rejected():
    for bad in ("24:00", "12:60", "noon"):
        with pytest.raises(ValueError):
            to_minutes(bad)

