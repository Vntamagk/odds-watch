import datetime as dt
import unittest

from odds_watch import alerts, config, espn, journal, model


def match(**kw):
    m = {"id": "1", "kickoff": "2026-12-04T20:00:00+00:00", "slug": "eng.1", "league": "Premier League",
         "home": "Tottenham Hotspur", "away": "Fulham", "state": "pre",
         "h": 1.80, "d": 3.80, "a": 4.60, "provider": "DraftKings"}
    m.update(kw)
    return m


class TestOdds(unittest.TestCase):
    def test_american_to_decimal(self):
        self.assertEqual(espn.american_to_decimal("+195"), 2.95)
        self.assertEqual(espn.american_to_decimal(-200), 1.5)
        self.assertIsNone(espn.american_to_decimal(None))
        self.assertIsNone(espn.american_to_decimal("EVEN"))

    def test_no_vig_sums_to_one(self):
        p, margin = model.no_vig([2.0, 3.5, 4.0])
        self.assertAlmostEqual(sum(p), 1.0)
        self.assertAlmostEqual(margin, 1 / 2 + 1 / 3.5 + 1 / 4 - 1)

    def test_season_code(self):
        self.assertEqual(model.season_code(dt.date(2026, 12, 3)), "2627")
        self.assertEqual(model.season_code(dt.date(2027, 3, 1)), "2627")
        self.assertEqual(model.season_code(dt.date(2099, 8, 1)), "9900")


class TestPoisson(unittest.TestCase):
    def test_probabilities_sum_to_one(self):
        p = model.probs_1x2(1.5, 1.1)
        self.assertAlmostEqual(sum(p), 1.0)
        self.assertGreater(p[0], p[2])

    def test_team_matching(self):
        teams = {"Tottenham", "Fulham", "Man United", "Nott'm Forest", "Ath Madrid"}
        self.assertEqual(model.match_team("Tottenham Hotspur", teams), "Tottenham")
        self.assertEqual(model.match_team("Manchester United", teams), "Man United")
        self.assertEqual(model.match_team("Atlético Madrid", teams), "Ath Madrid")
        self.assertEqual(model.match_team("Fulham FC", teams), "Fulham")
        self.assertIsNone(model.match_team("Real Zaragoza", teams))

    def test_evaluate_and_exclusions(self):
        n = config.POISSON_MIN_GAMES
        rows = [["Tottenham", "Fulham", 2, 0]] * n + [["Fulham", "Tottenham", 1, 1]] * n
        ev = model.evaluate(match(), rows)
        self.assertEqual(ev["teams"], ("Tottenham", "Fulham"))
        self.assertAlmostEqual(sum(ev["blend"]), 1.0)
        few = model.evaluate(match(), rows[:n - 1] + rows[n:2 * n - 1])
        self.assertIn("λίγοι αγώνες", few["excluded"])


class TestAlerts(unittest.TestCase):
    def test_move_alert_once_then_rebaseline(self):
        base = {}
        self.assertEqual(alerts.detect_moves([match(a=4.60)], base, "2026-12-03T10:00:00+00:00"), [])
        msgs = alerts.detect_moves([match(a=4.10)], base, "2026-12-03T10:30:00+00:00")
        self.assertEqual(len(msgs), 1)
        self.assertIn("4.60 → 4.10", msgs[0])
        self.assertEqual(alerts.detect_moves([match(a=4.05)], base, "2026-12-03T11:00:00+00:00"), [])

    def test_small_move_no_alert(self):
        base = {}
        alerts.detect_moves([match(a=4.60)], base, "t0")
        self.assertEqual(alerts.detect_moves([match(a=4.40)], base, "2026-12-03T10:30:00+00:00"), [])

    def test_names_are_escaped(self):
        base = {}
        m = match(home="Brighton & Hove Albion")
        alerts.detect_moves([m], base, "2026-12-03T10:00:00+00:00")
        msg = alerts.detect_moves([match(home="Brighton & Hove Albion", h=1.5)], base, "2026-12-03T10:30:00+00:00")
        self.assertIn("Brighton &amp; Hove Albion", msg[0])

    def test_value_sent_once(self):
        ev = {"pick": 2, "odds": 4.6, "edge": 0.088, "excluded": [], "model": [0.43, 0.31, 0.27],
              "market": [0.54, 0.25, 0.21], "blend": [0.48, 0.28, 0.239], "lambda": (1.14, 0.83),
              "games": (6, 6), "min_odds": 4.25}
        sent = {}
        self.assertIsNotNone(alerts.detect_value(match(), ev, sent))
        self.assertIsNone(alerts.detect_value(match(), ev, sent))
        self.assertIsNone(alerts.detect_value(match(), dict(ev, excluded=["x"]), {}))
        self.assertIsNone(alerts.detect_value(match(), dict(ev, edge=config.VALUE_MIN_EDGE / 2), {}))


