import json
from datetime import timedelta
from sqlalchemy import select
from conftest import login, signup
from backend.models.entities import League, Match, Prediction, Team, now
from backend.services.prediction import (
    calculate,
    get_prediction,
    evaluate,
    history_for,
    recommended_pick,
    retrain,
)


def test_poisson_distribution():
    p = calculate(1, 2, [])
    assert abs(sum(p["probabilities"].values()) - 1) < 1e-9
    assert abs(p["over25"] + p["under25"] - 1) < 1e-9
    assert abs(p["goal_lines"]["over_1_5"] + p["goal_lines"]["under_1_5"] - 1) < 1e-9
    assert p["goal_lines"]["over_1_5"] >= p["goal_lines"]["over_2_5"]
    assert p["goal_lines"]["over_2_5"] >= p["goal_lines"]["over_3_5"]
    assert 0 < p["scoreline_probability"] < 1
    assert 0 <= p["btts"] <= 1
    assert p["expected_goals"]["home"] > p["expected_goals"]["away"]
    assert p["confidence"] == "Low" and len(p["explanation"]) >= 5
    assert p["recommendation"]["fair_odds"] >= 1.5


def test_recommended_pick_uses_a_clear_market_and_respects_minimum_odds():
    prediction = {
        "probabilities": {"Home": 0.7, "Draw": 0.15, "Away": 0.15},
        "goal_lines": {
            "over_1_5": 0.8,
            "under_1_5": 0.2,
            "over_2_5": 0.55,
            "under_2_5": 0.45,
            "over_3_5": 0.33,
            "under_3_5": 0.67,
        },
        "btts": 0.52,
    }

    pick = recommended_pick(prediction)

    assert pick["selection"] == "Over 2.5 goals"
    assert pick["probability"] == 0.55
    assert pick["fair_odds"] >= 1.5


def test_recommended_pick_names_the_home_team_for_a_result_call():
    prediction = {
        "probabilities": {"Home": 0.6, "Draw": 0.25, "Away": 0.15},
        "goal_lines": {
            "over_1_5": 0.75,
            "under_1_5": 0.25,
            "over_2_5": 0.53,
            "under_2_5": 0.47,
            "over_3_5": 0.3,
            "under_3_5": 0.7,
        },
        "btts": 0.5,
    }

    pick = recommended_pick(prediction, "Manchester United", "Liverpool")

    assert pick["selection"] == "Manchester United win"
    assert pick["fair_odds"] >= 1.5


def test_initialization_cleanup_removes_sample_fixtures(client, db):
    from backend.seed.seed import clear_sample_data

    before = db.scalar(select(Match).where(Match.source == "sample"))
    assert before is not None
    removed = clear_sample_data(db)
    db.commit()
    assert removed > 0
    assert db.scalar(select(Match).where(Match.source == "sample")) is None


def test_snapshots_no_leakage_and_metrics(client, db):
    m = db.scalar(select(Match).where(Match.status == "SCHEDULED"))
    p = get_prediction(db, m)
    snapshot = p.payload
    assert all(x.kickoff < m.kickoff for x in history_for(db, m))
    m.status = "FINISHED"
    m.home_goals = 2
    m.away_goals = 1
    evaluate(db, m)
    db.commit()
    assert get_prediction(db, m).payload == snapshot
    assert p.correct is not None and 0 <= p.brier <= 2
    h, u = signup(client)
    metrics = client.get("/api/metrics").json()
    assert "sample backtest" in metrics["groups"]
    assert "live" not in metrics["groups"]
    archive = []
    offset = 0
    while True:
        page = client.get(f"/api/history?offset={offset}", headers=h).json()["items"]
        archive.extend(page)
        if len(page) < 50:
            break
        offset += len(page)
    saved_match = next((item for item in archive if item["id"] == m.id), None)
    assert saved_match is not None, (m.id, [item["id"] for item in archive])
    assert saved_match["correct"] is p.correct
    group = metrics["groups"]["sample backtest"]
    evaluated = db.execute(
        select(Prediction, Match)
        .join(Match, Match.id == Prediction.match_id)
        .where(
            Prediction.correct.is_not(None),
            Prediction.eligible.is_(False),
            Match.source == "sample",
        )
    ).all()
    expected_correct = sum(int(prediction.correct) for prediction, _ in evaluated)
    assert group["total"] == len(evaluated)
    assert group["correct"] == expected_correct
    assert group["accuracy"] == group["correct"] / group["total"]


