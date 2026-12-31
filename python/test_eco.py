import unittest
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import numpy as np
from stable_baselines3.common.vec_env import DummyVecEnv

from env.bassin import BasinEnv, EMPIRE_ITEMS
from env.civ6_env import Civ6Env
from training.eco import evaluate, save, train
from training.strategy import empire_model


class EcoTest(unittest.TestCase):
    def test_baselines_follow_objective(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"source.zip"
            model=empire_model(None,BasinEnv(4),4,42)
            model.preferences["TECH_TECH_MINING"]=.4
            model.baselines={"0":3.5}
            save(model,path)
            loaded=empire_model(path,BasinEnv(4),4,42)
            self.assertEqual(loaded.baselines,model.baselines)
            del model.objective
            legacy=Path(tmp)/"ancien.zip"
            save(model,legacy)
            migrated=empire_model(legacy,BasinEnv(4),4,42)
            self.assertEqual(migrated.objective,"economy_v1")
            self.assertEqual(migrated.preferences,model.preferences)
            self.assertEqual(migrated.baselines,{})

    def test_continents_resume(self):
        from training.continents import session,sources
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            champion=root/"champion.zip"
            champion.write_bytes(b"live")
            self.assertEqual(sources(root,champion),(champion,champion))
            candidate=root/"candidat.zip"
            candidate.write_bytes(b"validated")
            self.assertEqual(sources(root,champion),(candidate,candidate))
            archive=root/"simulation"
            archive.mkdir()
            trial=archive/"transfert.zip"
            trial.write_bytes(b"trial")
            (archive/"reference.zip").write_bytes(candidate.read_bytes())
            with patch("training.continents.train",return_value=archive) as train_mock:
                for gain in (.2,-.4):
                    report=dict(retenu=False,best_at=128,delta=gain,margin95=.5)
                    (archive/"bilan.json").write_text(json.dumps(report))
                    session(root,champion,{},42,256,16)
                    self.assertEqual(sources(root,champion),(trial if gain>0 else candidate,candidate))
                    candidate.write_bytes(b"replacement")
                    self.assertEqual(sources(root,champion),(candidate,candidate))
                    candidate.write_bytes(b"validated")
                self.assertEqual(train_mock.call_args.args[4],trial)
                self.assertEqual(train_mock.call_args.kwargs["incumbent"],candidate)
            self.assertEqual(champion.read_bytes(),b"live")

    def test_trial_compared_to_validated_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            reference=root/"candidat.zip"
            trial=root/"trial.zip"
            model=empire_model(None,BasinEnv(4),4,42)
            model.num_timesteps=40
            save(model,reference)
            model.num_timesteps=80
            save(model,trial)
            def score(agent,seeds,*args,**kwargs):
                return np.full(len(seeds),{40:10.,80:7.,88:9.}[agent.num_timesteps])
            with patch("training.eco.evaluate",side_effect=score):
                run=train(2,2,4,42,trial,root,incumbent=reference)
            report=json.loads((run/"bilan.json").read_text())
            self.assertEqual(report["objectif"],"economy_v1")
            self.assertEqual(report["delta"],-1)
            self.assertFalse(report["retenu"])
            self.assertEqual(reference.read_bytes(),(run/"reference.zip").read_bytes())

    def test_seed_and_end(self):
        a,b=BasinEnv(),BasinEnv()
        a.reset(seed=123)
        b.reset(seed=123)
        for turn in range(60):
            self.assertTrue(a.action_masks().any())
            self.assertFalse(a.action_masks()[5:9].any())
            action=np.flatnonzero(a.action_masks())[0]
            x,reward,end,truncated,info=a.step(action)
            y,other,*_=b.step(action)
            self.assertTrue(a.observation_space.contains(x))
            np.testing.assert_equal(x,y)
            self.assertEqual(reward,other)
            self.assertEqual(end,turn==59)
            self.assertFalse(truncated)
            self.assertTrue(all(t.pop>=1 for t in a.driver.towns))
            self.assertEqual(len(a.driver.sites)+len(a.driver.convoys)+len(a.driver.towns),14)

    def test_expansion(self):
        env=BasinEnv()
        env.reset(seed=3)
        settle=EMPIRE_ITEMS.index("UNIT_SETTLER")
        with self.assertRaises(ValueError):
            env.step(settle)
        for _ in range(40):
            mask=env.action_masks()
            env.step(settle if mask[settle] else np.flatnonzero(mask)[0])
        self.assertGreater(env.empire["villes"],1)

    def test_batch_transfer_without_game(self):
        with tempfile.TemporaryDirectory() as tmp, patch("socket.create_connection",side_effect=AssertionError):
            root=Path(tmp)
            model=empire_model(None,DummyVecEnv([lambda:BasinEnv(8)]*2),8,42)
            model.preferences["TECH_TECH_MINING"]=.4
            save(model,root/"batch.zip")
            live=Civ6Env(empire=True)
            loaded=empire_model(root/"batch.zip",live,60,42)
            self.assertEqual(loaded.objective,"economy_v1")
            self.assertEqual(loaded.n_envs,1)
            self.assertEqual(loaded.preferences,model.preferences)
            self.assertEqual(loaded.observation_space,live.observation_space)
            self.assertEqual(loaded.action_space,live.action_space)
            np.testing.assert_equal(evaluate(loaded,[5,6],12),evaluate(model,[5,6],12))
            with self.assertRaises(ValueError):
                train(games=5,batch=4,root=root)
