import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import torch

from env.bassin_v2 import BasinV2Env
from env.civ6_env import Civ6Env, YIELDS
from env.observations import BASE, BUILDINGS, EXTRA, V1, V2, scale
from training.strategy import empire_model, observation_version, transfer_policy


class ObservationTest(unittest.TestCase):
    def test_equal_budgets_and_paired_maps(self):
        from training import compare_observations as experiment
        torch.set_num_threads(1)
        with tempfile.TemporaryDirectory() as tmp, patch.object(experiment, "BATCH", 2), \
             patch.object(experiment, "TURNS", 4):
            root = Path(tmp)
            source = root/"source.zip"
            model = empire_model(None, BasinV2Env(4, version=V1), 4, 42)
            model.save(source)
            folder = root/"mesures"
            experiment.main(["--model", str(source), "--output", str(folder),
                             "--games", "4", "--test-games", "2"])
            with (folder/"resume.csv").open(encoding="utf-8-sig", newline="") as stream:
                stats = {r["mesure"]: r for r in csv.DictReader(stream, delimiter=";")}
            self.assertEqual(stats["ppo_v2_moins_ppo_v1"]["pas_par_modele"], "16")
            delta = float(stats["ppo_v2"]["moyenne"])-float(stats["ppo_v1"]["moyenne"])
            self.assertAlmostEqual(float(stats["ppo_v2_moins_ppo_v1"]["moyenne"]), delta)
            for version in (V1, V2):
                saved = empire_model(folder/f"ppo_{version}.zip", BasinV2Env(4, version=version), 4, 42)
                self.assertEqual(saved.num_timesteps, 16)
                self.assertEqual(observation_version(saved), version)

    def test_same_vector_from_basin_and_live(self):
        sim = BasinV2Env(8)
        expected, _ = sim.reset(seed=710)
        city = sim.raw["cities"][0]
        self.assertIn("BUILDING_MONUMENT", city["buildings"])
        self.assertEqual(city["neighbors"][0], 6)
        self.assertGreater(city["neighbors"][1], 0)
        self.assertEqual(expected[BASE+1+BUILDINGS.index("BUILDING_MONUMENT")], 1)
        self.assertEqual(expected[BASE+1+BUILDINGS.index("BUILDING_GRANARY")], 0)
        self.assertAlmostEqual(expected[BASE+EXTRA-3], scale(city["neighbors"][1], 14))
        # Même départ au tour 2 avec les champs du protocole FireTuner.
        e = sim.empire
        values = [2, city["population"], city["food_surplus"], sim.raw["gold_per_turn"],
                  0, 0, *(city["yields"][k] for k in YIELDS)]
        totals = [e["villes"], e["production"], e["science"], e["culture"], 1, 0, 0, 0]
        fields = [values, sim.raw["action_mask"], totals, [], [], [], city["buildings"], city["neighbors"]]
        message = "|".join(",".join(map(str, field)) for field in fields)
        live = Civ6Env(empire=True, horizon=8)
        with patch.object(live.driver, "command", return_value=message), patch("bridge.live.time.sleep"):
            actual, _ = live.reset()
        np.testing.assert_array_equal(actual, expected)
        self.assertEqual(live.raw["remaining_turns"], 8)
        self.assertEqual(actual[BASE], 1)
        self.assertEqual(actual[0], 0)
        self.assertEqual(len(actual), 54)

    def test_countdown_and_saturation(self):
        env = BasinV2Env(8)
        for _ in range(2):
            obs, _ = env.reset(seed=710)
            for elapsed in range(9):
                self.assertEqual(obs[BASE], (8-elapsed)/8)
                self.assertEqual(obs[0], elapsed/8)
                self.assertEqual(env.raw["remaining_turns"], 8-elapsed)
                self.assertTrue(env.observation_space.contains(obs))
                if elapsed < 8:
                    obs, *_ = env.step(np.flatnonzero(env.action_masks())[0])
        city = env.raw["cities"][0]
        city["yields"]["food"] = 21
        city["food_surplus"] = -7
        a = env._observe(env.raw)
        city["yields"]["food"] = 29
        city["food_surplus"] = -12
        b = env._observe(env.raw)
        self.assertLess(a[5], b[5])
        self.assertLess(b[5], 1)
        self.assertLess(b[2], a[2])
        self.assertLess(a[2], 0)

    def test_versioned_transfer_and_rejection(self):
        torch.set_num_threads(1)
        old_env = BasinV2Env(8, version=V1)
        new_env = BasinV2Env(8)
        old = empire_model(None, old_env, 8, 42)
        del old.observation_version
        self.assertEqual(observation_version(old), V1)
        model = empire_model(None, new_env, 8, 42)
        self.assertEqual(observation_version(model), V2)
        transfer_policy(old, model)
        for name in ("policy_net", "value_net"):
            key = f"mlp_extractor.{name}.0.weight"
            original = old.policy.state_dict()[key]
            weights = model.policy.state_dict()[key]
            self.assertTrue(torch.equal(original[:, :BASE], weights[:, :BASE]))
            self.assertEqual(torch.count_nonzero(weights[:, BASE:BASE+EXTRA]), 0)
            self.assertTrue(torch.equal(original[:, BASE:], weights[:, BASE+EXTRA:]))
        with self.assertRaisesRegex(ValueError, "incompatible"):
            transfer_policy(model, old)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"source.zip"
            old.save(path)
            with self.assertRaisesRegex(ValueError, "Chargement incompatible"):
                empire_model(path, new_env, 8, 42)
            upgraded = empire_model(path, new_env, 8, 42, upgrade=True)
            self.assertEqual(upgraded.observation_version, V2)
            frozen = empire_model(path, new_env, 8, 42, frozen=True)
            self.assertEqual(frozen.observation_version, V1)
            self.assertEqual(new_env.observation_space.shape, (39,))
            old.observation_version = V2
            with self.assertRaisesRegex(ValueError, "incompatibles"):
                observation_version(old)
            model.observation_version = "v99"
            with self.assertRaisesRegex(ValueError, "inconnu"):
                observation_version(model)
