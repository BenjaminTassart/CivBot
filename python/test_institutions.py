from collections import Counter
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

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
