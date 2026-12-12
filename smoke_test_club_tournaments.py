"""Isolated production-entrypoint smoke test: archive only, never award points."""
import os
import sys
import atexit
import uuid
import tempfile
from urllib.parse import urlsplit, urlunsplit
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient


def run():
    with tempfile.TemporaryDirectory(prefix="jj-club-tournaments-") as folder:
        if "--postgres" in sys.argv:
            import psycopg
            from psycopg import sql
            original_url = os.environ.get("DATABASE_URL", "")
            parsed = urlsplit(original_url)
            assert (parsed.scheme in {"postgres", "postgresql"}
                    and parsed.hostname in {"127.0.0.1", "localhost"}
                    and parsed.port == 5432 and parsed.path == "/jj_arena_ci"), "Only disposable local CI database is allowed"
            name = "jj_club_t_ci_" + uuid.uuid4().hex[:12]
            with psycopg.connect(original_url, autocommit=True) as raw:
                raw.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            def cleanup():
                with psycopg.connect(original_url, autocommit=True) as raw:
                    raw.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
            atexit.register(cleanup)
            os.environ["DATABASE_URL"] = urlunsplit(parsed._replace(path="/" + name))
        else:
            os.environ.pop("DATABASE_URL", None)
            os.environ["JJ_DB_PATH"] = str(Path(folder) / "test.db")
        os.environ["JJ_ENABLE_DEMO_MEMBER"] = "0"
        os.environ["JJ_ADMIN_NAME"] = "トナメカンリ"
        os.environ["JJ_ADMIN_PIN"] = "654321"
        os.environ["RENDER"] = "1"
        from build_served_assets import main as build_assets
        build_assets()
        import app
        import admin_console
        import club_tournaments

        assert app.db.IS_POSTGRES == ("--postgres" in sys.argv)
        endpoint = "/api/admin/console/club-tournaments"
        public = "/api/club-tournaments"
        with (
            TestClient(app.app, base_url="https://testserver", raise_server_exceptions=False) as admin,
            TestClient(app.app, base_url="https://testserver") as member,
            TestClient(app.app, base_url="https://testserver") as anon,
        ):
            login = admin.post("/api/auth/pin-login", json={"name":"トナメカンリ","pin":"654321"})
            assert login.status_code == 200, login.text
            signup = member.post("/api/auth/register", json={
                "name":"トナメメンバー","pin":"112233","confirm_pin":"112233"})
            assert signup.status_code == 200, signup.text
            uid = signup.json()["user"]["id"]

            def snapshot():
                with app.db.connect() as con:
                    return [dict(r) for r in con.execute("SELECT * FROM point_ledger ORDER BY id")]

            # A real pre-existing award must survive every archive operation unchanged.
            admin_id = admin.get("/api/me").json()["id"]
            with app.db.connect() as con:
                con.execute("""INSERT INTO point_ledger
                    (id,user_id,amount,kind,reason,effective_at,created_by,created_at,scope)
                    VALUES (?,?,?,?,?,?,?,?,?)""",
                    ("already-awarded",uid,2500.75,"credit","existing tournament award",
                     "2026-12-12T12:00:00+00:00",admin_id,app.db.utcnow(),"general"))
            ledger_before = snapshot()
            assert len(ledger_before) >= 1
            ranking_before = admin.get("/api/rankings", params={"season":"fall"}).json()
            payload = {"name":"JJ Test","event_date":"2026-12-12","reentry_fee":"500.25",
                       "player_count":10,"entry_count":13,
                       "results":[{"user_id":uid,"finish_position":1,"prize":"2500.75"}]}
            page = admin.get("/admin")
            assert page.status_code == 200
            assert 'id="clubTournamentForm"' in page.text
            assert page.text.count('data-view="clubTournaments"') == 2
            assert page.text.index("admin_club_tournaments.js") < page.text.index("/admin-static/admin.js")
            assert admin.get("/admin-static/admin_club_tournaments.js").status_code == 200
            assert admin.get("/admin-static/admin_club_tournaments.css").status_code == 200
            user_html = member.get("/")
            assert user_html.status_code == 200
            assert 'data-view="clubTournaments"' not in user_html.text
            assert 'id="jjOfficialRankingPanel"' in user_html.text
            assert 'id="jjClubTournamentTab"' in user_html.text
            assert '<section id="clubTournamentsView" hidden' in user_html.text
            assert 'id="jjClubRankingTab"' in user_html.text
            assert 'JJ_CLUB_TOURNAMENTS_UI_V2' in app._patched_app_js()
            assert anon.get(public).status_code == 401
            assert anon.get(public+"/rankings").status_code == 401
            assert anon.post(endpoint, json=payload).status_code == 401
            assert admin.post(endpoint, json=payload, headers={"Sec-Fetch-Site":"cross-site"}).status_code == 403
            assert member.get(endpoint).status_code == 403
            assert member.post(endpoint, json=payload).status_code == 403
            assert member.get(public).json() == []
            for bad in (
                {"entry_count":9}, {"reentry_fee":-1}, {"event_date":"2026-02-30"},
                {"name":"   "}, {"entry_count":True},
                {"results":[{"user_id":999999999,"finish_position":1,"prize":1}]},
                {"results":[{"user_id":uid,"finish_position":1,"prize":1},
                            {"user_id":admin_id,"finish_position":1,"prize":1}]},
                {"results":[{"user_id":uid,"finish_position":11,"prize":1}]},
                {"results":[{"user_id":uid,"finish_position":1,"prize":0}]},
                {"results":[{"user_id":uid,"finish_position":1,"prize":"1.001"}]},
                {"results":[{"user_id":uid,"finish_position":1,"prize":1},
                            {"user_id":uid,"finish_position":2,"prize":1}]},
            ):
                assert admin.post(endpoint, json={**payload, **bad}).status_code == 422, bad
            with patch.object(admin_console, "_audit", side_effect=RuntimeError("audit fail")):
                assert admin.post(endpoint, json=payload).status_code == 500
            assert member.get(public).json() == []
            created = admin.post(endpoint, json=payload)
            assert created.status_code == 201, created.text
            saved = created.json()
            tid = saved["id"]
            assert saved["revision"] == 1
            assert saved["reentry_count"] == 3 and saved["total_prize"] == 2500.75
            assert admin.post(endpoint, json=payload).status_code == 409
            detail = member.get(public+"/"+tid).json()
            assert detail["results"][0]["user_id"] == uid
            assert "revision" not in detail and "created_by" not in detail
            assert member.get(public, params={"season":"fall"}).json()[0]["id"] == tid
            assert member.get(public, params={"season":"summer"}).json() == []
            assert member.get(public+"/rankings").json()[0]["total_prizes"] == 2500.75
            assert snapshot() == ledger_before
            assert member.patch(endpoint+"/"+tid, json={**payload,"revision":1}).status_code == 403
            assert member.delete(endpoint+"/"+tid, params={"revision":1}).status_code == 403
            assert admin.patch(endpoint+"/"+tid, json={**payload,"revision":2}).status_code == 409
            with patch.object(admin_console, "_audit", side_effect=RuntimeError("audit fail")):
                failed = admin.patch(endpoint+"/"+tid, json={**payload,"name":"must roll back","revision":1,
                    "results":[{"user_id":uid,"finish_position":2,"prize":1}]})
                assert failed.status_code == 500, failed.text
            assert admin.get(endpoint+"/"+tid).json() == saved
            result = admin.patch(endpoint+"/"+tid, json={**payload,"revision":1,
                "results":[{"user_id":uid,"finish_position":2,"prize":"1500.25"}]})
            assert result.status_code == 200, result.text
            assert result.json()["revision"] == 2
            rank = member.get(public+"/rankings").json()[0]
            assert (rank["wins"],rank["itm"],rank["total_prizes"]) == (0,1,1500.25)
            assert admin.delete(endpoint+"/"+tid, params={"revision":1}).status_code == 409
            assert snapshot() == ledger_before
            with patch.object(admin_console, "_audit", side_effect=RuntimeError("audit fail")):
                assert admin.delete(endpoint+"/"+tid, params={"revision":2}).status_code == 500
            assert member.get(public+"/"+tid).status_code == 200
            assert admin.delete(endpoint+"/"+tid, params={"revision":2}).status_code == 200
            assert member.get(public+"/"+tid).status_code == 404
            assert member.get(public+"/rankings").json() == []
            club_tournaments._init(app.db)
            with app.db.connect() as con:
                assert con.execute("SELECT COUNT(*) n FROM club_tournaments").fetchone()["n"] == 1
                assert con.execute("SELECT COUNT(*) n FROM club_tournament_results").fetchone()["n"] == 1
            assert snapshot() == ledger_before
            assert admin.get("/api/rankings", params={"season":"fall"}).json() == ranking_before
            audit = admin.get("/api/admin/console/audit").json()
            actions = [a["action"] for a in audit if a["action"].startswith("club_tournament.")]
            assert actions == ["club_tournament.delete", "club_tournament.update", "club_tournament.create"], actions
    print("JJ_CLUB_TOURNAMENTS_OK archive, auth, validation, audit, season, ledger invariant",
          "postgres" if "--postgres" in sys.argv else "sqlite")


if __name__ == "__main__":
    run()
