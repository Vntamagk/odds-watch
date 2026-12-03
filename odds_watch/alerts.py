"""Εντοπισμός ειδοποιήσεων: κινήσεις αποδόσεων και value από το μοντέλο."""
import datetime as dt
import html
from zoneinfo import ZoneInfo

from . import config
from .model import no_vig

ATHENS = ZoneInfo("Europe/Athens")
SELECTIONS = ("1", "X", "2")


def when(match):
    t = dt.datetime.fromisoformat(match["kickoff"]).astimezone(ATHENS)
    return t.strftime("%H:%M %d/%m")


def esc(s):
    return html.escape(s or "")


def header(match):
    return f"{esc(match['home'])} - {esc(match['away'])}\n{esc(match['league'])} · {when(match)}"


def label(match, i):
    return ["1 (" + esc(match["home"]) + ")", "X (ισοπαλία)", "2 (" + esc(match["away"]) + ")"][i]


def detect_moves(matches, baselines, now_iso):
    """Ελέγχει κάθε επιλογή 1X2 απέναντι στην τιμή αναφοράς της.
    Ενημερώνει το baselines επιτόπου και επιστρέφει λίστα μηνυμάτων."""
    messages = []
    for m in matches:
        odds = [m["h"], m["d"], m["a"]]
        if not all(odds):
            continue
        fair, _ = no_vig(odds)
        for i, sel in enumerate(SELECTIONS):
            key = f"{m['id']}:{sel}"
            cur = odds[i]
            base = baselines.get(key)
            if base is None:
                baselines[key] = {"odds": cur, "since": now_iso, "kickoff": m["kickoff"]}
                continue
            drop = 1 - cur / base["odds"]
            if cur > base["odds"]:
                # Η απόδοση ανέβηκε: η νέα τιμή γίνεται η αναφορά μας.
                baselines[key] = {"odds": cur, "since": now_iso, "kickoff": m["kickoff"]}
                continue
            if drop >= config.MOVE_THRESHOLD and config.MOVE_MIN_ODDS <= base["odds"] <= config.MOVE_MAX_ODDS:
                target = (1 + config.MOVE_TARGET_EDGE) / fair[i]
                since = dt.datetime.fromisoformat(base["since"]).astimezone(ATHENS).strftime("%H:%M %d/%m")
                messages.append(
                    f"📉 <b>Κίνηση απόδοσης</b>\n"
                    f"{header(m)}\n"
                    f"Επιλογή: {label(m, i)}\n"
                    f"{base['odds']:.2f} → {cur:.2f} (−{drop:.0%}) από τις {since} ({m.get('provider') or 'αγορά'})\n"
                    f"Κοίτα τώρα τη Stoiximan: αν δίνει ακόμα ≥ {target:.2f}, δεν έχει προλάβει την κίνηση."
                )
                baselines[key] = {"odds": cur, "since": now_iso, "kickoff": m["kickoff"]}
    return messages


def value_message(m, ev):
    i = ev["pick"]
    strong = ev["edge"] >= config.VALUE_STRONG_EDGE
    lh, la = ev["lambda"]
    nh, na = ev["games"]
    return (
        f"📊 <b>Value (Poisson){' · ισχυρό' if strong else ''}</b>\n"
        f"{header(m)}\n"
        f"Επιλογή: {label(m, i)} @{ev['odds']:.2f} ({m.get('provider') or 'αγορά'})\n"
        f"Μοντέλο {ev['model'][i]:.0%} / αγορά {ev['market'][i]:.0%} → μίξη {ev['blend'][i]:.1%}, edge {ev['edge']:+.1%}\n"
        f"λ {lh:.2f}–{la:.2f}, αγώνες {nh}/{na}\n"
        f"Ελάχιστη απόδοση: {ev['min_odds']:.2f}"
    )


def qualifies(ev):
    """True αν η αξιολόγηση περνάει όλα τα όρια του επιπέδου 1."""
    return bool(ev) and not ev["excluded"] and ev["edge"] >= config.VALUE_MIN_EDGE \
        and config.VALUE_MIN_ODDS <= ev["odds"] <= config.VALUE_MAX_ODDS


def detect_value(m, ev, sent):
    """Επιστρέφει μήνυμα αν το ματς έχει value που δεν έχουμε ήδη στείλει."""
    if not qualifies(ev):
        return None
    key = f"{m['id']}:{SELECTIONS[ev['pick']]}"
    prev = sent.get(key)
    if prev is not None and ev["edge"] < prev["edge"] + config.VALUE_RESEND_EDGE_STEP:
        return None
    sent[key] = {"edge": ev["edge"], "kickoff": m["kickoff"]}
    return value_message(m, ev)