def test_offline_sync_backfills_predictions_and_history(client, db, monkeypatch):
    monkeypatch.delenv("FOOTBALL_API_KEY", raising=False)
    league = League(
        name="Offline Prediction League",
        code="OFFLINE",
        country="Uganda",
    )
    db.add(league)
    db.flush()
    home = Team(name="Offline Home", league_id=league.id)
    away = Team(name="Offline Away", league_id=league.id)
    db.add_all([home, away])
    db.flush()
    finished = Match(
        league_id=league.id,
        home_id=home.id,
        away_id=away.id,
        kickoff=now() - timedelta(days=2),
        status="FINISHED",
        home_goals=2,
        away_goals=0,
        source="live",
    )
    upcoming = Match(
        league_id=league.id,
        home_id=home.id,
        away_id=away.id,
        kickoff=now() + timedelta(days=2),
        status="SCHEDULED",
        source="live",
    )
    db.add_all([finished, upcoming])
    db.commit()

    headers = login(client)
    report_response = client.post("/api/admin/sync", json={}, headers=headers)
    assert report_response.status_code == 200
    report = report_response.json()

    finished_prediction = db.scalar(
        select(Prediction).where(Prediction.match_id == finished.id)
    )
    upcoming_prediction = db.scalar(
        select(Prediction).where(Prediction.match_id == upcoming.id)
    )
    assert report["source"] == "unavailable"
    assert report["predictions_created"] == 2
    assert report["historical_predictions_created"] == 1
    assert report["results_evaluated"] == 1
    assert finished_prediction.eligible is False
    assert finished_prediction.correct in (True, False)
    assert upcoming_prediction.eligible is True

    archive = client.get("/api/history", headers=headers).json()["items"]
    finished_record = next(item for item in archive if item["id"] == finished.id)
    assert finished_record["prediction"] is not None
    assert finished_record["correct"] is finished_prediction.correct
    metrics = client.get("/api/metrics", headers=headers).json()
    group = metrics["groups"]["live backtest"]
    assert group["total"] == 1
    assert group["correct"] == int(finished_prediction.correct)
    assert group["accuracy"] == group["correct"] / group["total"]
    sync_status = client.get("/api/admin/settings", headers=headers).json()[
        "sync_status"
    ]
    assert sync_status["predictions_created"] == 2
    assert sync_status["historical_predictions_created"] == 1
    assert sync_status["results_evaluated"] == 1
    second_report = client.post("/api/admin/sync", json={}, headers=headers).json()
    assert second_report["predictions_created"] == 0
    assert second_report["historical_predictions_created"] == 0
    assert second_report["results_evaluated"] == 0


def test_match_list_generates_missing_upcoming_prediction_without_sync(client, db):
    league = League(
        name="Request-time Forecast League", code="REQUEST", country="Uganda"
    )
    db.add(league)
    db.flush()
    home = Team(name="Request-time Home", league_id=league.id)
    away = Team(name="Request-time Away", league_id=league.id)
    db.add_all([home, away])
    db.flush()
    fixture = Match(
        league_id=league.id,
        home_id=home.id,
        away_id=away.id,
        kickoff=now() + timedelta(days=3),
        status="SCHEDULED",
        source="live",
    )
    db.add(fixture)
    db.commit()
    fixture_id = fixture.id
    headers = login(client)

    response = client.get("/api/matches?status=SCHEDULED", headers=headers)

    assert response.status_code == 200
    item = next(row for row in response.json()["items"] if row["id"] == fixture_id)
    assert item["prediction"] is not None
    assert item["eligible"] is True
    assert set(item["prediction"]["probabilities"]) == {"Home", "Draw", "Away"}
    assert (
        db.scalar(select(Prediction).where(Prediction.match_id == fixture_id))
        is not None
    )


def test_history_cannot_read_future_results(client, db):
    m = db.scalar(select(Match).where(Match.status == "SCHEDULED"))
    original = calculate(m.home_id, m.away_id, history_for(db, m))
    future = Match(
        league_id=m.league_id,
        home_id=m.home_id,
        away_id=m.away_id,
        kickoff=m.kickoff + timedelta(days=1),
        status="FINISHED",
        home_goals=40,
        away_goals=0,
        source=m.source,
    )
    db.add(future)
    db.flush()
    assert calculate(m.home_id, m.away_id, history_for(db, m)) == original


def test_follow_and_notification_without_user_picks(client, db):
    h, u = signup(client)
    m = db.scalar(select(Match).where(Match.status == "SCHEDULED"))
    assert (
        client.post(f"/api/matches/{m.id}/follow", json={}, headers=h).status_code
        == 200
    )
    from backend.services.football import notify_result

    m.kickoff = now() - timedelta(days=1)
    m.status = "FINISHED"
    m.home_goals = 2
    m.away_goals = 0
    notify_result(db, m)
    notify_result(db, m)
    db.commit()
    rows = client.get("/api/notifications").json()
    assert len(rows) == 1
    assert (
        client.post(
            "/api/notifications/" + str(rows[0]["id"]) + "/read", json={}, headers=h
        ).status_code
        == 200
    )


