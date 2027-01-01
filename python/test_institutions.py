from collections import Counter
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from env.bassin_v2 import BasinV2Env, CULTURE
from training.benchmark import manual_choice
from training.institution_measurements import (PHASES, count_fallbacks, fallback_table,
                                                measure, summary)
from training.institution_protocol import choose, frozen, rates, recommend
from training.institutions import (COMBOS, PRIORITIES, StudyWorld, manual, selection, variants)


class InstitutionsTest(unittest.TestCase):
    def world(self, variant):
        world = StudyWorld(SimpleNamespace(preferences={}), variant)
        world.start(np.random.default_rng(42))
        return world

    def test_default_matches_frozen_priorities_without_training_on_them(self):
        path = Path(__file__).resolve().parents[1]/"resultats/institutions/fige.json"
        frozen_lists = json.loads(path.read_text(encoding="utf-8"))["priorites"]
        self.assertEqual(frozen_lists, {k: list(v) for k, v in PRIORITIES.items()})
        env = BasinV2Env()
        self.addCleanup(env.close)
        env.reset(seed=42)
        w = env.driver
        for group, priorities in frozen_lists.items():
            w.preferences[group+"_X"] = 100.
            for i, wanted in enumerate(priorities):
                labels = ["X", *reversed(priorities[i:])]
                self.assertEqual(labels[w.choose(group, labels, [0.]*len(labels))], wanted)
            self.assertEqual(w.choose(group, ["Y", "X"], [0., 10.]), 0)
        self.assertEqual(w.decisions, [])
        for group in ("IMPROVE", "INVEST", "TRADE"):
            w.choose(group, ["X", "Y"], [0., 0.])
        self.assertEqual([d["group"] for d in w.decisions], ["IMPROVE", "INVEST", "TRADE"])

    def test_default_consumes_one_draw_per_free_choice_and_none_if_forced(self):
        env = BasinV2Env()
        self.addCleanup(env.close)
        env.reset(seed=42)
        w = env.driver
        other = self.world("regles_TDC")
        for group in PRIORITIES:
            before = w.rng.bit_generator.state
            self.assertEqual(w.choose(group, ["X"], [0.]), 0)
            self.assertEqual(w.rng.bit_generator.state, before)
            w.choose(group, ["X", "Y"], [0., 0.])
            other.rng.random()
            self.assertEqual(w.rng.bit_generator.state, other.rng.bit_generator.state)

    def test_default_research_and_policy_contexts(self):
        env = BasinV2Env()
        self.addCleanup(env.close)
        env.reset(seed=42)
        w = env.driver
        w.progress(w.science, "TECH", 0)
        self.assertEqual(w.focus["TECH"], "TECH_POTTERY")
        w.focus["TECH"] = "TECH_MINING"
        w.progress(w.science, "TECH", 0)
        self.assertEqual(w.focus["TECH"], "TECH_MINING")
        w.progress(CULTURE, "CIVIC", 100)
        w.progress(CULTURE, "CIVIC", 0)
        self.assertEqual(w.focus["CIVIC"], "CIVIC_FOREIGN_TRADE")
        w.known.update({"CIVIC_EARLY_EMPIRE", "CIVIC_CRAFTSMANSHIP"})
        for job, policy in ((11, "POLICY_COLONIZATION"), (12, "POLICY_ILKUM"),
                            (0, "POLICY_URBAN_PLANNING")):
            w.towns[0].job = job
            w.new_policy = True
            w.institutions()
            self.assertEqual(w.policy, policy)
        self.assertEqual(w.decisions, [])

    def test_default_episode_keeps_capital_action_and_only_learns_unruled_choices(self):
        env = BasinV2Env()
        self.addCleanup(env.close)
        env.reset(seed=103)
        w = env.driver
        action = w.legal[-1]
        with patch.object(w, "assign", wraps=w.assign) as assign:
            _, _, _, _, info = env.step(action)
        self.assertIs(assign.call_args_list[0].args[0], w.towns[0])
        self.assertEqual(assign.call_args_list[0].args[1], action)
        self.assertEqual(w.policy, "POLICY_URBAN_PLANNING")
        for turn in range(1, env.horizon+1):
            self.assertTrue(all(d["group"] in {"TRADE", "INVEST", "IMPROVE"}
                                for d in info["decisions"]))
            if turn < env.horizon:
                _, _, _, _, info = env.step(w.legal[0])
        self.assertIn("TECH_POTTERY", w.known)
        self.assertIn("CIVIC_FOREIGN_TRADE", w.known)

    def test_explicit_first_is_not_a_fallback(self):
        for group, priorities in PRIORITIES.items():
            first = priorities[-1]
            for labels, expected in (([first, "X"], (0, False)), (["X", first], (1, False)),
                                     (["X", "Y"], (0, True))):
                self.assertEqual(manual(labels, priorities), expected)
                self.assertEqual(manual_choice(None, group, labels, [0, 0]), expected[0])

    def test_non_forced_manual_denominator(self):
        w = self.world("regles_C")
        for labels in (["ONLY"], ["POLICY_URBAN_PLANNING", "X"], ["X", "Y"]):
            self.assertEqual(w.choose("SLOT_ECONOMIC_BASE", labels, [0]*len(labels)), 0)
        w.choose("TECH", ["X", "Y"], [0, 0])
        counts = Counter()
        count_fallbacks(counts, "regles_C", w.events_log)
        table = fallback_table(counts, variants("C"))
        self.assertEqual(len(table), 2)
        for row in table:
            self.assertEqual((row["replis"], row["choix_regle"], row["part"]), (1, 2, .5))
        self.assertEqual(fallback_table(Counter(), ["regles_T"])[0]["part"], "")

    def test_argmax_and_reference_consume_same_random_draw(self):
        state = []
        for name in variants("T"):
            w = self.world(name)
            w.preferences["TECH_Y"] = 1.
            i = w.choose("TECH", ["X", "Y"], [0, 0])
            if name == "argmax_T":
                self.assertEqual(i, 1)
            w.choose("CIVIC", ["A", "B"], [0, 0])
            self.assertEqual(w.events_log[-1]["motif"], "tirage")
            state.append(w.rng.bit_generator.state)
        self.assertEqual(state[0], state[1])
        self.assertEqual(state[0], state[2])

    def test_completion_and_no_replacement(self):
        w = self.world("regles_T")
        w.progress(w.science, "TECH", 0)
        event = w.events_log[0]
        self.assertIsNone(event["tour_effet"])
        w.turn += 1
        w.progress(w.science, "TECH", 1000)
        self.assertEqual(event["tour_effet"], 2)
        self.assertEqual(len(w.events_log), 1)
        w.progress(w.science, "TECH", 0)
        with self.assertRaises(RuntimeError):
            w.choose("TECH", ["X", "Y"], [0, 0])

    def test_selection_maximin_and_ties(self):
        row = dict.fromkeys(variants(), 0.)
        self.assertEqual(len(row), 15)
        with self.assertRaises(ValueError):
            choose([row])
        row.update(regles_T=5., argmax_T=4.5, regles_D=2., regles_C=2., regles_TD=2.)
        self.assertEqual(selection([row])[0], "D")
        row["regles_TDC"] = 3.
        self.assertEqual(choose([row]), "TDC")
        self.assertEqual(len(COMBOS), 7)

    def test_decision_thresholds_and_argmax_alternative(self):
        record = dict(combinaison="C", debit_median=dict(reference=100., regles_C=90., argmax_C=90.))
        rows = [dict(reference=x, regles_C=x+2, argmax_C=x+1) for x in (0., 500.)]
        stats = summary(rows, ["C"], 101)
        self.assertEqual(recommend(stats, record), "regles_C")
        lookup = {s["mesure"]: s for s in stats}
        lookup["regles_moins_argmax_C"]["ic95_bas"] = 0.
        self.assertEqual(recommend(stats, record), "argmax_C")
        record["debit_median"]["argmax_C"] = 89.99
        self.assertEqual(recommend(stats, record), "reference")
        record["debit_median"]["argmax_C"] = 100.
        lookup["argmax_C_moins_reference"]["moyenne"] = .999
        self.assertEqual(recommend(stats, record), "reference")

    def test_speed_uses_three_medians(self):
        rows = [dict(variante=v, passage=i+1, parties_min=n) for v in variants("D")
                for i, n in enumerate((50, 20, 800))]
        self.assertEqual(set(rates(rows, "D").values()), {50})
        with self.assertRaises(ValueError):
            rates(rows[:-1], "D")

    def test_test_closed_until_freeze_and_no_replay(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
                "training.institution_measurements.ProcessPoolExecutor") as pool:
            root = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                measure(root, "test", 1)
            self.assertFalse((root/"test").exists())
            (root/"fige.json").write_text(json.dumps(dict(date_utc="x", combinaison="T")))
            with patch("training.institution_protocol.protocol", return_value={"combinaison": "D"}):
                with self.assertRaises(ValueError):
                    frozen(root, PHASES)
            (root/"test").mkdir()
            with patch("training.institution_measurements.exclusions", return_value=set()), \
                 patch("training.institution_measurements.frozen", return_value={"combinaison": "T"}):
                with self.assertRaises(FileExistsError):
                    measure(root, "test", 1)
            pool.assert_not_called()
