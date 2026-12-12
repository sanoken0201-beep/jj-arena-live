"""Read-only publication of already-awarded in-person tournament results.

No point ledger, ranking balance, online Sit&Go or game-engine mutations.
"""
from datetime import date
from decimal import Decimal
from uuid import uuid4

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ResultIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int = Field(strict=True, gt=0, le=2**63-1)
    finish_position: int = Field(strict=True, ge=1, le=10000)
    prize: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


class TournamentIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)
    event_date: date
    reentry_fee: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    player_count: int = Field(strict=True, ge=1, le=10000)
    entry_count: int = Field(strict=True, ge=1, le=100000)
    results: list[ResultIn] = Field(max_length=10000)

    @model_validator(mode="after")
    def check_results(self):
        if self.entry_count < self.player_count:
            raise ValueError("総エントリー数は参加人数以上にしてください")
        positions = [r.finish_position for r in self.results]
        users = [r.user_id for r in self.results]
        if len(set(positions)) != len(positions) or len(set(users)) != len(users):
            raise ValueError("順位またはプレイヤーが重複しています")
        if any(p > self.player_count for p in positions):
            raise ValueError("順位が参加人数を超えています")
        return self


class TournamentUpdate(TournamentIn):
    revision: int = Field(strict=True, ge=1, le=2**31-1)


def _minor(amount):
    return int(amount * 100)


def _points(amount):
    return int(amount or 0) / 100


def _init(db):
    with db.connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS club_tournaments (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            event_date TEXT NOT NULL,
            reentry_fee_minor BIGINT NOT NULL CHECK(reentry_fee_minor >= 0),
            player_count INTEGER NOT NULL CHECK(player_count > 0),
            entry_count INTEGER NOT NULL CHECK(entry_count >= player_count),
            created_by BIGINT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT,
            revision INTEGER NOT NULL DEFAULT 1 CHECK(revision > 0)
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS club_tournament_results (
            tournament_id TEXT NOT NULL REFERENCES club_tournaments(id),
            user_id BIGINT NOT NULL REFERENCES users(id),
            finish_position INTEGER NOT NULL CHECK(finish_position > 0),
            prize_minor BIGINT NOT NULL CHECK(prize_minor > 0),
            PRIMARY KEY(tournament_id, user_id),
            UNIQUE(tournament_id, finish_position)
        )""")
        con.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_club_tournaments_active_name_date
            ON club_tournaments(event_date, name) WHERE deleted_at IS NULL""")
        con.execute("""CREATE INDEX IF NOT EXISTS idx_club_tournaments_date
            ON club_tournaments(event_date, id)""")
        con.execute("""CREATE INDEX IF NOT EXISTS idx_club_tournament_results_user
            ON club_tournament_results(user_id)""")


def _bounds(con, season):
    if season == "all":
        return "", []
    row = con.execute("""SELECT start_date,end_exclusive FROM jj_seasons
        WHERE season_id=? AND status IN ('active','archived')""", (season,)).fetchone()
    if not row:
        raise HTTPException(404, "シーズンがありません")
    return " AND t.event_date>=? AND t.event_date<?", [row["start_date"], row["end_exclusive"]]


def _summary(row):
    return {
        "id": row["id"], "name": row["name"], "event_date": row["event_date"],
        "reentry_fee": _points(row["reentry_fee_minor"]),
        "player_count": int(row["player_count"]), "entry_count": int(row["entry_count"]),
        "reentry_count": int(row["entry_count"]) - int(row["player_count"]),
        "total_prize": _points(row["total_prize_minor"]),
    }


def _list(con, season, limit, offset, admin=False):
    clause, params = _bounds(con, season)
    rows = con.execute("""SELECT t.*,
        COALESCE((SELECT SUM(r.prize_minor) FROM club_tournament_results r
                  WHERE r.tournament_id=t.id),0) total_prize_minor
        FROM club_tournaments t WHERE t.deleted_at IS NULL""" + clause +
        " ORDER BY t.event_date DESC,t.id DESC LIMIT ? OFFSET ?",
        (*params, limit, offset)).fetchall()
    return [{**_summary(r), **({"revision": int(r["revision"])} if admin else {})} for r in rows]