def test_offline_sync_and_calibration(client, db, monkeypatch):
    monkeypatch.delenv("FOOTBALL_API_KEY", raising=False)
    h = login(client)
    before = client.get("/api/matches?status=ALL").json()["total"]
    report = client.post("/api/admin/sync", json={}, headers=h).json()
    assert report["source"] == "unavailable"
    site = client.get("/api/site").json()
    assert not site["live_data_configured"]
    assert site["sync_status"]["source"] == "unavailable"
    assert "No football-data.org API key" in site["sync_status"]["message"]
    admin_settings = client.get("/api/admin/settings", headers=h).json()
    assert admin_settings["sync_status"]["source"] == "unavailable"
    assert admin_settings["sync_status"]["error_count"] == 0
    assert client.get("/api/matches?status=ALL").json()["total"] == before
    m = db.scalar(select(Match).where(Match.status == "SCHEDULED"))
    snapshot = get_prediction(db, m).payload
    result = client.post("/api/admin/retrain", json={}, headers=h)
    assert result.status_code == 200
    assert result.json()["message"].startswith("Need at least 21 earlier results")
    assert get_prediction(db, m).payload == snapshot


def test_catalog_crud_and_settings(client):
    h = login(client)
    r = client.post(
        "/api/admin/leagues",
        json={"name": "Uganda Test League", "code": "UG_TEST", "country": "Uganda"},
        headers=h,
    )
    assert r.status_code == 201
    lid = r.json()["id"]
    assert any(
        row["country"] == "Uganda"
        for row in client.get("/api/catalog").json()["leagues"]
        if row["id"] == lid
    )
    r = client.post(
        "/api/admin/teams",
        json={"name": "Kabale Test Team", "league_id": lid},
        headers=h,
    )
    assert r.status_code == 201
    tid = r.json()["id"]
    assert client.delete("/api/admin/leagues/" + str(lid), headers=h).status_code == 409
    assert (
        client.put(
            "/api/admin/teams/" + str(tid),
            json={"name": "Kabale Renamed", "league_id": lid},
            headers=h,
        ).status_code
        == 200
    )
    assert client.delete("/api/admin/teams/" + str(tid), headers=h).status_code == 200
    assert client.delete("/api/admin/leagues/" + str(lid), headers=h).status_code == 200
    assert (
        client.put(
            "/api/admin/settings",
            json={
                "site_name": "PredictPro Uganda",
                "maintenance": True,
                "competition_codes": "pl,cl,el",
            },
            headers=h,
        ).status_code
        == 200
    )
    settings = client.get("/api/admin/settings", headers=h).json()
    assert settings["competition_codes"] == "PL,CL,EL"
    invalid_scope = client.put(
        "/api/admin/settings",
        json={
            "site_name": "PredictPro Uganda",
            "maintenance": True,
            "competition_codes": "ALL,PL",
        },
        headers=h,
    )
    assert invalid_scope.status_code == 422
    h, u = signup(client, "other")
    assert client.get("/api/matches").status_code == 503


def test_live_ingestion_and_filters(client, monkeypatch):
    from datetime import datetime, timezone

    h = login(client)
    monkeypatch.setenv("FOOTBALL_API_KEY", "test-api-key")
    monkeypatch.setenv("FOOTBALL_COMPETITIONS", "PL")
    future = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
    payload = {
        "competition": {"name": "Premier League", "area": {"name": "England"}},
        "matches": [
            {
                "id": 900001,
                "utcDate": future,
                "status": "TIMED",
                "homeTeam": {"id": 10001, "name": "Live Home"},
                "awayTeam": {"id": 10002, "name": "Live Away"},
                "score": {"fullTime": {"home": None, "away": None}},
            }
        ],
    }
    monkeypatch.setattr(
        "backend.services.football.fetch_competition", lambda *args, **kwargs: payload
    )
    assert client.post("/api/admin/sync", json={}, headers=h).json()["synced"] == 1
    assert client.post("/api/admin/sync", json={}, headers=h).json()["synced"] == 1
    rows = client.get("/api/matches?search=Live%20Home").json()["items"]
    assert len(rows) == 1 and rows[0]["source"] == "live" and rows[0]["eligible"]
    assert rows[0]["country"] == "England"
    hot = client.get("/api/predictions/top?date=" + future[:10]).json()
    assert len(hot["items"]) == 1
    assert hot["date"] == future[:10]
    next_matchday = client.get("/api/predictions/top").json()
    assert next_matchday["date"] == future[:10]
    assert len(next_matchday["items"]) == 1
    assert hot["items"][0]["best_market_probability"] > 0
    assert hot["items"][0]["best_market"]
    assert hot["items"][0]["recommendation"]["fair_odds"] >= 1.5
    assert hot["items"][0]["recommendation"]["selection"] != "Home win"
    assert hot["accumulator"]["available"] is False
    assert hot["accumulator"]["total_fair_odds"] is None
    assert abs(
        hot["items"][0]["best_market_fair_odds"]
        - 1 / hot["items"][0]["best_market_probability"]
    ) < 0.01
    markets = hot["items"][0]["markets"]
    assert markets["fair_odds"]["result"]["Home"] == round(
        1 / markets["result"]["Home"], 2
    )
    assert abs(markets["goals"]["over_2_5"] + markets["goals"]["under_2_5"] - 1) < 1e-9
    assert abs(markets["both_teams_to_score"]["yes"] + markets["both_teams_to_score"]["no"] - 1) < 1e-9
    assert client.get("/api/predictions/top?date=2000-01-01").json()["items"] == []
    tid = rows[0]["home_id"]
    lid = rows[0]["league_id"]
    assert len(client.get(f"/api/matches?team={tid}&league={lid}").json()["items"]) == 1
    assert client.get("/api/matches?date=" + future[:10]).json()["total"] >= 1


