"""Ανάγνωση αγώνων και αποδόσεων από το δημόσιο API του ESPN."""
import concurrent.futures as cf
import datetime as dt
import json
import re
import urllib.request

LEAGUES_URL = "https://sports.core.api.espn.com/v2/sports/soccer/leagues?limit=1000"
SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard?dates={date}"
HEADERS = {"User-Agent": "odds-watch/1.0"}


def get_json(url, timeout=20):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def league_slugs():
    """Όλες οι διοργανώσεις ποδοσφαίρου του ESPN, μαζί με το 'all'."""
    data = get_json(LEAGUES_URL)
    slugs = []
    for item in data.get("items", []):
        m = re.search(r"leagues/([^?/]+)", item.get("$ref", ""))
        if m:
            slugs.append(m.group(1))
    return ["all"] + slugs


def american_to_decimal(a):
    """Αμερικάνικη απόδοση (+150 / -200) σε δεκαδική (2.5 / 1.5)."""
    try:
        a = float(str(a).replace("+", ""))
    except (TypeError, ValueError):
        return None
    if a == 0:
        return None
    return round(1 + a / 100, 3) if a > 0 else round(1 + 100 / abs(a), 3)


def _close(x):
    return ((x or {}).get("close") or {}).get("odds")


def parse_event(slug, league, event):
    c = event["competitions"][0]
    teams = {x["homeAway"]: x["team"]["displayName"] for x in c["competitors"]}
    odds = ((c.get("odds") or [None])[0]) or {}
    ml = odds.get("moneyline") or {}
    tot = odds.get("total") or {}
    draw = _close(ml.get("draw")) or (odds.get("drawOdds") or {}).get("moneyLine")
    kickoff = dt.datetime.fromisoformat(event["date"].replace("Z", "+00:00"))
    return {
        "id": str(event["id"]),
        "kickoff": kickoff.isoformat(),
        "slug": slug,
        "league": league,
        "home": teams.get("home"),
        "away": teams.get("away"),
        "state": c["status"]["type"]["state"],
        "h": american_to_decimal(_close(ml.get("home"))),
        "d": american_to_decimal(draw),
        "a": american_to_decimal(_close(ml.get("away"))),
        "line": odds.get("overUnder"),
        "over": american_to_decimal(_close(tot.get("over"))),
        "under": american_to_decimal(_close(tot.get("under"))),
        "provider": (odds.get("provider") or {}).get("name"),
    }


def _fetch(slug, dates):
    out = []
    for date in dates:
        try:
            data = get_json(SCOREBOARD_URL.format(slug=slug, date=date))
        except Exception:
            continue
        league = (data.get("leagues") or [{}])[0].get("name", slug)
        for event in data.get("events", []):
            try:
                out.append(parse_event(slug, league, event))
            except (KeyError, IndexError, ValueError):
                continue
    return out


def scan(slugs, dates, workers=16):
    """Σάρωση πολλών διοργανώσεων. Επιστρέφει ένα ματς ανά id
    (προτιμά τη συγκεκριμένη διοργάνωση από το 'all')."""
    matches = {}
    with cf.ThreadPoolExecutor(workers) as ex:
        for result in ex.map(lambda s: _fetch(s, dates), slugs):
            for m in result:
                if m["id"] not in matches or matches[m["id"]]["slug"] == "all":
                    matches[m["id"]] = m
    return list(matches.values())
