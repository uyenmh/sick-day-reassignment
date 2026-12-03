MON, TUE, WED, THU, FRI = "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"


# --- helpers ---

def day(client, date=MON):
    return client.get(f"/api/day?date={date}").get_json()


def visit(client, visit_id, date=MON):
    return next(b for b in day(client, date)["visits"] if b["id"] == visit_id)


def status(client, visit_id, date=MON):
    return visit(client, visit_id, date)["status"]


def offers(client, visit_id):
    """{cleaner_id: offer status} for a visit."""
    data = client.get(f"/api/visits/{visit_id}").get_json()
    return {o["cleaner_id"]: o["status"] for o in data["offers"]}


def offer(client, visit_id, *cleaner_ids):
    return client.post(f"/api/visits/{visit_id}/offers", json={"cleaner_ids": list(cleaner_ids)})


def withdraw(client, visit_id, cleaner_id):
    return client.post(f"/api/visits/{visit_id}/offers/{cleaner_id}/withdraw")


def sick(client, cleaner_id, **body):
    return client.post(f"/api/cleaners/{cleaner_id}/sick", json=body or None)


def open_by_date(client):
    return {d["date"]: d["open"] for d in day(client)["dates"]}


def cleaner(day_state, cleaner_id):
    return next(c for c in day_state["cleaners"] if c["id"] == cleaner_id)


# --- the main flow: sick report -> the dispatcher offers the shift, or a notice goes out ---

def test_full_sick_day_workflow(client):
    assert all(b["status"] == "scheduled" for b in day(client)["visits"])

    # Aino's three visits are released. Nothing is offered automatically; nobody can take b3,
    # so that customer is notified right away.
    assert sick(client, "c1").get_json() == {"released": 3, "notified": 1}
    assert status(client, "d1-b1") == "unassigned" and offers(client, "d1-b1") == {}
    assert status(client, "d1-b2") == "unassigned" and offers(client, "d1-b2") == {}
    assert status(client, "d1-b3") == "reschedule-sent"

    # The dispatcher offers Koivisto to both eligible cleaners at once.
    assert offer(client, "d1-b1", "c2", "c5").status_code == 200
    assert status(client, "d1-b1") == "offered"
    assert offers(client, "d1-b1") == {"c2": "pending", "c5": "pending"}

    log = " / ".join(e["text"] for e in day(client)["events"])
    assert "Perhe Koivisto klo 08:00: vuoro tarjottu – Mikko Lehtinen, Linnea Korhonen" in log


def test_dispatcher_can_offer_to_more_cleaners_later(client):
    sick(client, "c1")
    offer(client, "d1-b1", "c2")
    assert offers(client, "d1-b1") == {"c2": "pending"}
    assert offer(client, "d1-b1", "c5").status_code == 200
    assert offers(client, "d1-b1") == {"c2": "pending", "c5": "pending"}


def test_notice_is_sent_only_when_nobody_can_take_the_visit(client):
    sick(client, "c1")
    for open_visit in ("d1-b1", "d1-b2"):
        assert client.get(f"/api/visits/{open_visit}").get_json()["notice"] is None
    notice = client.get("/api/visits/d1-b3").get_json()["notice"]
    assert "Rantanen" in notice["text"] and notice["sent_at"]
    assert any("uudelleenajoitusilmoitus lähetetty" in e["text"] for e in day(client)["events"])


def test_a_customer_is_notified_only_once(client):
    sick(client, "c1")
    sick(client, "c3")  # re-checks Monday's open visits; Rantanen was already notified
    sent = [e for e in day(client)["events"] if "Rantanen" in e["text"] and "uudelleenajoitusilmoitus" in e["text"]]
    assert len(sent) == 1


def test_offered_cleaner_falling_sick_withdraws_their_offer(client):
    sick(client, "c1")
    offer(client, "d1-b1", "c2", "c5")
    sick(client, "c2")
    assert offers(client, "d1-b1") == {"c2": "withdrawn", "c5": "pending"}
    assert status(client, "d1-b1") == "offered"


def test_visit_goes_back_to_the_dispatcher_when_its_offers_are_withdrawn(client):
    sick(client, "c1")
    offer(client, "d1-b1", "c2")  # only Mikko
    sick(client, "c2")
    assert offers(client, "d1-b1") == {"c2": "withdrawn"}
    assert status(client, "d1-b1") == "unassigned"  # Linnea could still take it
    assert offer(client, "d1-b1", "c5").status_code == 200


