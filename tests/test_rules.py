"""Tester for reglene i appen: hva som teller som økt, anslag, belastning, planens kontroll,
sykdom, turer, oppvarming og egne målinger.

Kjør:  .venv/bin/python -m unittest discover tests

Hver test får en tom database i en midlertidig mappe (DATA_DIR settes før appen importeres),
så den ekte databasen aldri røres. Ingen kall til Claude.
"""

import json
import os
import tempfile
import unittest
from datetime import date

_tmp = tempfile.mkdtemp(prefix="treningsapp-test-")
os.environ["DATA_DIR"] = _tmp
os.environ["ANTHROPIC_API_KEY"] = ""

from app import activity, chat, db, endurance, highlights, load, nohang, planning, progression, review, titles, treadmill  # noqa: E402

TODAY = date(2026, 11, 25)  # en onsdag; uka starter mandag 23.11


class Base(unittest.TestCase):
    def setUp(self):
        if db.DB_PATH.exists():
            db.DB_PATH.unlink()
        db.init_db()
        with db.connect() as conn:
            conn.execute("INSERT INTO users (id, email, password_hash) VALUES (1, 't@t', 'x')")
        self._user = db.as_user(1)
        self._user.__enter__()

    def tearDown(self):
        self._user.__exit__(None, None, None)

    def session(self, day, type_, minutes=None, **extra):
        return db.save_session({"date": day, "type": type_, "title": extra.pop("title", type_),
                                "duration_min": minutes, "exercises": extra.pop("exercises", []), **extra})

    def week(self, key):
        return next(a for a in activity.overview(TODAY) if a["key"] == key)["weeks"][-1]


class TestDuration(Base):
    def test_minutes_from_sets(self):
        self.assertEqual(db.minutes_from_sets([{"sets": 6}, {"sets": 3}]), 37)
        self.assertEqual(db.minutes_from_sets([{"sets": None}]), 13)  # rad uten sett = 1 sett

    def test_fingerboard_without_time_gets_estimate(self):
        sid = self.session("2026-11-24", "fingerbrett", exercises=[{"name": "Hang", "sets": 6}])
        self.assertEqual(db.get_session(sid)["duration_min"], 28)

    def test_given_time_is_kept(self):
        sid = self.session("2026-11-24", "fingerbrett", 50, exercises=[{"name": "Hang", "sets": 6}])
        self.assertEqual(db.get_session(sid)["duration_min"], 50)


class TestActivity(Base):
    def test_fingerboard_counts_under_climbing(self):
        self.session("2026-11-23", "klatring", 90)
        self.session("2026-11-24", "fingerbrett", 15)  # bare tid
        self.session("2026-11-25", "fingerbrett", 45)  # egen økt (minst 20 min)
        w = self.week("klatring")
        self.assertEqual((w["sessions"], w["minutes"]), (2, 150))

    def test_no_hangs_not_in_climbing(self):
        self.session("2026-11-23", "klatring", 60)
        self.session("2026-11-24", "vedlikehold", 10)
        self.assertEqual(self.week("klatring")["minutes"], 60)
        self.assertEqual((self.week("totalt")["sessions"], self.week("totalt")["minutes"]), (1, 70))  # no hangs: bare tid


