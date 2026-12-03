"""Επίπεδα 2 και 3 του φίλτρου: επιβεβαίωση από την αγορά και μέτρηση CLV.

Κάθε ειδοποίηση value γράφεται στο ημερολόγιο (journal). Σε κάθε run:
- ενημερώνεται η τρέχουσα απόδοση της επιλογής και στέλνεται «✅ επιβεβαίωση»
  ή «❌ η αγορά διαφωνεί» όταν κινηθεί ≥ CONFIRM_MOVE,
- μόλις ξεκινήσει το ματς, η τελευταία απόδοση πριν τη σέντρα κρατιέται ως
  απόδοση κλεισίματος και υπολογίζεται το CLV,
- μία φορά την εβδομάδα στέλνεται αναφορά με το CLV ανά κατηγορία.
"""
import datetime as dt

from . import config
from .alerts import ATHENS, SELECTIONS, header, label, esc

CONFIRMED, REJECTED, NEUTRAL = "confirmed", "rejected", "neutral"


def record(journal, m, ev, now_iso):
    """Καταγράφει μια ειδοποίηση value. Μια επανάληψη για το ίδιο ματς δεν
    αλλάζει την αρχική απόδοση, ώστε το CLV να μετράει την πρώτη ειδοποίηση."""
    key = f"{m['id']}:{SELECTIONS[ev['pick']]}"
    if key in journal:
        return
    journal[key] = {
        "home": m["home"], "away": m["away"], "league": m["league"], "slug": m["slug"],
        "kickoff": m["kickoff"], "pick": ev["pick"], "alerted_at": now_iso,
        "odds": ev["odds"], "edge": round(ev["edge"], 4), "min_odds": round(ev["min_odds"], 3),
        "strong": ev["edge"] >= config.VALUE_STRONG_EDGE,
        "last_odds": ev["odds"], "last_seen": now_iso,
        "signal": NEUTRAL, "closing": None,
    }


def _signal_message(e, status):
    m = {"home": e["home"], "away": e["away"], "league": e["league"], "kickoff": e["kickoff"]}
    change = e["last_odds"] / e["odds"] - 1
    move = f"{e['odds']:.2f} → {e['last_odds']:.2f} ({change:+.0%})"
    if status == CONFIRMED:
        return (f"✅ <b>Επιβεβαίωση value</b>\n{header(m)}\n"
                f"Επιλογή: {label(m, e['pick'])}\n"
                f"Απόδοση από την ειδοποίηση: {move}\n"
                f"Η αγορά κινείται προς την επιλογή μας. Αξίζει αν η Stoiximan δίνει ακόμα ≥ {e['min_odds']:.2f}.")
    return (f"❌ <b>Η αγορά διαφωνεί</b>\n{header(m)}\n"
            f"Επιλογή: {label(m, e['pick'])}\n"
            f"Απόδοση από την ειδοποίηση: {move}\n"
            f"Η απόδοση ανεβαίνει, δηλαδή τα χρήματα πάνε αντίθετα. Αγνόησε αυτή την ειδοποίηση.")


def track(journal, upcoming, now_iso):
    """Ενημερώνει τις αποδόσεις των ειδοποιήσεων και επιστρέφει μηνύματα
    όταν αλλάζει το σήμα της αγοράς."""
    by_id = {m["id"]: m for m in upcoming}
    messages = []
    for key, e in journal.items():
        if e["closing"] is not None:
            continue
        m = by_id.get(key.split(":")[0])
        if not m:
            continue
        cur = [m["h"], m["d"], m["a"]][e["pick"]]
        if not cur:
            continue
        e["last_odds"], e["last_seen"] = cur, now_iso
        change = cur / e["odds"] - 1
        if change <= -config.CONFIRM_MOVE:
            status = CONFIRMED
        elif change >= config.CONFIRM_MOVE:
            status = REJECTED
        else:
            continue  # μικρές κινήσεις δεν αλλάζουν το σήμα που έχουμε ήδη δώσει
        if status != e["signal"]:
            e["signal"] = status
            messages.append(_signal_message(e, status))
    return messages


