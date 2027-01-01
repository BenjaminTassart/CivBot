import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import torch

from env.bassin_v2 import BasinV2Env
from training.benchmark import export
from training.evaluate_secondary import (SCALES, final_test, frozen, key, load_network,
                                         manifest, measure, paired, register, tuning_scores)
from training.secondary import FORMAT, Choice, Decision, advantages, features, loss, network, update
from training.train_secondary import LOTS, SEEDS, SOURCE_HASH


class SecondaryTest(unittest.TestCase):
    def test_manual_production_boundaries_ignore_learned_weights(self):
        env = BasinV2Env()
        self.addCleanup(env.close)
        env.reset(seed=101)
        world = env.driver
        town = world.towns[0]
        labels = ["UNIT_BUILDER", "UNIT_TRADER", "UNIT_SETTLER"]
        for group in ("CITY_NEW", "CITY_GROWN"):
            world.preferences[group+"_UNIT_BUILDER"] = 4.
            for turn, count, expected in ((38, 5, 2), (39, 5, 1), (38, 6, 1)):
                world.turn = turn
                world.towns = [town] * count
                choice = world.secondary_choice(town, group, [12, 13, 11], labels, [100, 0, 0])
                self.assertEqual(choice, expected)
        self.assertEqual(world.decisions, [])

    def test_manual_site_ties_and_rng_match_lot5_control(self):
        env = BasinV2Env()
        self.addCleanup(env.close)
        env.reset(seed=102)
        world = env.driver
        town = world.towns[0]
        world.preferences["SITE_A"] = 4.
        args = (town, "SITE", [1, 2, 3], ["A", "B", "C"], [1., 2., 2.])
        before = world.rng.bit_generator.state
        self.assertEqual(world.secondary_choice(town, "SITE", [1], ["A"], [0]), 0)
        self.assertEqual(world.rng.bit_generator.state, before)
        self.assertEqual(world.secondary_choice(*args), 1)
        after = world.rng.bit_generator.state
        self.assertEqual(world.decisions, [])
        world.rng.bit_generator.state = before
        self.assertEqual(Choice("regles")(world, *args), 1)
        self.assertEqual(world.rng.bit_generator.state, after)
        world.secondary = None
        world.secondary_choice(*args)
        self.assertEqual([d["group"] for d in world.decisions], ["SITE"])

    def test_capital_and_other_families_in_lot5_reference(self):
        env = BasinV2Env(manual_institutions=False)
        self.addCleanup(env.close)
        for seed in (103, 104):
            env.reset(seed=seed)
            world = env.driver
            action = world.legal[-1]
            with patch.object(world, "assign", wraps=world.assign) as assign:
                _, _, _, _, info = env.step(action)
            self.assertIs(assign.call_args_list[0].args[0], world.towns[0])
            self.assertEqual(assign.call_args_list[0].args[1], action)
            groups = {d["group"] for d in info["decisions"]}
            # Le premier dogme est imposé. Attendre une vraie bifurcation de l’arbre.
            self.assertNotIn("CIVIC", groups)
            for _ in range(env.horizon - 1):
                _, _, _, _, info = env.step(world.legal[0])
                groups.update(d["group"] for d in info["decisions"])
            self.assertTrue({"TECH", "CIVIC"} <= groups)
            self.assertTrue(any(g.startswith("SLOT_ECONOMIC_") for g in groups))
            self.assertTrue(groups.isdisjoint({"CITY_NEW", "CITY_GROWN", "SITE"}))

    def test_leave_one_out_and_discount(self):
        rewards = torch.tensor([[1., 1.], [0., 2.], [0., 6.]], requires_grad=True)
        a = advantages(rewards)
        self.assertFalse(a.requires_grad)
        self.assertAlmostEqual(a[0, 0].item(), torch.tanh(torch.tensor((1+.97-.97*4)/4)).item())
        self.assertAlmostEqual(a[2, 1].item(), torch.tanh(torch.tensor((6-1.5)/4)).item())
        with self.assertRaises(ValueError):
            advantages([[1.]])

    def test_weight_by_game_and_empty_history(self):
        x = torch.tensor(-1., requires_grad=True)
        d = Decision(0, x, 0., 2)
        r = [[1.], [2.], [3.]]
        expected = -advantages(r)[0, 0]/3
        objective = loss([[d, d, d], [], []], r)
        objective.backward()
        self.assertAlmostEqual(x.grad.item(), expected.item())
        self.assertEqual(loss([[], [], []], r).item(), 0.)

    def test_initial_policy_preserves_draws_and_separate_histories(self):
        model = network()
        choices = [Choice("train", model) for _ in range(2)]
        env = BasinV2Env()
        env.reset(seed=101)
        world = env.driver
        town = world.towns[0]
        labels = ["BUILDING_GRANARY", "BUILDING_MONUMENT"]
        priors = [.2, 0.]
        world.preferences = {"CITY_NEW_BUILDING_GRANARY": -.6}
        state = world.rng.bit_generator.state
        original = [world.choose("CITY_NEW", labels, priors) for _ in range(8)]
        world.rng.bit_generator.state = state
        new = [choices[0](world, town, "CITY_NEW", [1, 2], labels, priors) for _ in range(8)]
        self.assertEqual(original, new)
        self.assertFalse(choices[1].history)
        self.assertTrue(all(d.turn == 0 for d in choices[0].history))
        opt = torch.optim.Adam(model.parameters(), lr=.001)
        stats = update(model, opt, [c.history for c in choices], [[1.], [0.]])
        self.assertEqual(stats["norme_rms"], 0.)
        self.assertEqual(stats["decisions"], 8)
        self.assertTrue(all(not c.history for c in choices))
        self.assertEqual(opt.state[model[-1].weight]["step"].item(), 1)
        env.close()

    def test_corrected_argmax_and_forced_choice(self):
        env = BasinV2Env()
        env.reset(seed=111)
        world = env.driver
        town = world.towns[0]
        args = (town, "CITY_NEW", [1, 2], ["a", "b"], [.2, .2])
        world.secondary = Choice("argmax")
        self.assertEqual(world.secondary_choice(*args), 0)
        model = network()
        world.secondary = Choice("v1", model, 2.)
        self.assertEqual(world.secondary_choice(*args), 0)
        with torch.no_grad():
            model[0].weight.zero_()
            model[0].bias.zero_()
            model[0].weight[0, 10+2] = 1.
            model[-1].weight[0, 0] = 1.
        self.assertEqual(world.secondary_choice(*args), 1)
        self.assertEqual(world.secondary.history, [])
        world.secondary = lambda *args: -1
        self.assertEqual(world.secondary_choice(town, "SITE", [1], ["a"], [0]), 0)
        with self.assertRaises(ValueError):
            world.secondary_choice(*args)
        env.close()

    def test_features_use_actual_cost_and_routes(self):
        env = BasinV2Env()
        env.reset(seed=102)
        world = env.driver
        town = world.towns[0]
        town.work = 4
        jobs = features(world, town, "CITY_GROWN", [11, 12])
        self.assertAlmostEqual(jobs[0, 3].item(), (world.project_cost(11)-4)/100)
        self.assertGreater(jobs[1, 4], 0)
        sites = world.sites_for(town)
        self.assertGreater(len(sites), 1)
        x = features(world, town, "SITE", sites)
        self.assertEqual(x.shape[1], jobs.shape[1])
        for option, row in zip(sites, x):
            score, _, q, path = option
            self.assertAlmostEqual(row[8].item(), len(path)/7)
            self.assertAlmostEqual(row[5].item(), float(world.fresh_water(q)))
            self.assertAlmostEqual(score, .14*12*(row[6]+row[7]).item()
                                   + row[5].item() - .23*14*row[9].item(), places=5)
        env.close()

    def test_disjoint_maps(self):
        worlds = set()
        row = dict(graine=1, graine_monde=77)
        register(worlds, [row], [1])
        with self.assertRaises(ValueError):
            register(worlds, [dict(row, graine=2)], [2])
        with self.assertRaises(ValueError):
            register(set(), [row], [3])

    def test_no_final_evaluation_before_freeze_or_after_changes(self):
        with tempfile.TemporaryDirectory() as tmp, patch("training.evaluate_secondary.measure") as measure:
            root = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                final_test(root, 1)
            rows = [{key(seed, k): 1. for seed in SEEDS for k in SCALES}]
            for seed in SEEDS:
                (root/f"final_{seed}.pt").write_bytes(b"fixture")
            export(root/"reglage.csv", rows)
            record = manifest(root, rows)
            self.assertEqual(record["coefficient"], 1.)
            (root/"fige.json").write_text(json.dumps(dict(record, date_utc="test")), encoding="utf-8")
            self.assertEqual(frozen(root)[0], 1.)
            (root/"reglage.csv").write_bytes(b"")
            with self.assertRaises((ValueError, KeyError)):
                frozen(root)
            measure.assert_not_called()

    def test_common_scale_and_paired_summary(self):
        rows = [{key(s, k): 1. if k == .5 else 0. for s in SEEDS for k in SCALES}]
        scores = tuning_scores(rows)
        self.assertEqual(max(scores, key=scores.get), .5)
        test = [dict(actuel=x, argmax=x+1., regles=x+2.,
                     **{f"v1_{s}": x+i for i, s in enumerate(SEEDS)}) for x in (0., 1000.)]
        stats = {r["mesure"]: r for r in paired(test)}
        self.assertEqual(stats["v1_moins_argmax"]["ic95_haut"], 0.)
        self.assertEqual(stats["v1_moins_regles"]["ic95_bas"], -1.)

    def test_only_final_weights_and_no_replay(self):
        seed = next(iter(SEEDS))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/f"final_{seed}.pt"
            model = network()
            data = dict(version=FORMAT, seed=seed, source=SOURCE_HASH, state=model.state_dict())
            torch.save(dict(data, updates=LOTS-1), path)
            with self.assertRaises(ValueError):
                load_network(root, seed)
            torch.save(dict(data, updates=LOTS), path)
            loaded = load_network(root, seed)
            self.assertFalse(loaded.training)
            for original, fixed in zip(model.parameters(), loaded.parameters()):
                self.assertFalse(fixed.requires_grad)
                self.assertTrue(torch.equal(original, fixed))
            results = root/"test.csv"
            results.touch()
            with self.assertRaises(FileExistsError):
                measure(root, [100], 1., 1, results, set())