def test_dispatcher_can_withdraw_one_offer(client):
    sick(client, "c1")
    offer(client, "d1-b1", "c2", "c5")
    assert withdraw(client, "d1-b1", "c5").status_code == 200
    assert offers(client, "d1-b1") == {"c2": "pending", "c5": "withdrawn"}
    assert status(client, "d1-b1") == "offered"
    assert any("tarjous Linnea Korhonen peruttu" in e["text"] for e in day(client)["events"])


def test_withdrawing_the_last_offer_returns_the_visit_to_the_dispatcher(client):
    sick(client, "c1")
    offer(client, "d1-b2", "c3")  # Sara is the only option, but withdrawing is not "nobody can"
    withdraw(client, "d1-b2", "c3")
    assert status(client, "d1-b2") == "unassigned"
    assert client.get("/api/visits/d1-b2").get_json()["notice"] is None
    # The same cleaner can be offered the visit again.
    assert offer(client, "d1-b2", "c3").status_code == 200
    assert offers(client, "d1-b2") == {"c3": "pending"}


def test_only_a_pending_offer_can_be_withdrawn(client):
    sick(client, "c1")
    assert withdraw(client, "d1-b1", "c2").status_code == 409  # never offered
    offer(client, "d1-b1", "c2")
    withdraw(client, "d1-b1", "c2")
    assert withdraw(client, "d1-b1", "c2").status_code == 409  # already withdrawn
    assert withdraw(client, "nope", "c2").status_code == 404
    assert withdraw(client, "d1-b1", "nope").status_code == 404


def test_offers_outside_the_sick_period_stay(client):
    sick(client, "c1")
    offer(client, "d1-b1", "c2")
    sick(client, "c2", start_date=TUE, days=2)  # Mikko is sick from Tuesday, not Monday
    assert offers(client, "d1-b1") == {"c2": "pending"}


def test_customer_is_notified_when_nobody_is_left(client):
    sick(client, "c1")
    offer(client, "d1-b2", "c3")  # Sara is the only one who can take Laaksonen
    sick(client, "c3")
    assert offers(client, "d1-b2") == {"c3": "withdrawn"}
    assert status(client, "d1-b2") == "reschedule-sent"


# --- rules enforced by the server ---

def test_sick_report_cannot_be_undone(client):
    sick(client, "c1")
    assert cleaner(day(client), "c1")["sick"]
    ranking = client.get("/api/visits/d1-b1").get_json()
    aino = next(e for e in ranking["excluded"] if e["cleaner_id"] == "c1")
    assert "sick" in {b["code"] for b in aino["blockers"]}
    assert offer(client, "d1-b1", "c1").status_code == 409  # can't be offered her own visit back


def test_offers_are_checked_against_the_rules(client):
    sick(client, "c1")
    res = offer(client, "d1-b2", "c4")  # Jussi is allergic to Laaksonen's dog
    assert res.status_code == 409 and "Allergia" in res.get_json()["error"]
    # A mix of allowed and blocked cleaners records nothing.
    assert offer(client, "d1-b2", "c3", "c4").status_code == 409
    assert offers(client, "d1-b2") == {}
    offer(client, "d1-b2", "c3")
    assert offer(client, "d1-b2", "c3").status_code == 409  # already offered


def test_duplicate_cleaner_in_one_offer_is_offered_once(client):
    sick(client, "c1")
    assert offer(client, "d1-b1", "c5", "c5").status_code == 200
    assert offers(client, "d1-b1") == {"c5": "pending"}


def test_offers_only_for_visits_without_a_cleaner(client):
    sick(client, "c1")
    assert offer(client, "d1-b4", "c3").status_code == 409  # Mikko's own visit
    assert offer(client, "d1-b3", "c3").status_code == 409  # customer already notified


def test_offer_needs_a_list_of_cleaners(client):
    sick(client, "c1")
    for body in ({}, {"cleaner_ids": []}, {"cleaner_ids": "c2"}, {"cleaner_ids": [2]}):
        assert client.post("/api/visits/d1-b1/offers", json=body).status_code == 400, body


def test_marking_sick_twice_is_rejected(client):
    assert sick(client, "c1").status_code == 200
    assert sick(client, "c1").status_code == 409


def test_unknown_ids_return_404(client):
    assert sick(client, "nope").status_code == 404
    assert offer(client, "nope", "c2").status_code == 404
    sick(client, "c1")
    assert offer(client, "d1-b1", "nope").status_code == 404
    assert client.get("/api/visits/nope").status_code == 404
    assert client.get("/api/day?date=2026-12-12").status_code == 404