class TestFingerSessions(Base):
    def test_total_counts_climbing_board_and_no_hangs(self):
        for d, t in [("2026-11-23", "klatring"), ("2026-11-24", "vedlikehold"), ("2026-11-24", "fingerbrett"),
                     ("2026-11-25", "løping"), ("2026-11-25", "styrke")]:
            self.session(d, t, 30)
        week = endurance.overview(TODAY)["weeks"][-1]
        # mandag klatring = 1; tirsdag no hangs + fingerbrett uten klokkeslett = 1 (samme dag); løping/styrke = 0
        self.assertEqual(week["finger_total_count"], 2)
        self.assertEqual(endurance.summary(TODAY)["finger_total"], 2)

    def test_six_hour_windows(self):
        w = endurance.finger_windows
        day = lambda *times: [{"date": "2026-11-24", "type": "klatring", "start_time": t} for t in times]
        self.assertEqual(w(day("17:00", "18:00")), 1)           # fingerbrett som oppvarming + klatring
        self.assertEqual(w(day("07:00", "19:00")), 2)           # no hangs om morgenen, klatring om kvelden
        self.assertEqual(w(day("07:00", "11:00", "13:30")), 2)  # nytt vindu først 6 t etter starten av forrige
        self.assertEqual(w(day(None, None)), 1)                 # uten klokkeslett: én per dag
        self.assertEqual(w(day(None, "07:00", "19:00")), 2)     # økt uten tid slås sammen med de andre

    def test_chat_logged_today_gets_time_now(self):
        today = chat.datetime.now(chat.TZ).date().isoformat()
        # Uten varighet starter økta «nå» – testen virker da også rett etter midnatt
        chat.execute_tool("log_sessions", {"sessions": [{"date": today, "type": "vedlikehold", "title": "No hangs",
                                                         "rpe": 3, "exercises": []}]})
        chat.execute_tool("log_sessions", {"sessions": [{"date": "2026-11-20", "type": "klatring", "title": "Tau",
                                                         "duration_min": 90, "rpe": 6, "exercises": []}]})
        rows = {s["date"]: s for s in db.list_sessions(5)}
        self.assertIsNotNone(rows[today]["start_time"])    # i dag: tidspunktet nå minus varigheten
        self.assertIsNone(rows["2026-11-20"]["start_time"])  # tidligere dag: ukjent

    def test_backfill_times_only_for_app_sessions(self):
        app_sid = self.session("2026-11-25", "fingerbrett", 30)
        chat_sid = self.session("2026-11-25", "klatring", 90)
        with db.connect() as conn:
            conn.execute("UPDATE sessions SET created_at = '2026-11-25 16:40:00', start_time = NULL")  # 17:40 norsk tid
            cid = conn.execute("INSERT INTO conversations (user_id) VALUES (1)").lastrowid
            conn.execute("INSERT INTO chat_messages (conversation_id, role, content_json, ui_json) VALUES (?, 'assistant', '[]', ?)",
                         (cid, json.dumps([{"kind": "session_saved", "session": {"id": chat_sid}}])))
            db.backfill_start_times(conn)
        self.assertEqual(db.get_session(app_sid)["start_time"], "17:10")  # lagret 17:40 minus 30 min
        self.assertIsNone(db.get_session(chat_sid)["start_time"])        # logget i chatten: ukjent


class TestLoad(Base):
    def test_finger_share(self):
        self.assertEqual(load.finger_share({"type": "fingerbrett", "climb_focus": None}), 1)
        self.assertEqual(load.finger_share({"type": "klatring", "climb_focus": "prosjekt"}), 0.75)
        self.assertEqual(load.finger_share({"type": "klatring", "climb_focus": "brett"}), 1)
        self.assertEqual(load.finger_share({"type": "klatring", "climb_focus": "volum"}), 0.5)
        self.assertEqual(load.finger_share({"type": "klatring", "climb_focus": "utholdenhet"}), 0.5)

    def test_ratio_compares_with_the_last_four_weeks(self):
        for d in ("2026-11-05", "2026-11-12", "2026-11-17"):  # én økt i hver av de tre ukene før
            self.session(d, "løping", 60, rpe=5)
        self.session("2026-11-24", "løping", 60, rpe=5)          # én økt siste 7 dager
        r = load.ratios(TODAY)["total"]
        self.assertEqual((r["acute"], r["chronic"], r["ratio"]), (300, 300, 1.0))
        self.session("2026-11-25", "løping", 60, rpe=5)          # dobbelt så mye siste 7 dager: snittet øker også
        r = load.ratios(TODAY)["total"]
        self.assertEqual((r["acute"], r["chronic"], r["ratio"]), (600, 375, 1.6))

    def test_ratio_needs_history(self):
        self.session("2026-11-24", "løping", 60, rpe=5)
        self.assertIsNone(load.ratios(TODAY)["total"]["ratio"])

    def test_bars_end_today(self):
        self.session("2026-11-24", "løping", 60, rpe=5)
        last = load.overview(TODAY)["weeks"][-1]
        self.assertEqual((last["week_end"], last["other"]), (TODAY.isoformat(), 300))
        self.assertEqual(load.finger_share({"type": "løping", "climb_focus": None}), 0)


