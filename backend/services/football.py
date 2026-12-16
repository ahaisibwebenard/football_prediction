import json
import os
import time
from datetime import datetime, timedelta
from sqlalchemy import or_, select
import httpx
from backend.models.entities import (
    League,
    Team,
    Match,
    Prediction,
    Follow,
    Notification,
    now,
)
from backend.services.prediction import get_prediction, evaluate


def notify_result(db, m):
    if m.status != "FINISHED":
        return
    evaluate(db, m)
    home, away = db.get(Team, m.home_id), db.get(Team, m.away_id)
    for follow in db.scalars(select(Follow).where(Follow.match_id == m.id)):
        if not db.scalar(
            select(Notification).where(
                Notification.user_id == follow.user_id, Notification.match_id == m.id
            )
        ):
            db.add(
                Notification(
                    user_id=follow.user_id,
                    match_id=m.id,
                    text=f"{home.name} {m.home_goals}–{m.away_goals} {away.name}: full time.",
                )
            )


def _provider_get_json(url, key):
    with httpx.Client(timeout=20) as client:
        response = client.get(url, headers={"X-Auth-Token": key})
        if response.status_code == 429:
            try:
                delay = float(response.headers.get("Retry-After", "60"))
            except ValueError:
                delay = 60
            time.sleep(max(1, delay))
            response = client.get(url, headers={"X-Auth-Token": key})
        response.raise_for_status()
        return response.json()


def fetch_competition(code, key):
    return _provider_get_json(
        f"https://api.football-data.org/v4/competitions/{code}/matches", key
    )


def fetch_competitions(key):
    return _provider_get_json("https://api.football-data.org/v4/competitions", key)


def record_sync_status(db, report):
    from backend.models.entities import Setting

    errors = report.get("errors", [])
    status = {
        "source": report.get("source", "unavailable"),
        "synced": report.get("synced", 0),
        "predictions_created": report.get("predictions_created", 0),
        "historical_predictions_created": report.get(
            "historical_predictions_created", 0
        ),
        "results_evaluated": report.get("results_evaluated", 0),
        "message": report.get("message", "Fixture sync finished."),
        "error_count": len(errors),
        "errors": errors[:5],
        "checked_at": now().isoformat(),
    }
    setting = db.get(Setting, "football_sync_status")
    if setting:
        setting.value = json.dumps(status)
    else:
        db.add(Setting(key="football_sync_status", value=json.dumps(status)))


def backfill_predictions(db):
    predictions_created = 0
    historical_predictions_created = 0
    results_evaluated = 0

    upcoming = list(
        db.scalars(
            select(Match)
            .outerjoin(Prediction, Prediction.match_id == Match.id)
            .where(
                Prediction.id.is_(None),
                Match.source != "sample",
                Match.status == "SCHEDULED",
                Match.kickoff > now(),
            )
            .order_by(Match.kickoff, Match.id)
        )
    )
    for match in upcoming:
        get_prediction(db, match)
        predictions_created += 1

    recent_finished = list(
        db.scalars(
            select(Match)
            .outerjoin(Prediction, Prediction.match_id == Match.id)
            .where(
                Match.source != "sample",
                Match.status == "FINISHED",
                Match.kickoff >= now() - timedelta(days=730),
                Match.home_goals.is_not(None),
                Match.away_goals.is_not(None),
                or_(Prediction.id.is_(None), Prediction.correct.is_(None)),
            )
            .order_by(Match.kickoff, Match.id)
        )
    )
    for match in recent_finished:
        prediction = db.scalar(
            select(Prediction).where(Prediction.match_id == match.id)
        )
        if prediction is None:
            prediction = get_prediction(db, match, retrospective=True)
            predictions_created += 1
            historical_predictions_created += 1
        if prediction.correct is None:
            evaluate(db, match)
            results_evaluated += 1

    return {
        "predictions_created": predictions_created,
        "historical_predictions_created": historical_predictions_created,
        "results_evaluated": results_evaluated,
    }


def _include_backfill(db, report):
    report.update(backfill_predictions(db))
    return report


