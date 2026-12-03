"""Flask app: JSON API plus the static single-page UI."""
from __future__ import annotations

import os

from flask import Flask, g, jsonify, request, send_from_directory

import db
import seed
from matching import fmt_minutes, rank_candidates

HERE = os.path.dirname(os.path.abspath(__file__))


def create_app(db_path: str | None = None) -> Flask:
    app = Flask(__name__, static_folder=os.path.join(HERE, "static"), static_url_path="/static")
    app.config["DB_PATH"] = db_path or os.environ.get("DB_PATH", os.path.join(HERE, "demo.db"))

    seed_conn = db.connect(app.config["DB_PATH"])
    db.ensure_seeded(seed_conn)
    seed_conn.close()

    def conn():
        if "conn" not in g:
            g.conn = db.connect(app.config["DB_PATH"])
        return g.conn

    @app.teardown_appcontext
    def close(_exc):
        c = g.pop("conn", None)
        if c is not None:
            c.close()

    @app.errorhandler(KeyError)
    def not_found(exc):
        return jsonify(error=f"Ei löytynyt: {exc.args[0]}"), 404

    @app.errorhandler(db.ActionError)
    def conflict(exc):
        return jsonify(error=str(exc)), 409

    @app.errorhandler(db.InputError)
    def bad_input(exc):
        return jsonify(error=str(exc)), 400

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/api/day")
    def day_state():
        day = db.load_day(conn(), request.args.get("date", seed.DEMO_DATES[0]))
        open_by_date = db.open_counts(conn())

        def sick_info(cleaner_id):
            period = db.sick_period(conn(), cleaner_id, day.date)
            return {"start": period[0], "end": period[1]} if period else None

        return jsonify(
            date=day.date,
            dates=[{"date": d, "open": open_by_date[d]} for d in seed.DEMO_DATES],
            max_sick_days=db.MAX_SICK_DAYS,
            cleaners=[
                {
                    "id": c.id, "name": c.name, "home_area": c.home_area,
                    "shift_start": c.shift_start, "shift_end": c.shift_end,
                    "max_hours": c.max_hours, "allergies": sorted(c.allergies),
                    "sick": sick_info(c.id),
                }
                for c in day.cleaners.values()
            ],
            visits=[
                {
                    "id": v.id, "start": v.start, "end": fmt_minutes(v.end_min), "duration_min": v.duration_min,
                    "service": v.service, "status": v.status,
                    "cleaner_id": v.cleaner_id, "original_cleaner_id": v.original_cleaner_id,
                    "customer": {
                        "name": day.customers[v.customer_id].name, "area": day.customers[v.customer_id].area,
                        "pets": sorted(day.customers[v.customer_id].pets), "notes": day.customers[v.customer_id].notes,
                    },
                }
                for v in day.visits.values()
            ],
            events=db.events(conn()),
        )

    @app.get("/api/visits/<visit_id>")
    def visit_details(visit_id):
        """Everything the visit panel needs: who could take it (and why not), offers, notice."""
        day, visit = db.day_of_visit(conn(), visit_id)
        ranking = rank_candidates(day, visit_id)
        offers = db.list_offers(conn(), visit_id)
        evaluations = {e["cleaner_id"]: e for e in ranking["eligible"] + ranking["excluded"]}
        offer_list = [
            {"cleaner_id": cid, "cleaner_name": day.cleaners[cid].name, **offer,
             "score": evaluations[cid]["score"], "notes": evaluations[cid]["notes"],
             "blockers": evaluations[cid]["blockers"]}
            for cid, offer in offers.items()
        ]
        return jsonify(**ranking, offers=offer_list, notice=db.get_notice(conn(), visit_id))

    @app.post("/api/cleaners/<cleaner_id>/sick")
    def sick(cleaner_id):
        body = request.get_json(silent=True) or {}
        result = db.mark_sick(conn(), cleaner_id, body.get("start_date", seed.DEMO_DATES[0]), body.get("days", 1))
        return jsonify(result)

    @app.post("/api/visits/<visit_id>/offers")
    def make_offers(visit_id):
        db.offer(conn(), visit_id, (request.get_json(silent=True) or {}).get("cleaner_ids"))
        return jsonify(ok=True)

    @app.post("/api/visits/<visit_id>/offers/<cleaner_id>/withdraw")
    def withdraw_offer(visit_id, cleaner_id):
        db.withdraw_offer(conn(), visit_id, cleaner_id)
        return jsonify(ok=True)

    @app.post("/api/reset")
    def reset():
        db.reset(conn())
        return jsonify(ok=True)

    return app


if __name__ == "__main__":
    # Debug mode (auto-reload, interactive debugger) only when asked for: FLASK_DEBUG=1 python app.py
    create_app().run(debug=os.environ.get("FLASK_DEBUG") == "1", port=5000)