def test_reset_restores_demo(client):
    sick(client, "c1")
    offer(client, "d1-b1", "c2")
    client.post("/api/reset")
    state = day(client)
    assert not any(c["sick"] for c in state["cleaners"])
    assert all(b["status"] == "scheduled" for b in state["visits"])
    assert offers(client, "d1-b1") == {}


def test_without_a_date_the_first_demo_day_is_shown(client):
    assert client.get("/api/day").get_json()["date"] == MON


def test_database_from_an_older_version_is_rebuilt(tmp_path):
    import sqlite3
    from app import create_app
    path = str(tmp_path / "old.db")
    # Like a demo.db left over from an earlier version: other table names, foreign keys, data.
    old = sqlite3.connect(path)
    old.execute("PRAGMA foreign_keys = ON")
    old.executescript("""
        CREATE TABLE cleaners (id TEXT PRIMARY KEY);
        CREATE TABLE bookings (id TEXT PRIMARY KEY, cleaner_id TEXT REFERENCES cleaners(id));
        INSERT INTO cleaners VALUES ('c1');
        INSERT INTO bookings VALUES ('b1', 'c1');
    """)
    old.commit()
    old.close()
    client = create_app(path).test_client()
    assert len(day(client)["visits"]) == 13
    tables = {r[0] for r in sqlite3.connect(path).execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "bookings" not in tables  # old tables are gone, not left behind


def test_state_survives_a_server_restart(tmp_path):
    from app import create_app
    path = str(tmp_path / "restart.db")
    first = create_app(path).test_client()
    sick(first, "c1")
    offer(first, "d1-b1", "c2")
    second = create_app(path).test_client()  # same database file, as after a restart
    assert cleaner(day(second), "c1")["sick"]
    assert offers(second, "d1-b1") == {"c2": "pending"}


def test_index_page_is_served(client):
    res = client.get("/")
    assert res.status_code == 200 and b"<!DOCTYPE html>" in res.data


# --- sick periods ---

def test_sick_period_defaults_to_one_day(client):
    sick(client, "c1", start_date=MON)  # no "days": the counts are checked in the main flow test
    assert cleaner(day(client, MON), "c1")["sick"] == {"start": MON, "end": MON}
    assert cleaner(day(client, TUE), "c1")["sick"] is None
    assert open_by_date(client) == {MON: 2, TUE: 0, WED: 0, THU: 0, FRI: 0}


def test_sick_period_of_several_days_releases_every_visit_in_it(client):
    assert sick(client, "c1", start_date=TUE, days=3).get_json() == {"released": 9, "notified": 3}
    assert open_by_date(client) == {MON: 0, TUE: 2, WED: 2, THU: 2, FRI: 0}
    assert cleaner(day(client, WED), "c1")["sick"] == {"start": TUE, "end": THU}
    assert cleaner(day(client, MON), "c1")["sick"] is None
    assert all(b["cleaner_id"] == "c1" for b in day(client, FRI)["visits"] if b["original_cleaner_id"] == "c1")


def test_seven_day_sickness_counts_calendar_days(client):
    # Mon + 7 days ends on Sunday: the whole work week is released, nothing more.
    assert sick(client, "c1", start_date=MON, days=7).get_json() == {"released": 15, "notified": 5}
    assert cleaner(day(client, FRI), "c1")["sick"] == {"start": MON, "end": "2026-12-13"}


def test_overlapping_sick_report_is_rejected_but_a_later_one_is_allowed(client):
    sick(client, "c1", start_date=MON, days=2)
    res = sick(client, "c1", start_date=TUE)
    assert res.status_code == 409 and "7.12.–8.12." in res.get_json()["error"]
    assert sick(client, "c1", start_date=THU).status_code == 200


def test_invalid_sick_period_input_is_rejected(client):
    for body in ({"days": 0}, {"days": 31}, {"days": "3"}, {"days": 1.5}, {"days": True}, {"start_date": "7.12.2026"}):
        assert sick(client, "c1", **body).status_code == 400, body
    assert open_by_date(client)[MON] == 0  # nothing was recorded


def test_offers_work_on_later_days(client):
    sick(client, "c1", start_date=WED)
    assert status(client, "d3-b1", WED) == "unassigned"
    assert offer(client, "d3-b1", "c2").status_code == 200
    assert status(client, "d3-b1", WED) == "offered"
    assert "9.12.2026" in client.get("/api/visits/d3-b3").get_json()["notice"]["text"]