def refresh(db):
    from backend.models.entities import Setting

    saved = db.get(Setting, "api_key")
    key = saved.value if saved else os.getenv("FOOTBALL_API_KEY", "")
    if not key:
        return _include_backfill(
            db,
            {
                "source": "unavailable",
                "synced": 0,
                "competitions": [],
                "errors": [],
                "message": "No football-data.org API key is configured. Existing fixtures were retained and checked for missing predictions; no demo fixtures were generated.",
            },
        )
    count = 0
    errors = []
    configured = db.get(Setting, "football_competitions")
    competition_scope = (
        configured.value
        if configured
        else os.getenv("FOOTBALL_COMPETITIONS", "ALL")
    ).strip()
    if competition_scope.upper() == "ALL":
        try:
            listing = fetch_competitions(key)
            if not isinstance(listing, dict):
                raise ValueError("Competition response is not an object.")
            available = listing.get("competitions")
            if not isinstance(available, list):
                raise ValueError("Competition list is missing.")
            codes = list(
                dict.fromkeys(
                    item["code"].strip().upper()
                    for item in available
                    if isinstance(item, dict)
                    and isinstance(item.get("code"), str)
                    and item["code"].strip().isalnum()
                )
            )
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            return _include_backfill(
                db,
                {
                    "source": "unavailable",
                    "synced": 0,
                    "competitions": [],
                    "errors": [
                        f"ALL: {type(exc).__name__}; check API plan, key and connectivity."
                    ],
                    "message": "Competition discovery failed; existing records were retained and checked for missing predictions.",
                },
            )
    else:
        codes = list(
            dict.fromkeys(
                code.strip().upper()
                for code in competition_scope.split(",")
                if code.strip()
            )
        )
    if not codes:
        return _include_backfill(
            db,
            {
                "source": "unavailable",
                "synced": 0,
                "competitions": [],
                "errors": [
                    "No competitions are available to the configured API key."
                ],
                "message": "No provider competitions were available; existing records were retained and checked for missing predictions.",
            },
        )
    for code in codes:
        if not code.isalnum():
            errors.append(f"{code}: invalid competition code.")
            continue
        try:
            data = fetch_competition(code, key)
            if not isinstance(data, dict):
                raise ValueError("Competition response is not an object.")
            competition = data.get("competition", {})
            if not isinstance(competition, dict):
                raise ValueError("Competition metadata is missing.")
            area = competition.get("area")
            country = area.get("name") if isinstance(area, dict) else None
            matches = data.get("matches", [])
            if not isinstance(matches, list):
                raise ValueError("Competition matches are not a list.")
            if any(not isinstance(row, dict) for row in matches):
                raise ValueError("Competition match is not an object.")
            league = db.scalar(select(League).where(League.code == code))
            if not league:
                league = League(
                    code=code,
                    name=competition.get("name", code),
                    country=country,
                )
                db.add(league)
                db.flush()
            elif country:
                league.country = country
            for row in sorted(matches, key=lambda r: r["utcDate"]):
                home_team, away_team = row.get("homeTeam"), row.get("awayTeam")
                if (
                    not isinstance(home_team, dict)
                    or not isinstance(away_team, dict)
                    or not home_team.get("id")
                    or not away_team.get("id")
                ):
                    continue
                teams = []
                for field in ("homeTeam", "awayTeam"):
                    item = row[field]
                    team = db.scalar(select(Team).where(Team.external_id == item["id"]))
                    if not team:
                        team = Team(
                            name=item["name"],
                            league_id=league.id,
                            external_id=item["id"],
                        )
                        db.add(team)
                        db.flush()
                    teams.append(team)
                kick = datetime.fromisoformat(
                    row["utcDate"].replace("Z", "+00:00")
                ).replace(tzinfo=None)
                status = row["status"]
                score_data = row.get("score") or {}
                if not isinstance(score_data, dict):
                    raise ValueError("Competition match score is not an object.")
                score = score_data.get("fullTime") or {}
                if not isinstance(score, dict):
                    raise ValueError("Competition full-time score is not an object.")
                if status in ("SCHEDULED", "TIMED"):
                    status = "SCHEDULED"
                elif status == "FINISHED":
                    if score.get("home") is None or score.get("away") is None:
                        continue
                elif status == "POSTPONED":
                    status = "POSTPONED"
                elif status == "CANCELLED":
                    status = "CANCELLED"
                else:
                    continue  # Do not mislabel in-play, suspended or unknown states.
                m = db.scalar(select(Match).where(Match.external_id == row["id"]))
                if not m:
                    m = Match(
                        external_id=row["id"],
                        league_id=league.id,
                        home_id=teams[0].id,
                        away_id=teams[1].id,
                        kickoff=kick,
                        source="live",
                    )
                    db.add(m)
                m.status = status
                m.kickoff = kick
                m.home_goals = score.get("home") if status == "FINISHED" else None
                m.away_goals = score.get("away") if status == "FINISHED" else None
                db.flush()
                notify_result(db, m)
                count += 1
            db.commit()
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            db.rollback()
            errors.append(
                f"{code}: {type(exc).__name__}; check API plan, key and connectivity."
            )
    return _include_backfill(
        db,
        {
            "source": "live" if count or not errors else "unavailable",
            "synced": count,
            "competitions": codes,
            "errors": errors,
            "message": "Live sync complete."
            if count
            else "No new live matches returned by the provider; existing records were checked for missing predictions."
            if not errors
            else "Live sync failed. Existing records were retained and checked for missing predictions; no demo fixtures were created.",
        },
    )