def test_games_to_watch_only_shows_accumulator_when_total_reaches_ten(client, db):
    league = League(name="Accumulator League", code="ACCUM", country="Uganda")
    db.add(league)
    db.flush()
    home = Team(name="Accumulator Home", league_id=league.id)
    away = Team(name="Accumulator Away", league_id=league.id)
    db.add_all([home, away])
    db.flush()
    kickoff = now() + timedelta(days=3)
    fixtures = [
        Match(
            league_id=league.id,
            home_id=home.id,
            away_id=away.id,
            kickoff=kickoff + timedelta(minutes=index),
            status="SCHEDULED",
            source="live",
        )
        for index in range(6)
    ]
    db.add_all(fixtures)
    db.commit()
    headers = login(client)

    response = client.get(
        "/api/predictions/top?date=" + kickoff.date().isoformat(),
        headers=headers,
    )
    result = response.json()

    assert response.status_code == 200
    assert len(result["items"]) == 6
    assert all(item["recommendation"]["fair_odds"] >= 1.5 for item in result["items"])
    assert result["accumulator"]["available"] is True
    assert result["accumulator"]["total_fair_odds"] >= 10.0
    combined = 1.0
    for item in result["items"]:
        combined *= item["best_market_fair_odds"]
    assert result["accumulator"]["total_fair_odds"] == round(combined, 2)


def test_all_competitions_discovers_provider_access(client, monkeypatch):
    from datetime import datetime, timezone

    h = login(client)
    monkeypatch.setenv("FOOTBALL_API_KEY", "test-api-key")
    monkeypatch.setenv("FOOTBALL_COMPETITIONS", "ALL")
    codes = ["PL", "CL", "EL"]
    monkeypatch.setattr(
        "backend.services.football.fetch_competitions",
        lambda key: {"competitions": [{"code": code} for code in codes]},
    )

    def competition_payload(code, key):
        index = codes.index(code)
        return {
            "competition": {
                "name": f"{code} League",
                "area": {"name": "Europe"},
            },
            "matches": [
                {
                    "id": 910000 + index,
                    "utcDate": (
                        datetime.now(timezone.utc) + timedelta(days=5)
                    ).isoformat(),
                    "status": "TIMED",
                    "homeTeam": {"id": 920000 + index * 2, "name": f"{code} Home"},
                    "awayTeam": {"id": 920001 + index * 2, "name": f"{code} Away"},
                    "score": {"fullTime": {"home": None, "away": None}},
                }
            ],
        }

    monkeypatch.setattr(
        "backend.services.football.fetch_competition", competition_payload
    )
    report = client.post("/api/admin/sync", json={}, headers=h).json()
    assert report["source"] == "live"
    assert report["competitions"] == codes
    assert report["synced"] == len(codes)
    imported_codes = {league["code"] for league in client.get("/api/catalog").json()["leagues"]}
    assert set(codes).issubset(imported_codes)


def test_live_failure_does_not_add_sample_data(client, monkeypatch):
    import httpx

    h = login(client)
    monkeypatch.setenv("FOOTBALL_API_KEY", "unavailable-key")
    monkeypatch.setenv("FOOTBALL_COMPETITIONS", "PL")

    def unavailable(*args, **kwargs):
        raise httpx.ConnectError("unreachable")

    monkeypatch.setattr("backend.services.football.fetch_competition", unavailable)
    before = client.get("/api/matches?status=ALL").json()["total"]
    result = client.post("/api/admin/sync", json={}, headers=h)
    assert result.status_code == 200 and result.json()["source"] == "unavailable"
    assert client.get("/api/matches?status=ALL").json()["total"] == before
