"""Μοντέλο Poisson με ιστορικό από το football-data.co.uk."""
import csv
import difflib
import io
import math
import unicodedata
import urllib.request

from . import config

HISTORY_URL = "https://www.football-data.co.uk/mmz4281/{season}/{code}.csv"

# ESPN όνομα -> football-data όνομα, για όσα δεν βρίσκει μόνο του το difflib.
ALIASES = {
    "manchester united": "Man United", "manchester city": "Man City",
    "nottingham forest": "Nott'm Forest", "wolverhampton wanderers": "Wolves",
    "tottenham hotspur": "Tottenham", "brighton & hove albion": "Brighton",
    "west ham united": "West Ham", "newcastle united": "Newcastle",
    "leeds united": "Leeds", "sheffield united": "Sheffield United",
    "atletico madrid": "Ath Madrid", "athletic club": "Ath Bilbao",
    "real sociedad": "Sociedad", "real betis": "Betis", "rayo vallecano": "Vallecano",
    "espanyol": "Espanol", "celta vigo": "Celta",
    "internazionale": "Inter", "ac milan": "Milan", "hellas verona": "Verona",
    "borussia dortmund": "Dortmund", "bayer leverkusen": "Leverkusen",
    "borussia monchengladbach": "M'gladbach", "eintracht frankfurt": "Ein Frankfurt",
    "1. fc koln": "FC Koln", "paris saint-germain": "Paris SG",
    "heart of midlothian": "Hearts", "sporting cp": "Sp Lisbon", "sc braga": "Sp Braga",
    "olympiacos": "Olympiakos", "paok salonika": "PAOK", "aek athens": "AEK",
}

_DROP = {"fc", "afc", "cf", "sc", "cd", "ud", "ac", "ss", "sv", "fk"}


def season_code(today):
    """Η σεζόν ξεκινά τον Ιούλιο: Δεκέμβριος 2026 -> '2627'."""
    y = today.year % 100
    return f"{y:02d}{(y + 1) % 100:02d}" if today.month >= 7 else f"{(y - 1) % 100:02d}{y:02d}"


def fetch_history(code, season):
    """Αγώνες της σεζόν: λίστα από (γηπεδούχος, φιλοξενούμενος, γκολ γ., γκολ φ.)."""
    req = urllib.request.Request(HISTORY_URL.format(season=season, code=code),
                                 headers={"User-Agent": "odds-watch/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:  # ακολουθεί και redirects
        text = r.read().decode("utf-8-sig", "replace")
    rows = []
    for row in csv.DictReader(io.StringIO(text)):
        try:
            rows.append([row["HomeTeam"], row["AwayTeam"], int(row["FTHG"]), int(row["FTAG"])])
        except (KeyError, ValueError, TypeError):
            continue
    return rows


def _norm(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = s.replace(".", " ").replace("'", "")
    return " ".join(w for w in s.split() if w not in _DROP)


def match_team(name, teams):
    """Βρίσκει το όνομα της ομάδας στο football-data (ή None)."""
    key = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    if key in ALIASES and ALIASES[key] in teams:
        return ALIASES[key]
    normed = {_norm(t): t for t in teams}
    hit = difflib.get_close_matches(_norm(name), list(normed), n=1, cutoff=0.6)
    return normed[hit[0]] if hit else None


def poisson_pmf(k, lam):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def probs_1x2(lh, la, max_goals=10):
    ph = [poisson_pmf(i, lh) for i in range(max_goals + 1)]
    pa = [poisson_pmf(j, la) for j in range(max_goals + 1)]
    p1 = sum(ph[i] * pa[j] for i in range(len(ph)) for j in range(i))
    px = sum(ph[i] * pa[i] for i in range(len(ph)))
    total = sum(ph) * sum(pa)
    p1, px = p1 / total, px / total
    return p1, px, 1 - p1 - px


def expected_goals(rows, home, away, k=config.POISSON_SHRINK_K):
    """Αναμενόμενα γκολ (λ) γηπεδούχου/φιλοξενούμενου, με συρρίκνωση k αγώνων
    προς τον μέσο όρο του πρωταθλήματος. Επιστρέφει (λh, λa, αγώνες εντός, αγώνες εκτός)."""
    if not rows:
        return None
    mh = sum(r[2] for r in rows) / len(rows)
    ma = sum(r[3] for r in rows) / len(rows)
    hh = [r for r in rows if r[0] == home]
    aa = [r for r in rows if r[1] == away]
    h_for, h_against = sum(r[2] for r in hh), sum(r[3] for r in hh)
    a_for, a_against = sum(r[3] for r in aa), sum(r[2] for r in aa)
    att_h = (h_for + k * mh) / (len(hh) + k) / mh
    def_a = (a_against + k * mh) / (len(aa) + k) / mh
    att_a = (a_for + k * ma) / (len(aa) + k) / ma
    def_h = (h_against + k * ma) / (len(hh) + k) / ma
    return mh * att_h * def_a, ma * att_a * def_h, len(hh), len(aa)


def no_vig(odds):
    inv = [1 / o for o in odds]
    s = sum(inv)
    return [x / s for x in inv], s - 1


def evaluate(match, rows):
    """Αξιολόγηση 1X2 ενός ματς. Επιστρέφει dict ή None αν δεν αξιολογείται."""
    odds = [match["h"], match["d"], match["a"]]
    if not all(odds):
        return None
    teams = {r[0] for r in rows} | {r[1] for r in rows}
    th, ta = match_team(match["home"], teams), match_team(match["away"], teams)
    if not th or not ta or th == ta:
        return None
    xg = expected_goals(rows, th, ta)
    if not xg:
        return None
    lh, la, nh, na = xg
    market, margin = no_vig(odds)
    model = probs_1x2(lh, la)
    w = config.POISSON_BLEND
    blend = [w * m + (1 - w) * q for m, q in zip(model, market)]
    edges = [p * o - 1 for p, o in zip(blend, odds)]
    i = max(range(3), key=lambda j: edges[j])
    deviation = max(abs(m - q) for m, q in zip(model, market))
    reasons = []
    if nh < config.POISSON_MIN_GAMES or na < config.POISSON_MIN_GAMES:
        reasons.append("λίγοι αγώνες")
    if deviation > config.POISSON_MAX_DEVIATION:
        reasons.append("μεγάλη απόκλιση από την αγορά")
    if not (config.MARGIN_MIN <= margin <= config.MARGIN_MAX):
        reasons.append("περιθώριο εκτός ορίων")
    return {
        "teams": (th, ta), "lambda": (lh, la), "games": (nh, na),
        "model": model, "market": market, "blend": blend, "margin": margin,
        "pick": i, "odds": odds[i], "edge": edges[i], "min_odds": (1 + config.VALUE_MIN_EDGE) / blend[i],
        "excluded": reasons,
    }