def close(journal, now):
    """Για ματς που ξεκίνησαν: η τελευταία απόδοση πριν τη σέντρα είναι η απόδοση κλεισίματος."""
    for e in journal.values():
        if e["closing"] is None and dt.datetime.fromisoformat(e["kickoff"]) <= now:
            e["closing"] = e["last_odds"]
            e["clv"] = round(e["odds"] / e["closing"] - 1, 4)


def prune(journal, now):
    cutoff = now - dt.timedelta(days=config.JOURNAL_DAYS)
    return {k: v for k, v in journal.items() if dt.datetime.fromisoformat(v["kickoff"]) > cutoff}


def _line(name, entries):
    n = len(entries)
    if not n:
        return f"· {name}: —"
    avg = sum(e["clv"] for e in entries) / n
    pos = sum(e["clv"] > 0 for e in entries) / n
    note = "" if n >= config.REPORT_MIN_SAMPLE else " (λίγα δείγματα)"
    return f"· {name}: {n} · μέσο CLV {avg:+.1%} · θετικό {pos:.0%}{note}"


def report(journal, now):
    """Κείμενο της αναφοράς για ματς των τελευταίων 7 ημερών με απόδοση κλεισίματος."""
    since = now - dt.timedelta(days=7)
    done = [e for e in journal.values()
            if e["closing"] is not None and since < dt.datetime.fromisoformat(e["kickoff"]) <= now]
    start = since.astimezone(ATHENS).strftime("%d/%m")
    end = now.astimezone(ATHENS).strftime("%d/%m")
    lines = [f"📈 <b>Εβδομαδιαία αναφορά value ({start}–{end})</b>"]
    if not done:
        lines.append("Δεν υπάρχουν ακόμα ειδοποιήσεις με απόδοση κλεισίματος.")
        return "\n".join(lines)
    lines.append(_line("Όλες", done))
    lines.append("")
    lines.append("<b>Ανά δύναμη</b>")
    lines.append(_line(f"Ισχυρά (≥{config.VALUE_STRONG_EDGE:.0%})", [e for e in done if e["strong"]]))
    lines.append(_line("Απλά", [e for e in done if not e["strong"]]))
    lines.append("")
    lines.append("<b>Ανά σήμα αγοράς</b>")
    lines.append(_line("✅ Επιβεβαιωμένα", [e for e in done if e["signal"] == CONFIRMED]))
    lines.append(_line("❌ Αγορά διαφωνεί", [e for e in done if e["signal"] == REJECTED]))
    lines.append(_line("Χωρίς σήμα", [e for e in done if e["signal"] == NEUTRAL]))
    lines.append("")
    lines.append("<b>Ανά πρωτάθλημα</b>")
    leagues = {}
    for e in done:
        leagues.setdefault(e["league"], []).append(e)
    for name, es in sorted(leagues.items(), key=lambda kv: -len(kv[1])):
        lines.append(_line(esc(name), es))
    lines.append("")
    lines.append("Κρατάμε μόνο κατηγορίες με θετικό μέσο CLV και "
                 f"τουλάχιστον {config.REPORT_MIN_SAMPLE} ειδοποιήσεις. Οι υπόλοιπες είναι θόρυβος.")
    return "\n".join(lines)


def report_due(state, now):
    """True μία φορά την εβδομάδα (Δευτέρα μετά τις 10:00 ώρα Αθήνας)."""
    local = now.astimezone(ATHENS)
    week = f"{local.isocalendar()[0]}-W{local.isocalendar()[1]:02d}"
    if local.weekday() != config.REPORT_WEEKDAY or local.hour < config.REPORT_HOUR:
        return False
    if state.get("report_week") == week:
        return False
    state["report_week"] = week
    return True