class TestPlanning(Base):
    def test_add_and_delete_plan_item(self):
        item_id, week = db.add_plan_item({"date": "2026-11-26", "type": "styrke", "title": "Styrke"})
        self.assertEqual(week, "2026-11-23")
        self.assertEqual([p["title"] for p in db.plan_for_week(week)], ["Styrke"])
        self.assertTrue(db.delete_plan_item(item_id))
        self.assertEqual(db.plan_for_week(week), [])

    def plan(self, items):
        db.replace_open_plan("2026-11-23", items)
        return planning.check_week("2026-11-23")

    def test_needs_rest_day(self):
        problems = self.plan([{"date": f"2026-11-{d}", "type": "løping", "title": "Rolig"} for d in range(23, 30)])
        self.assertTrue(any("hviledag" in p for p in problems))

    def test_no_hangs_is_not_a_rest_day(self):
        items = [{"date": f"2026-11-{d}", "type": "klatring", "title": "Volum"} for d in (23, 25, 27)]
        items += [{"date": f"2026-11-{d}", "type": "vedlikehold", "title": "No hangs"} for d in (24, 26, 28, 29)]
        self.assertTrue(any("hviledag" in p for p in self.plan(items)))
        self.assertFalse(any("hviledag" in p for p in self.plan(items[:-1])))  # søndag fri

    def test_finger_days_in_a_row(self):
        problems = self.plan([{"date": "2026-11-24", "type": "fingerbrett", "title": "Max hangs"},
                              {"date": "2026-11-25", "type": "klatring", "title": "Prosjekt"}])
        self.assertTrue(any("to dager på rad" in p for p in problems))

    def test_volume_is_not_finger_heavy(self):
        problems = self.plan([{"date": "2026-11-24", "type": "fingerbrett", "title": "Max hangs"},
                              {"date": "2026-11-25", "type": "klatring", "title": "Volumklatring"}])
        self.assertFalse(any("to dager på rad" in p for p in problems))

    def test_too_few_finger_sessions(self):
        week = "2030-01-07"  # framtidig uke, så alt teller som planlagt
        few = [{"date": f"2030-01-{d:02d}", "type": "klatring", "title": "Volum"} for d in (7, 9, 11)]
        db.replace_open_plan(week, few)
        self.assertTrue(any("fingerøkter" in p for p in planning.check_week(week)))
        enough = few + [{"date": f"2030-01-{d:02d}", "type": "vedlikehold", "title": "No hangs"} for d in (8, 10, 12)]
        db.replace_open_plan(week, enough)
        self.assertFalse(any("fingerøkter" in p for p in planning.check_week(week)))

    def test_no_sessions_on_trips(self):
        db.save_trip({"name": "Margalef", "start_date": "2026-11-27", "end_date": "2026-11-29"})
        problems = self.plan([{"date": "2026-11-28", "type": "klatring", "title": "Tau"}])
        self.assertTrue(any("Margalef" in p for p in problems))


class TestPlanDone(Base):
    def test_open_item_found_on_same_day_and_type(self):
        db.replace_open_plan("2026-11-23", [{"date": "2026-11-25", "type": "fingerbrett", "title": "Max hangs"},
                                            {"date": "2026-11-25", "type": "løping", "title": "Rolig"}])
        item = db.open_plan_item_on("2026-11-25", "fingerbrett")
        self.assertIsNotNone(item)
        self.assertIsNone(db.open_plan_item_on("2026-11-25", "styrke"))
        sid = self.session("2026-11-25", "fingerbrett", 35)
        db.link_plan_item(item, sid)
        self.assertIsNone(db.open_plan_item_on("2026-11-25", "fingerbrett"))  # allerede huket av


class TestNohang(Base):
    def test_default_setup_is_20_hangs(self):
        setup = nohang.setup(None)
        self.assertEqual(sum(g["reps"] for g in setup["grips"]), 20)

    def test_coach_can_change_grips(self):
        chat.execute_tool("set_nohang_setup", {"grips": [{"grip": "Half crimp", "reps": 10}, {"grip": "Trefinger drag", "reps": 10}]})
        setup = nohang.setup(db.get_user(1)["nohang_json"])
        self.assertEqual([g["grip"] for g in setup["grips"]], ["Half crimp", "Trefinger drag"])

    def test_app_saves_no_hangs_without_exercise_check(self):
        sid = self.session("2026-11-25", "vedlikehold", 10, title="No hangs",
                           exercises=[{"name": "Half crimp", "sets": 3, "duration_s": 10}])
        self.assertEqual(db.get_session(sid)["duration_min"], 10)