def _detail(con, tournament_id, admin=False):
    rows = con.execute("""SELECT t.*,r.user_id,r.finish_position,r.prize_minor,
        CASE WHEN u.deleted_at IS NOT NULL THEN '削除済みアカウント'
             ELSE COALESCE(NULLIF(u.ranking_name,''),u.name) END display_name,
        u.deleted_at user_deleted_at
        FROM club_tournaments t
        LEFT JOIN club_tournament_results r ON r.tournament_id=t.id
        LEFT JOIN users u ON u.id=r.user_id
        WHERE t.id=? AND t.deleted_at IS NULL ORDER BY r.finish_position""",
        (tournament_id,)).fetchall()
    if not rows:
        raise HTTPException(404, "大会がありません")
    results = []
    for row in rows:
        if row["user_id"] is None:
            continue
        results.append({
            "user_id": int(row["user_id"]) if admin or row["user_deleted_at"] is None else None,
            "player_name": row["display_name"],
            "finish_position": int(row["finish_position"]), "prize": _points(row["prize_minor"]),
        })
    first = dict(rows[0])
    first["total_prize_minor"] = sum(int(r["prize_minor"] or 0) for r in rows)
    return {**_summary(first), "results": results,
            **({"revision": int(first["revision"])} if admin else {})}


def _validate_users(con, payload, allowed_deleted=()):
    for result in payload.results:
        row = con.execute("SELECT id,deleted_at FROM users WHERE id=?", (result.user_id,)).fetchone()
        if not row or (row["deleted_at"] is not None and result.user_id not in allowed_deleted):
            raise HTTPException(422, "存在しない、または削除済みのアカウントです")


def _replace_results(con, tournament_id, payload):
    con.execute("DELETE FROM club_tournament_results WHERE tournament_id=?", (tournament_id,))
    for result in payload.results:
        con.execute("""INSERT INTO club_tournament_results
            (tournament_id,user_id,finish_position,prize_minor) VALUES (?,?,?,?)""",
            (tournament_id, result.user_id, result.finish_position, _minor(result.prize)))


def _fields(payload):
    return (payload.name, payload.event_date.isoformat(), _minor(payload.reentry_fee),
            payload.player_count, payload.entry_count)


def _unique_error(exc):
    return getattr(exc, "sqlstate", None) == "23505" or (
        getattr(exc, "sqlite_errorname", None) == "SQLITE_CONSTRAINT_UNIQUE"
    )


