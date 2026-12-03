"""Ένα run του odds-watch: σάρωση, σύγκριση με το προηγούμενο run, ειδοποιήσεις."""
import datetime as dt
import json
import os
import pathlib
import sys

from . import alerts, config, espn, model, notify

STATE_FILE = pathlib.Path(os.environ.get("ODDS_WATCH_STATE", "state/state.json"))


def load_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False))


def prune(entries, now):
    """Πετάει εγγραφές για ματς που ξεκίνησαν πάνω από μία μέρα πριν."""
    cutoff = now - dt.timedelta(days=1)
    return {k: v for k, v in entries.items() if dt.datetime.fromisoformat(v["kickoff"]) > cutoff}


def history(state, code, season, today):
    """Ιστορικό σεζόν από το football-data, μία φορά τη μέρα (cache στο state)."""
    cache = state.setdefault("history", {})
    entry = cache.get(code)
    if entry and entry["date"] == today:
        return entry["rows"]
    try:
        rows = model.fetch_history(code, season)
    except Exception as e:
        print(f"football-data {code}: {e}")
        return entry["rows"] if entry else []
    cache[code] = {"date": today, "rows": rows}
    return rows


def run(now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    today = now.astimezone(alerts.ATHENS).date().isoformat()
    state = load_state()

    # Μία φορά τη μέρα: πλήρης σάρωση για να βρούμε ποιες διοργανώσεις έχουν ματς.
    dates = sorted({(now + dt.timedelta(days=d)).strftime("%Y%m%d") for d in range(3)})
    if state.get("slugs_date") != today:
        slugs = espn.league_slugs()
        found = espn.scan(slugs, dates)
        state["active_slugs"] = sorted({m["slug"] for m in found} | {"all"})
        state["slugs_date"] = today
        matches = found
    else:
        matches = espn.scan(state.get("active_slugs", ["all"]), dates)

    horizon = now + dt.timedelta(hours=config.HORIZON_HOURS)
    upcoming = [m for m in matches
                if m["state"] == "pre" and m["h"]
                and now < dt.datetime.fromisoformat(m["kickoff"]) <= horizon]
    baselines = prune(state.get("baselines", {}), now)
    sent = prune(state.get("value_sent", {}), now)
    messages = alerts.detect_moves(upcoming, baselines, now.isoformat())

    season = model.season_code(now.date())
    evaluated = 0
    for m in upcoming:
        code = config.FOOTBALL_DATA.get(m["slug"])
        if not code:
            continue
        rows = history(state, code, season, today)
        ev = model.evaluate(m, rows) if rows else None
        evaluated += ev is not None
        msg = alerts.detect_value(m, ev, sent)
        if msg:
            messages.append(msg)

    state["baselines"], state["value_sent"] = baselines, sent
    state["last_run"] = now.isoformat()
    save_state(state)
    delivered = notify.send(messages)

    summary = (f"Ματς με αποδόσεις στις επόμενες {config.HORIZON_HOURS} ώρες: {len(upcoming)}\n"
               f"Αξιολογήθηκαν με Poisson: {evaluated}\n"
               f"Ειδοποιήσεις: {len(messages)} (μηνύματα Telegram: {delivered})")
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(summary.replace("\n", "  \n") + "\n")
    return messages


if __name__ == "__main__":
    run()
    sys.exit(0)