class TestRoutes(Base):
    def test_routes_from_logger_inside_only(self):
        self.session("2026-11-24", "klatring", 90, discipline="tau", climb_focus="utholdenhet", outdoor=False,
                     exercises=[{"name": "Rute", "grade": "6c", "notes": "toppet"},
                                {"name": "Rute", "grade": "7a", "notes": "ikke toppet, på rad med forrige"}])
        self.session("2026-11-25", "klatring", 120, discipline="tau", climb_focus="prosjekt", outdoor=True,
                     exercises=[{"name": "Rute", "grade": "7b", "notes": "toppet"}])  # ute: føres i 8a.nu
        routes = db.logged_routes("2026-11-01")
        self.assertEqual([(r["grade"], r["topped"], r["focus"]) for r in routes],
                         [("6c", True, "utholdenhet"), ("7a", False, "utholdenhet")])
        self.assertEqual([r["chain"] for r in routes], [False, True])  # andre rute på rad med første

    def test_warmup_routes_are_left_out(self):
        self.session("2026-11-24", "klatring", 90, discipline="tau", climb_focus="volum", outdoor=False,
                     exercises=[{"name": "Rute", "grade": "5c", "notes": "toppet", "warmup": True},
                                {"name": "Rute", "grade": "6b", "notes": "toppet"}])
        self.assertEqual([r["grade"] for r in db.logged_routes("2026-11-01")], ["6b"])


class TestTotal(Base):
    def test_total_follows_the_group_rules(self):
        self.session(TODAY.isoformat(), "vedlikehold", 10)   # under 20 min: bare tid i Totalt
        self.session(TODAY.isoformat(), "fingerbrett", 15)
        self.session(TODAY.isoformat(), "mobilitet", 9)
        self.session(TODAY.isoformat(), "mobilitet", 40)    # minst 20 min: egen økt
        self.session(TODAY.isoformat(), "klatring", 75, discipline="tau", climb_focus="volum")
        self.session(TODAY.isoformat(), "styrke", 30)
        w = self.week("totalt")
        self.assertEqual((w["sessions"], w["minutes"]), (3, 179))
        self.assertEqual(self.week("mobilitet")["sessions"], 2)  # i sin egen graf teller alle

    def test_short_sessions_are_only_time_in_total(self):
        self.session(TODAY.isoformat(), "styrke", 15)
        self.session(TODAY.isoformat(), "løping", 30)
        self.assertEqual((self.week("totalt")["sessions"], self.week("totalt")["minutes"]), (1, 45))
        self.assertEqual(self.week("styrke")["sessions"], 1)  # i sin egen graf teller den fortsatt
        self.session(TODAY.isoformat(), "styrke", 20)
        self.assertEqual(self.week("totalt")["sessions"], 2)


class TestHighlights(Base):
    def test_project_sent(self):
        def route(grade, notes, warmup=None):
            return {"name": "Rute", "grade": grade, "notes": notes, "warmup": warmup}
        base = {"type": "klatring", "climb_focus": "prosjekt"}
        self.assertTrue(highlights.project_sent({**base, "exercises": [
            route("6a", "toppet", 1), route("7b", "ikke toppet"), route("7b", "toppet, på rad med forrige")]}))
        self.assertFalse(highlights.project_sent({**base, "exercises": [route("6a", "toppet"), route("7b", "ikke toppet")]}))
        self.assertTrue(highlights.project_sent({**base, "sent": 1, "exercises": []}))
        self.assertFalse(highlights.project_sent({**base, "climb_focus": "volum", "exercises": [route("6a", "toppet")]}))

    def test_records_need_an_earlier_session(self):
        def lift(kg):
            return {"name": "Pull-ups", "sets": 1, "reps": 4, "weight_kg": kg}
        ids = [self.session(day, "styrke", 30, exercises=[lift(kg), lift(5)])
               for day, kg in (("2026-11-02", 10), ("2026-11-09", 12), ("2026-11-16", 12), ("2026-11-23", 13))]
        self.assertEqual(highlights.records(db.strength_rows()), {ids[1]: ["Pull-ups"], ids[3]: ["Pull-ups"]})


