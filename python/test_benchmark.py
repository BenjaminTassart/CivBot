import csv
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import torch

from env.bassin_v2 import BasinV2Env
from training.benchmark import PAIRS, compare, main, production, statistics
from training.strategy import empire_model


class BenchmarkTest(unittest.TestCase):
    def test_reproducible_csv_without_training(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()), \
             patch("socket.create_connection", side_effect=AssertionError), \
             patch("training.benchmark.MaskablePPO.learn", side_effect=AssertionError):
            root = Path(tmp)
            path = root/"modele.zip"
            torch.set_num_threads(1)
            model = empire_model(None, BasinV2Env(8), 8, 42)
            model.save(path)
            original = path.read_bytes()
            for name in ("a", "b"):
                main(["--model", str(path), "--games", "3", "--turns", "8",
                      "--seed", "710", "--csv", str(root/(name+".csv"))])
            self.assertEqual(path.read_bytes(), original)
            for suffix in (".csv", "_resume.csv"):
                self.assertEqual((root/("a"+suffix)).read_bytes(), (root/("b"+suffix)).read_bytes())
            with (root/"a.csv").open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream, delimiter=";"))
            self.assertEqual([int(row["graine"]) for row in rows], [710, 711, 712])
            self.assertEqual(len({row["graine_monde"] for row in rows}), 3)
            for row in rows:
                for a, b in PAIRS:
                    self.assertEqual(float(row[f"{a}_moins_{b}"]), float(row[a])-float(row[b]))
            with (root/"a_resume.csv").open(encoding="utf-8-sig", newline="") as stream:
                summary = list(csv.DictReader(stream, delimiter=";"))
            self.assertEqual(len(summary), 6)
            for stat in summary:
                mean = sum(float(row[stat["mesure"]]) for row in rows)/3
                self.assertAlmostEqual(float(stat["moyenne"]), mean)
                self.assertEqual(stat["objectif"], "economy_v1")

    def test_paired_interval(self):
        # Des cartes très différentes avec un avantage constant donnent un IC ponctuel.
        rows = [dict(hasard=x, regles=x+2, ppo=x+3, regles_moins_hasard=2,
                     ppo_moins_hasard=3, ppo_moins_regles=1) for x in (0, 100, 1000)]
        stats = {r["mesure"]: r for r in statistics(rows, 42)}
        self.assertLess(stats["ppo"]["ic95_bas"], stats["ppo"]["ic95_haut"])
        for field in ("moyenne", "ic95_bas", "ic95_haut"):
            self.assertEqual(stats["ppo_moins_regles"][field], 1)

    def test_mismatched_map_rejected(self):
        with patch("training.benchmark.episode", side_effect=[(123, 1.), (456, 2.)]):
            with self.assertRaisesRegex(RuntimeError, "Cartes différentes"):
                compare(None, 42, 2, 60)

    def test_manual_choices_are_legal(self):
        labels = ["UNIT_BUILDER", "UNIT_SETTLER"]
        self.assertEqual(production(labels, 10, 2), 1)
        self.assertEqual(production(labels, 50, 2), 0)
        self.assertEqual(production(["PASS"], 1, 1), 0)