EV = {"pick": 2, "odds": 4.6, "edge": 0.088, "min_odds": 4.39}
T0 = "2026-12-03T10:00:00+00:00"


class TestJournal(unittest.TestCase):
    def test_confirm_reject_and_no_repeat(self):
        log = {}
        journal.record(log, match(), EV, T0)
        self.assertEqual(journal.track(log, [match(a=4.55)], T0), [])        # −1%: τίποτα
        msgs = journal.track(log, [match(a=4.40)], T0)                        # −4%: επιβεβαίωση
        self.assertEqual(len(msgs), 1)
        self.assertIn("Επιβεβαίωση", msgs[0])
        self.assertEqual(journal.track(log, [match(a=4.30)], T0), [])        # ίδιο σήμα: όχι ξανά
        msgs = journal.track(log, [match(a=4.80)], T0)                        # +4%: διαφωνία
        self.assertIn("διαφωνεί", msgs[0])
        self.assertEqual(log["1:2"]["signal"], journal.REJECTED)

    def test_record_keeps_first_alert(self):
        log = {}
        journal.record(log, match(), EV, T0)
        journal.record(log, match(), dict(EV, odds=5.0, edge=0.12), T0)
        self.assertEqual(log["1:2"]["odds"], 4.6)

    def test_closing_and_clv(self):
        log = {}
        journal.record(log, match(), EV, T0)
        journal.track(log, [match(a=4.00)], T0)
        journal.close(log, dt.datetime(2026, 12, 4, 19, 0, tzinfo=dt.timezone.utc))  # πριν τη σέντρα
        self.assertIsNone(log["1:2"]["closing"])
        after = dt.datetime(2026, 12, 4, 21, 0, tzinfo=dt.timezone.utc)
        journal.close(log, after)
        self.assertEqual(log["1:2"]["closing"], 4.00)
        self.assertAlmostEqual(log["1:2"]["clv"], 0.15)
        text = journal.report(log, after)
        self.assertIn("μέσο CLV +15.0%", text)
        self.assertIn("Επιβεβαιωμένα: 1", text)

    def test_report_once_per_week(self):
        state = {}
        monday = dt.datetime(2026, 12, 7, 9, 0, tzinfo=dt.timezone.utc)  # 11:00 Αθήνα
        self.assertFalse(journal.report_due(state, monday - dt.timedelta(hours=2)))  # 09:00 Αθήνα
        self.assertTrue(journal.report_due(state, monday))
        self.assertFalse(journal.report_due(state, monday + dt.timedelta(minutes=15)))
        self.assertFalse(journal.report_due({}, monday + dt.timedelta(days=1)))

    def test_prune_keeps_two_weeks(self):
        log = {"a": {"kickoff": "2026-12-01T20:00:00+00:00"}, "b": {"kickoff": "2026-11-10T20:00:00+00:00"}}
        kept = journal.prune(log, dt.datetime(2026, 12, 7, tzinfo=dt.timezone.utc))
        self.assertEqual(list(kept), ["a"])


if __name__ == "__main__":
    unittest.main()