class TestReview(Base):
    def test_checkin_answers_are_kept_and_reviewed(self):
        self.assertTrue(db.claim_checkin("2026-11-16", {"overall": 4, "body": "litt stive", "sore": []}))
        sid = self.session("2026-11-17", "løping", 30, rpe=3)
        db.update_session(sid, {"liked": 3})
        text = review.text(TODAY)
        self.assertIn("uka 4/5; fingre/ledd litt stive", text)
        self.assertIn("løping rolig: ja 1", text)

    def test_due_after_enough_checkins(self):
        for i in range(review.MIN_CHECKINS):
            self.assertFalse(review.due(TODAY))
            db.claim_checkin(f"2026-10-{i + 1:02d}", {"overall": 3})
        self.assertTrue(review.due(TODAY))
        chat.execute_tool("get_training_review", {})
        self.assertFalse(review.due(TODAY))

    def test_run_split_counts_last_ten_runs(self):
        for i in range(12):
            self.session(f"2026-11-{i + 1:02d}", "løping", 30, rpe=8 if i == 11 else 3)
        split = [r["intensity"] for r in endurance.run_split(TODAY)]
        self.assertEqual((len(split), split.count("rolig"), split[-1]), (10, 9, "hard"))


class TestMuscleGroups(unittest.TestCase):
    def test_groups(self):
        for group, names in {
            "Rygg": ["Pull-ups", "Nedtrekk", "Sittende kabelroing"],
            "Bein": ["Knebøy med stang", "Eksentrisk seteløft", "RDL", "Hip thrust", "Bulgarsk utfall på BOSU", "Leg curl",
                     "Ettbeins knebøy på revers BOSU", "Reverse lunge"],
            "Kjerne": ["Leg raises med ryggstøtte", "Russian twist", "Sideplanke", "Mountain climbers BOSU", "Dead bug", "Beinsenk"],
            "Bryst og skuldre": ["Skulderpress stående manualer", "Push-ups på knærne", "Manualbenk flat", "Face pulls"],
            "Armer": ["Hammer curls", "Biceps curls"], "Annet": ["Noe ukjent"],
        }.items():
            for n in names:
                self.assertEqual(progression.muscle_group(n, "styrke"), group, n)
        self.assertEqual(progression.muscle_group("Drag MX22", "fingerbrett"), "Fingre")