def install(app, server, db, admin_console):
    if getattr(app.state, "jj_club_tournaments_installed", False):
        return
    _init(db)

    @app.get("/api/club-tournaments")
    def public_list(season: str = "all", limit: int = Query(100, ge=1, le=200),
                    offset: int = Query(0, ge=0), user=Depends(server.current_user)):
        with db.connect() as con:
            return _list(con, season, limit, offset)

    # Static path must be registered before the dynamic tournament ID path.
    @app.get("/api/club-tournaments/rankings")
    def rankings(season: str = "all", user=Depends(server.current_user)):
        with db.connect() as con:
            clause, params = _bounds(con, season)
            rows = con.execute("""SELECT r.user_id,
                COALESCE(NULLIF(u.ranking_name,''),u.name) player_name,
                SUM(r.prize_minor) total_prize_minor, COUNT(*) itm,
                SUM(CASE WHEN r.finish_position=1 THEN 1 ELSE 0 END) wins
                FROM club_tournament_results r
                JOIN club_tournaments t ON t.id=r.tournament_id
                JOIN users u ON u.id=r.user_id
                WHERE t.deleted_at IS NULL AND u.deleted_at IS NULL""" + clause +
                """ GROUP BY r.user_id,u.ranking_name,u.name
                ORDER BY total_prize_minor DESC,wins DESC,itm DESC,r.user_id""", params).fetchall()
        return [{"user_id": int(r["user_id"]), "player_name": r["player_name"],
                 "total_prizes": _points(r["total_prize_minor"]), "wins": int(r["wins"]),
                 "itm": int(r["itm"])} for r in rows]

    @app.get("/api/club-tournaments/{tournament_id}")
    def public_detail(tournament_id: str, user=Depends(server.current_user)):
        with db.connect() as con:
            return _detail(con, tournament_id)

    @app.get("/api/admin/console/club-tournaments")
    def admin_list(season: str = "all", limit: int = Query(100, ge=1, le=200),
                   offset: int = Query(0, ge=0), user=Depends(server.admin_user)):
        with db.connect() as con:
            return _list(con, season, limit, offset, admin=True)

    @app.get("/api/admin/console/club-tournaments/{tournament_id}")
    def admin_detail(tournament_id: str, user=Depends(server.admin_user)):
        with db.connect() as con:
            return _detail(con, tournament_id, admin=True)

    @app.post("/api/admin/console/club-tournaments", status_code=201)
    def create(payload: TournamentIn, user=Depends(server.admin_user)):
        tournament_id, now = "club-t-" + uuid4().hex, db.utcnow()
        with db.connect() as con:
            _validate_users(con, payload)
            inserted = con.execute("""INSERT INTO club_tournaments
                (id,name,event_date,reentry_fee_minor,player_count,entry_count,created_by,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
                (tournament_id, *_fields(payload), int(user["id"]), now, now))
            if inserted.rowcount != 1:
                raise HTTPException(409, "同じ開催日・大会名の記録が存在します")
            _replace_results(con, tournament_id, payload)
            saved = _detail(con, tournament_id, admin=True)
            admin_console._audit(db, int(user["id"]), "club_tournament.create", con=con,
                                 tournament_id=tournament_id, after=saved)
        return saved

    @app.patch("/api/admin/console/club-tournaments/{tournament_id}")
    def update(tournament_id: str, payload: TournamentUpdate, user=Depends(server.admin_user)):
        try:
            with db.connect() as con:
                before = _detail(con, tournament_id, admin=True)
                if before["revision"] != payload.revision:
                    raise HTTPException(409, "記録が更新されています。再読み込みしてください")
                _validate_users(con, payload, {r["user_id"] for r in before["results"]})
                updated = con.execute("""UPDATE club_tournaments SET
                    name=?,event_date=?,reentry_fee_minor=?,player_count=?,entry_count=?,
                    updated_at=?,revision=revision+1
                    WHERE id=? AND revision=? AND deleted_at IS NULL""",
                    (*_fields(payload), db.utcnow(), tournament_id, payload.revision))
                if updated.rowcount != 1:
                    raise HTTPException(409, "記録が更新されています。再読み込みしてください")
                _replace_results(con, tournament_id, payload)
                saved = _detail(con, tournament_id, admin=True)
                admin_console._audit(db, int(user["id"]), "club_tournament.update", con=con,
                                     tournament_id=tournament_id, before=before, after=saved)
            return saved
        except Exception as exc:
            if _unique_error(exc):
                raise HTTPException(409, "同じ開催日・大会名の記録が存在します") from exc
            raise

    @app.delete("/api/admin/console/club-tournaments/{tournament_id}")
    def delete(tournament_id: str, revision: int = Query(..., ge=1),
               user=Depends(server.admin_user)):
        with db.connect() as con:
            before = _detail(con, tournament_id, admin=True)
            now = db.utcnow()
            changed = con.execute("""UPDATE club_tournaments SET
                deleted_at=?,updated_at=?,revision=revision+1
                WHERE id=? AND revision=? AND deleted_at IS NULL""",
                (now, now, tournament_id, revision))
            if changed.rowcount != 1:
                raise HTTPException(409, "記録が更新されています。再読み込みしてください")
            admin_console._audit(db, int(user["id"]), "club_tournament.delete", con=con,
                                 tournament_id=tournament_id, before=before)
        return {"ok": True}

    app.state.jj_club_tournaments_installed = True
