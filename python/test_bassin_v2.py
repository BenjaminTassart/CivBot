import json
import tempfile
import unittest
from contextlib import chdir,redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import numpy as np
import torch

from bridge.live import LiveGame
from env.valley import Valley,Tile,neighbors,distance,disk
from env.bassin_v2 import BasinV2Env,SCIENCE
from training.hybrid import campaign,contest
from training.calibrate import observations,costs
from training.eco import save
from training.strategy import empire_model


class ValleyTest(unittest.TestCase):
    def test_online_growth_and_districts(self):
        from env.online_rules import growth_cost,growth_ratio,district_limit
        self.assertEqual([growth_cost(n) for n in range(1,5)],[7,12,16,22])
        self.assertEqual([growth_ratio(n,5) for n in (3,4,5,9,10)],[1,.5,.25,.25,0])
        self.assertEqual([district_limit(n) for n in (1,3,4,6,7)],[1,1,2,2,3])

    def test_online_costs_ignore_empirical_multiplier(self):
        from env.online_rules import production_bonus
        e=BasinV2Env(profile={"economy":3,"costs":{"UNIT_BUILDER":1.8}})
        e.reset(seed=42)
        b=e.driver
        t=b.towns[0]
        for job,cost in ((1,32),(4,45),(11,40),(12,25)):
            b.assign(t,job)
            self.assertEqual(t.cost,cost)
        b.policy="POLICY_SERFDOM"
        t.work=t.cost
        b.finish(t)
        self.assertEqual(t.crew,5)
        b.assign(t,12)
        self.assertEqual(t.cost,27)
        b.completed[11]=2
        b.assign(t,11)
        self.assertEqual(t.cost,70)
        self.assertEqual(production_bonus(12,b.policy),0)
        self.assertEqual(production_bonus(12,"POLICY_ILKUM"),.30)
        self.assertEqual(production_bonus(11,"POLICY_COLONIZATION"),.50)
        b.focus["TECH"]="TECH_MINING"
        b.events.add("mine")
        b.progress(SCIENCE,"TECH",11)
        self.assertNotIn("TECH_MINING",b.known)
        b.progress(SCIENCE,"TECH",12)
        self.assertIn("TECH_MINING",b.known)

    def test_smooth_rates_and_growth(self):
        profile={"economy":2,"rates":{"gold":[1.,2.,3.]}}
        e=BasinV2Env(profile=profile)
        e.reset(seed=42)
        b=e.driver
        b.turn=20
        b.prepare()
        gold=b.totals[4]
        b.turn=21
        b.prepare()
        self.assertAlmostEqual(b.totals[4]/gold,1.475/1.425)
        b.towns[0].reserve=7
        b.rates_now[0][0]=2
        b.advance(21,b.legal[0])
        self.assertEqual(b.towns[0].pop,2)

    def test_group_by_save(self):
        from training.calibrate import split_starts
        with tempfile.TemporaryDirectory() as tmp:
            games=[]
            for i,key in enumerate(["abc","def","abc","fed"]):
                p=Path(tmp)/f"partie_{i}.txt"
                p.write_text(f"sauvegarde CivBot_T1_{key}.Civ6Save")
                games.append((p.with_suffix(".jsonl").name,[]))
            fit,control=split_starts(games,tmp)
            self.assertEqual(control,[[games[0],games[2]]])
            self.assertEqual(fit,[[games[1]],[games[3]]])

    def test_reject_worse_control(self):
        from training.calibrate import calibrate
        previous=dict(rates={"food":[1,1,1]},costs={"UNIT_BUILDER":1.1})
        a=np.ones((3,7))
        with patch("training.calibrate.observations",return_value=[1]), \
             patch("training.calibrate.split_starts",return_value=([[("a",[])]],[[("b",[])]])), \
             patch("training.calibrate.start_kind",return_value="standard"), \
             patch("training.calibrate.target",return_value=a), \
             patch("training.calibrate.assess",side_effect=[.20,.25,.20,.10,.20]), \
             patch("training.calibrate.simulate",side_effect=[2*a]+[a]*8):
            profile=calibrate(None,previous=previous)
            self.assertFalse(profile["changed"])
            self.assertEqual(profile["rates"],previous["rates"])
            self.assertEqual(profile["costs"],previous["costs"])
            self.assertGreater(profile["proposed"],profile["after"])

    def test_seeded_start_profiles(self):
        settings={"starts":{k:{"kind":k,"economy":2} for k in ("standard","fertile")}}
        e=BasinV2Env(profile=settings)
        def starts():
            values=[]
            for seed in range(12):
                e.reset(seed=seed)
                values.append(e.driver.trace()["depart"])
            return values
        self.assertEqual(starts(),starts())
        self.assertEqual(set(starts()),set(settings["starts"]))

    def test_hex_and_pm(self):
        world=Valley(np.random.default_rng(42))
        self.assertEqual(len(world.tiles),469)
        self.assertEqual(len(disk((0,0),2)),19)
        self.assertTrue(all(distance((0,0),q)==1 for q in neighbors((0,0))))
        world.tiles={(0,0):Tile("plaine"),(1,0):Tile("crete"),(2,0):Tile("plaine"),
                     (0,1):Tile("plaine"),(1,1):Tile("bois")}
        path=world.route(world.paths((0,0)),(2,0))
        self.assertEqual(path,[(0,1),(1,1),(2,0)])
        self.assertEqual(world.move(path),1)
        self.assertEqual(world.move(path,road=True),0)
        self.assertEqual(world.tiles[1,1].cost,1)
        self.assertEqual(world.move(path),1)
        self.assertFalse(path)
        self.assertEqual(world.adjacency((0,0),14),1)

    def test_growth_and_economy(self):
        seen=set()
        for seed in range(5):
            env=BasinV2Env()
            rng=np.random.default_rng(seed)
            env.reset(seed=seed)
            b=env.driver
            for turn in range(60):
                legal=b.legal
                action=next((k for k in (11,13,12,14) if k in legal),legal[0]) if seed==0 else int(rng.choice(legal))
                obs,reward,end,_,_=env.step(action)
                self.assertTrue(env.observation_space.contains(obs))
                self.assertEqual(end,turn==59)
                self.assertTrue(np.isfinite(reward))
                plots=[q for t in b.towns for q in t.plots]
                self.assertEqual(len(set(plots)),len(plots))
                self.assertTrue(all(t.pop>=1 and len(t.plots)<=t.pop and
                                    t.housing>=(5 if t.water else 2) for t in b.towns))
                self.assertTrue(all(0<=u.pm<=2 for u in b.convoys))
                seen.update(u.kind for u in b.convoys)
                if b.routes: seen.add("route")
                if any(b.envoys.values()): seen.add("partenaire")
                if any(t.governor for t in b.towns): seen.add("gouverneur")
                if b.adjacencies: seen.add("quartier")
            self.assertTrue(b.pantheon and b.boosts)
            json.dumps(b.trace())
        self.assertTrue({"route","worker","pioneer","partenaire","gouverneur","quartier"}<=seen)

    def test_research_and_cost(self):
        e=BasinV2Env(profile={"costs":{"UNIT_BUILDER":1.5}})
        e.reset(seed=42)
        b=e.driver
        b.assign(b.towns[0],12)
        self.assertEqual(b.towns[0].cost,31.5)
        b.focus["TECH"]="TECH_MINING"
        b.progress(SCIENCE,"TECH",18)
        self.assertNotIn("TECH_MINING",b.known)
        b.events.add("mine")
        b.progress(SCIENCE,"TECH",18)
        self.assertIn("TECH_MINING",b.known)
        self.assertIn("TECH_MINING",b.boosts)

    def test_ignore_incomplete_and_infer_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"partie_x.txt").write_text("absence de barbares vérifiée\nBILAN | 60 tours confirmés",encoding="utf-8")
            e=BasinV2Env()
            e.reset(seed=1)
            rows=[]
            for n in range(1,62):
                x=e.driver.snapshot()
                x.update(turn=n,from_turn=n-1,order="UNIT_BUILDER" if n==2 else "PASS")
                x["cities"][0]["yields"]["production"]=8
                x["empire"]["chantier"]=5 if n in (2,3) else 0
                rows.append(json.dumps(x))
            path=root/"partie_x.jsonl"
            path.write_text("\n".join(rows[:-1]),encoding="utf-8")
            self.assertEqual(observations(root),[])
            path.write_text("\n".join(rows),encoding="utf-8")
            estimated,counts=costs(observations(root))
            self.assertEqual(counts["UNIT_BUILDER"],1)
            self.assertGreater(estimated["UNIT_BUILDER"],1)

    def test_contest_requires_win_and_mean(self):
        class Series:
            def play(self,path,seed,role):
                value=0 if role=="reference" else [1,1,-9][seed]
                return {"score":value}
        with tempfile.TemporaryDirectory() as tmp:
            result=contest(Series(),"a","b",0,3,Path(tmp))
            self.assertFalse(result["retained"])

    def test_resume_after_three_validations(self):
        from bridge.replay import Replay
        from training.hybrid import RealSeries,store_json
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp), \
             patch("bridge.replay.save_folder",return_value=Path(".")), \
             patch("training.hybrid.calibrate",return_value={}), \
             patch("training.hybrid.empire_model"),patch("training.hybrid.train") as train:
            root=Path("out")
            run=root/"cycle"
            run.mkdir(parents=True)
            r=Replay()
            r.path.write_bytes(b"CIV6"+bytes(2000))
            store_json(root/"en_cours.json",dict(run=run.name,seed=10,pairs=3,passed=True,
                       start=1,save=r.path.name,signature=r.signature(),seeds="1|2|leader"))
            for name in ("apprentissage.json","calibrage.json"):
                store_json(run/name,{})
            ref,alt=run/"reference.zip",run/"apres_jeu.zip"
            ref.write_bytes(b"ref")
            alt.write_bytes(b"alt")
            def result(path,seed,role):
                return dict(model=str(path),seed=seed,role=role,score=int(path==alt))
            # Ces trois essais interrompus ont des scores historiques incompatibles.
            reports=Path("logs/parties")
            reports.mkdir(parents=True)
            trials=[result(ref,110,"reference"),result(alt,110,"candidat"),result(alt,111,"candidat")]
            for i,trial in enumerate(trials):
                trial["report"]=f"ancien_{i}.jsonl"
                production=10 if trial["role"]=="candidat" else 0
                trial["score"]=-production
                rows=[dict(turn=t,empire=dict(production=production,science=0,culture=0),
                           cities=[dict(population=1,food_surplus=0)],gold_per_turn=0)
                      for t in range(1,62)]
                (reports/trial["report"]).write_text("\n".join(map(json.dumps,rows)),encoding="utf-8")
            store_json(run/"essais.json",trials)
            with patch.object(RealSeries,"play",side_effect=result) as play:
                campaign(root=root,continue_cycle=True)
                self.assertEqual([c.args for c in play.call_args_list],
                    [(ref,111,"reference"),(ref,112,"reference"),(alt,112,"candidat")])
            train.assert_not_called()
            decision=json.loads((run/"decision.json").read_text(encoding="utf-8"))
            self.assertEqual(decision["objective"],"economy_v1")
            self.assertAlmostEqual(decision["differences"][0],60*.006*10)
            self.assertEqual((root/"champion.zip").read_bytes(),b"alt")
            self.assertFalse((root/"en_cours.json").exists())

    def test_two_cycles_with_simulated_game(self):
        torch.set_num_threads(1)
        def start(game,rng):
            # Civ VI reste ouvert après la 60e transition, sans reset de Gym.
            game.world=BasinV2Env(61).driver
            game.world.preferences={}
            game.journal.last=game.world.start(np.random.default_rng(4))
            return game.journal.last
        def advance(game,turn,action):
            game.journal.last=game.world.advance(turn,action)
            game.journal.turns+=1
            game.decisions=game.world.decisions
            return game.journal.last
        def fake_train(games,batch,horizon,seed,source,root,profile):
            folder=root/str(seed)
            folder.mkdir()
            (folder/"bilan.json").write_text('{"best_at":0}')
            return folder
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp), redirect_stdout(StringIO()), \
             patch("training.hybrid.launch") as launch,patch("training.hybrid.train",fake_train), \
             patch("training.hybrid.calibrate",return_value={}) as fit, \
             patch("bridge.replay.save_folder",return_value=Path(".")), \
             patch("bridge.replay.Replay.prepare"),patch("bridge.replay.Replay.reload") as reload_game, \
             patch.object(LiveGame,"command",return_value="OK"),patch.object(LiveGame,"start",start), \
             patch.object(LiveGame,"advance",advance):
            save(empire_model(None,BasinV2Env(),60,3),Path("initial.zip"))
            last=campaign(16,16,2,2,seed=10,root=Path("out"),source=Path("initial.zip"))
            self.assertEqual(launch.call_count,10)
            self.assertEqual(reload_game.call_count,9)
            self.assertTrue((last/"decision.json").is_file())
            self.assertTrue(Path("out/champion.zip").is_file())
            self.assertEqual(len(list(Path("logs/parties").glob("*.jsonl"))),10)
            self.assertGreaterEqual(fit.call_count,3)