class TestTitles(Base):
    def test_standard_titles(self):
        t = titles.standard_title
        self.assertEqual(t({"type": "klatring", "discipline": "tau", "climb_focus": "volum", "max_grade": "6a"}),
                         "Tau: volum 6a")
        self.assertEqual(t({"type": "annet", "title_orig": "Padel"}), "Annet: padel")
        self.assertEqual(t({"type": "klatring", "discipline": "tau", "climb_focus": "prosjekt", "outdoor": 1,
                            "title_orig": "Tau ute: Damtjern, Baker for smed"}), "Tau ute: Damtjern, Baker for smed")
        self.assertEqual(t({"type": "fingerbrett", "exercises": [{"name": "Lifts", "warmup": 1}, {"name": "Max hang"}]}),
                         "Fingerbrett: Max hang")
        self.assertEqual(t({"type": "løping", "intensity": "rolig", "distance_km": 3.33, "notes": "Mølle.\nx"}),
                         "Mølle: rolig 3,3 km")
        self.assertEqual(t({"type": "vedlikehold"}), "No hangs")
        self.assertEqual(t({"type": "styrke", "exercises": [{"name": "Knebøy"}, {"name": "Beinpress"}]}), "Styrke: bein")
        self.assertEqual(t({"type": "styrke", "exercises": [{"name": "Knebøy"}, {"name": "Pull-ups"}]}), "Styrke: fullkropp")
        self.assertEqual(t({"type": "styrke", "exercises": [{"name": "Benkpress"}]}), "Styrke: overkropp")
        self.assertEqual(t({"type": "styrke", "exercises": [{"name": "Leg raises"}, {"name": "Pull-ups"}]}), "Styrke: overkropp")
        self.assertEqual(t({"type": "styrke", "exercises": [{"name": "Leg raises"}, {"name": "Sideplanke"}]}), "Styrke: kjerne")
        self.assertEqual(t({"type": "styrke", "title": "Styrke: bein"}), "Styrke")  # fast tittel er ingen beskrivelse

    def test_climb_titles_use_routes(self):
        t = titles.standard_title
        r = lambda g, n="toppet", w=None: {"name": "Rute", "grade": g, "notes": n, "warmup": w}  # noqa: E731
        uth = {"type": "klatring", "discipline": "tau", "climb_focus": "utholdenhet"}
        # 6b+ linket inn i 6b er beste hele runde
        self.assertEqual(t(uth, [r("5c", w=1), r("6c", "ikke toppet"), r("6b+"), r("6b", "toppet, på rad med forrige")]),
                         "Tau: utholdenhet 6b+ → 6b")
        # 6c+ toppet, men 6c på rad etter ikke: 6c+ teller
        self.assertEqual(t(uth, [r("6c+"), r("6c", "ikke toppet, på rad med forrige"), r("6b+")]), "Tau: utholdenhet 6c+")
        # Prosjekt: graden på prosjektet, ikke oppvarmingen
        self.assertEqual(t({"type": "klatring", "discipline": "tau", "climb_focus": "prosjekt", "max_grade": "6b"},
                           [r("6b", w=1), r("7b", "ikke toppet")]), "Tau: prosjekt 7b")

    def test_saved_sessions_get_standard_title(self):
        sid = self.session("2026-11-24", "klatring", 90, title="Klatring med Ola", discipline="buldring", climb_focus="hard")
        self.assertEqual(db.get_session(sid)["title"], "Buldring: kommersiell")  # buldring: brett eller kommersiell
        db.update_session(sid, {"climb_focus": "brett"})
        self.assertEqual(db.get_session(sid)["title"], "Buldring: brett")

    def test_routes_can_be_replaced(self):
        sid = self.session("2026-11-24", "klatring", 90, discipline="tau", climb_focus="volum",
                           exercises=[{"name": "Rute", "grade": "5c", "notes": "toppet"}])
        db.replace_routes(sid, "tau", "6a", [{"name": "Rute", "grade": "5c", "notes": "toppet", "warmup": True},
                                             {"name": "Rute", "grade": "6a", "notes": "toppet"}])
        self.assertEqual([r["grade"] for r in db.logged_routes("2026-11-01")], ["6a"])
        self.assertEqual(db.get_session(sid)["title"], "Tau: volum 6a")

    def test_pump_is_read_from_route_notes(self):
        self.session("2026-11-24", "klatring", 90, discipline="tau", climb_focus="volum",
                     exercises=[{"name": "Rute", "grade": "5c", "notes": "toppet"},
                                {"name": "Rute", "grade": "6a", "notes": "toppet, på rad med forrige, passe"}])
        self.assertEqual([r["pump"] for r in db.logged_routes("2026-11-01")], [None, "passe"])

    def test_heart_rate_and_distance_can_be_added(self):
        sid = self.session("2026-11-24", "løping", 30, rpe=4)
        db.update_session(sid, {"avg_hr": 148, "distance_km": 5.2})
        s = db.get_session(sid)
        self.assertEqual((s["avg_hr"], s["distance_km"]), (148, 5.2))
        self.assertIn("5,2 km", s["title"])

    def test_project_routes_keep_their_name(self):
        self.session("2026-11-24", "klatring", 90, discipline="tau", climb_focus="prosjekt",
                     exercises=[{"name": "Rute", "grade": "6b", "notes": "toppet", "warmup": True},
                                {"name": "Rute", "grade": "7b", "notes": "ikke toppet", "route_name": "Gul 7b"},
                                {"name": "Rute", "grade": "6a", "notes": "toppet", "warmup": True}])
        self.assertEqual([(r["grade"], r["name"]) for r in db.logged_routes("2026-11-01")], [("7b", "Gul 7b")])


class TestTreadmill(unittest.TestCase):
    def test_plan_is_cleaned_to_cover_the_whole_session(self):
        plan = treadmill._clean({"summary": "x", "segments": [
            {"start_min": 5, "end_min": 10, "speed_kmh": 12, "incline_pct": 1.3, "label": "Drag"},
            {"start_min": 0, "end_min": 5, "speed_kmh": 25, "incline_pct": 1, "label": "Oppvarming"},
            {"start_min": 10, "end_min": 38, "speed_kmh": 9, "incline_pct": 20, "label": "Rolig"}]}, 40)
        segs = plan["segments"]
        self.assertEqual([s["label"] for s in segs], ["Oppvarming", "Drag", "Rolig"])  # sortert
        self.assertEqual((segs[0]["start_min"], segs[-1]["end_min"]), (0, 40))     # hele økta
        self.assertEqual((segs[0]["speed_kmh"], segs[2]["incline_pct"]), (20, 15))  # innenfor grensene
        self.assertEqual(segs[1]["incline_pct"], 1.5)                               # halve prosent


class TestMoveSession(Base):
    def test_moving_reopens_plan_item_and_links_new_day(self):
        db.replace_open_plan("2026-11-23", [{"date": "2026-11-25", "type": "klatring", "title": "Tau i dag"},
                                            {"date": "2026-11-24", "type": "klatring", "title": "Tau i går"}])
        today, yesterday = (next(p for p in db.plan_for_week("2026-11-23") if p["date"] == d)["id"]
                            for d in ("2026-11-25", "2026-11-24"))
        sid = self.session("2026-11-25", "klatring", 90)
        db.link_plan_item(today, sid)
        db.move_session(sid, "2026-11-24")
        plan = {p["id"]: p for p in db.plan_for_week("2026-11-23")}
        self.assertFalse(plan[today]["done"])      # dagens punkt er åpent igjen
        self.assertTrue(plan[yesterday]["done"])   # gårsdagens punkt er huket av
        self.assertEqual(db.get_session(sid)["date"], "2026-11-24")


class TestTripsAndSickness(Base):
    def test_trip_validation(self):
        text, _, error = chat.execute_tool("set_trip", {"name": "X", "start_date": "2027-01-07", "end_date": "2026-12-27"})
        self.assertTrue(error)

    def test_no_checkin_during_trip(self):
        db.save_trip({"name": "El Chorro", "start_date": "2026-12-27", "end_date": "2027-01-07"})
        self.assertFalse(chat.checkin_due(date(2026, 12, 30)))
        self.assertTrue(chat.checkin_due(date(2027, 1, 8)))

    def test_checkin_sunday_evening(self):
        sunday = date(2026, 11, 29)
        self.assertEqual(chat.checkin_week(sunday, 19), date(2026, 11, 16))  # før kl. 20: forrige uke
        self.assertEqual(chat.checkin_week(sunday, 20), date(2026, 11, 23))  # fra kl. 20: denne uka
        text = chat.checkin_text(sunday, {"overall": 4, "sore": ["fingre"], "comment": "",
                                          "missed": [{"title": "Styrke", "date": "2026-11-26", "reason": "tid"}]}, 21)
        self.assertIn("Uka totalt (1 = tung, 5 = strålende): 4", text)
        self.assertIn("Vondt i: fingre", text)
        self.assertIn("Ikke gjort: Styrke (2026-11-26) – tid", text)
        self.assertNotIn("Kommentar", text)

    def test_sick_periods(self):
        chat.execute_tool("set_sick", {"from_date": "2026-11-16", "to_date": "2026-11-17"})
        chat.execute_tool("set_sick", {"from_date": "2026-11-24", "to_date": "2026-11-24"})
        self.assertEqual(chat.sick_text(TODAY),
                         "Syk siste 6 uker: 16.11–17.11, 24.11 (siste sykedag i går).")


class TestWarmupAndTrackers(Base):
    def test_warmup_not_in_progression(self):
        self.session("2026-11-10", "fingerbrett", 30,
                     exercises=[{"name": "Lifts", "sets": 3, "weight_kg": 60, "weight_mode": "trukket"}])
        sid = self.session("2026-11-24", "klatring", 90,
                           exercises=[{"name": "Lifts", "sets": 2, "weight_kg": 35, "weight_mode": "trukket"}])
        db.set_exercise_warmup(sid, "Lifts", True)
        self.assertEqual([h["weight_kg"] for h in db.exercise_history("Lifts")], [60])

    def test_tracker_needs_one_value_per_field(self):
        chat.execute_tool("create_tracker", {"name": "Falltrening", "fields": [
            {"label": "Fall", "unit": "stk", "agg": "sum"}, {"label": "Nervøsitet", "unit": "1–10", "agg": "snitt"}]})
        tid = db.list_trackers()[0]["id"]
        _, _, error = chat.execute_tool("log_tracker", {"tracker_id": tid, "date": "2026-11-24", "values": [5]})
        self.assertTrue(error)
        _, _, error = chat.execute_tool("log_tracker", {"tracker_id": tid, "date": "2026-11-24", "values": [5, 4]})
        self.assertFalse(error)
        self.assertEqual(db.list_trackers()[0]["entries"][0]["values"], [5, 4])


if __name__ == "__main__":
    unittest.main()
