"""Test complet de 60 tours sans connexion ni action dans le jeu."""

import json
import tempfile
import unittest
from contextlib import redirect_stdout, chdir
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

from bridge.live import LiveGame


class SessionTest(unittest.TestCase):
    def test_same_transition_in_simulation_live_and_report(self):
        from bridge.journal import Journal
        from env.bassin import BasinEnv
        from env.civ6_env import Civ6Env
        from training.report import Report, scores

        live = Civ6Env(empire=True)
        mask = ",".join(str(int(i == 2)) for i in range(len(live.items)))
        first = f"1,3,2,5,0,0,8,7,3,4,5|{mask}|1,8,4,3,1,0,0,0|"
        second = f"2,4,-1,-2,1,0,7,7,3,4,5|{mask}|2,12,6,5,1,0,0,0|CIVIC_FEUDALISM"
        replies = [first, first, "BUILD", "READY", "END", second, second]
        with tempfile.TemporaryDirectory() as root, redirect_stdout(StringIO()), \
             patch.object(live.driver, "command", side_effect=replies), patch("bridge.live.time.sleep"):
            live.driver.journal = Journal("Test", 1, root)
            report = Report(live.driver.journal, 1)
            live.reset(seed=42)
            report.begin(live.items)
            mask = live.action_masks()
            _, direct, _, _, info = live.step(2)
            report.transition(info, 2, mask)
            before, after = map(json.loads, report.path.read_text(encoding="utf-8").splitlines())

            # Rejouer les deux états observés dans Bassin, sans tirage de carte.
            simulation = BasinEnv()
            with patch.object(simulation.driver, "start", return_value=before), \
                 patch.object(simulation.driver, "advance", return_value=after):
                simulation.reset()
                _, simulated, _, _, details = simulation.step(2)
            self.assertEqual(details["objective"], "economy_v1")
            self.assertAlmostEqual(direct, .12*(26.75-21.85) + .006*26.75 - .08 - .12)
            self.assertEqual(simulated, direct)
            self.assertEqual(report.finish(), [direct])
            self.assertEqual(scores(report.path, 1, rescore=True), [direct])

    def test_lan_refused_before_model(self):
        from training.train import main
        with tempfile.TemporaryDirectory() as root, chdir(root), redirect_stdout(StringIO()), \
             patch("bridge.live.socket.create_connection",side_effect=ConnectionRefusedError(10061,"refus")), \
             patch("training.train.MaskablePPO.load") as load, \
             patch("sys.argv",["train","--live","--lan","--resume","model.zip"]):
            with self.assertRaisesRegex(ConnectionError,"4318"):
                main()
            load.assert_not_called()
            log = next(Path("logs/parties").glob("*.txt")).read_text(encoding="utf-8")
            self.assertIn("10061",log)
            self.assertIn("choisir 4",log)
            self.assertIn("0 tours confirmés",log)

    def test_sixty(self):
        self.run_session(False)

    def test_auto(self):
        self.run_session(True)

    def test_replay(self):
        self.run_session(True, 6)

    def test_auto_and_loop_choose_validated_model(self):
        from training.strategy import Validation
        from training.train import main
        identity = "123|456|LEADER_TRAJAN"
        with tempfile.TemporaryDirectory() as root, chdir(root), redirect_stdout(StringIO()), \
             patch("bridge.launch.launch"), patch("bridge.replay.Replay") as replay, \
             patch("bridge.replay.menu", return_value="1|"+identity), \
             patch.object(LiveGame, "command", return_value="OK"), \
             patch.object(LiveGame, "context", 7, create=True), \
             patch("training.strategy.empire_model", side_effect=StopIteration) as load:
            replay.return_value.seeds = identity
            replay.return_value.path = Path("nouvelle.Civ6Save")
            folder = Path("checkpoints/live/empire")
            folder.mkdir(parents=True)
            older, newer = folder/"civbot_01.zip", folder/"civbot_02.zip"
            older.write_bytes(b"ancien")
            newer.write_bytes(b"recent")
            (folder/"civbot_03.tmp.zip").write_bytes(b"incomplet")

            def selected(attempts, *extra):
                args = ["train", "--live", "--auto", "--attempts", attempts, *extra]
                with patch("sys.argv", args), self.assertRaises(StopIteration):
                    main()  # Arrêt au chargement du modèle, avant le premier ordre.
                return Path(load.call_args.args[0])

            self.assertEqual(selected("1"), newer)
            ranking = Validation()
            for score in [6, 5, 4]:
                winner = ranking.add(older, score, "serie", Mock(), identity=identity)
            for attempts in ("1", "0"):
                self.assertEqual(selected(attempts), winner)
                self.assertEqual(selected(attempts, "--resume", str(newer)), newer)
            winner.write_bytes(b"invalide")
            self.assertEqual(selected("0"), newer)

    def run_session(self, auto, attempts=1):
        from training.train import main
        from sb3_contrib import MaskablePPO
        source = Path("checkpoints/simulation/capital_v1.zip").resolve()
        folder = Path("checkpoints/live/empire" if auto else "checkpoints/live")
        turn = 1

        def command(game, mode, expected=-1, action=0):
            nonlocal turn
            self.assertEqual(game.lan, not auto)
            self.assertEqual(game.solo_online, auto)
            if mode=="check":
                game.context = 7
                return "OK"
            if mode in ("poll","start"):
                legal = {2,11,12} if auto and turn>1 else {2}
                mask = ",".join("1" if i in legal else "0" for i in range(len(game.items)))
                return (f"{turn},3,2,5,0,0,8,7,3,4,5|{mask}|"
                        f"{1+int(turn>=22)},{8+int(turn>=10)},4,3,1,0,0,0|"+("TECH_CURRENCY" if turn>=14 else ""))
            self.assertEqual(turn,expected)
            if mode=="act":
                if attempts > 1:
                    self.assertTrue(replay.path.exists())
                if auto and turn>1:
                    self.assertIn(action,(2,11,12))
                    if turn==2:
                        game.decision("IA TECH 1 TECH_MINING=0.5,TECH_POTTERY=0.5")
                    return "PLAN|"+game.items[action]+"|11"
                self.assertEqual(action,2)
                return "BUILD"
            if mode=="explore":
                return "READY"
            self.assertEqual(mode,"verify" if auto and turn>1 else "finish")
            turn += 1
            return "END"

        from bridge.replay import Replay, IDENTITY
        replay = Replay(Path("."))
        def menu(game, context, code):
            nonlocal turn
            if code == IDENTITY:
                return f"{turn}|123|456"
            self.assertIn(replay.path.stem, code)
            if "Network.SaveGame" in code:
                self.assertEqual(turn, 1)
                self.assertFalse(replay.path.exists())
                replay.path.write_bytes(b"CIV6"+bytes(2000))
                return "SAVING"
            self.assertIn("Network.LoadGame", code)
            self.assertEqual(turn, 61)
            self.assertTrue(any(folder.glob("*.zip")))
            turn = 1
            return "LOADING"

        with tempfile.TemporaryDirectory() as root, chdir(root), redirect_stdout(StringIO()), \
             patch.object(LiveGame,"command",command), patch("bridge.live.time.sleep"), \
             patch("bridge.replay.Replay", return_value=replay), patch("bridge.replay.menu", menu), \
             patch("bridge.replay.enable_start", return_value=True), \
             patch("bridge.launch.launch") as launch, \
             patch("sys.argv",["train","--live","--auto" if auto else "--lan","--resume",str(source),"--steps","60","--attempts",str(attempts)]):
            main()
            self.assertEqual(turn,61)
            log = next(Path("logs/parties").glob("*.txt")).read_text(encoding="utf-8")
            self.assertEqual(log.count("Décision T"),60)
            self.assertEqual(log.count("Débloqué TECH_CURRENCY"),1)
            self.assertIn("BILAN | 60 tours confirmés",log)
            self.assertIn("T60 science",log)
            self.assertIn("Variation villes +1",log)
            if auto:
                from training.report import scores
                self.assertEqual([call.kwargs["reloading"] for call in launch.call_args_list],
                                 [False] + [True]*(attempts-1))
                self.assertEqual(len(list(Path("logs/parties").glob("*.jsonl"))), attempts)
                path = next(Path("logs/parties").glob("*.jsonl"))
                rows = [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines()]
                self.assertEqual(rows[1]["choice"], "BUILDING_MONUMENT")
                self.assertEqual(rows[2]["decisions"][0]["group"], "TECH")
                self.assertIn("UNIT_SETTLER",rows[2]["options"])
                self.assertTrue(all(row["objective"] == "economy_v1" for row in rows))
                self.assertTrue(all(row["observation_version"] == "v2" for row in rows))
                self.assertEqual([row["remaining_turns"] for row in rows], list(range(60, -1, -1)))
                self.assertEqual(scores(path,60), [row["reward"] for row in rows[1:]])
                # T9 → T10, la production de l'empire passe de 8 à 9.
                self.assertAlmostEqual(rows[9]["reward"], .12 + .006 * 22.85)
                # Même transition dans un rapport historique, avant la correction à la relecture.
                legacy = Path("ancien.jsonl")
                for version in (None, "legacy"):
                    old = [row.copy() for row in rows]
                    for row in old:
                        if version is None:
                            del row["objective"]
                        else:
                            row["objective"] = version
                    legacy.write_text("\n".join(map(json.dumps, old)), encoding="utf-8")
                    self.assertAlmostEqual(scores(legacy,60)[8], rows[9]["reward"]+.05)
                self.assertIn("Rapport traité",log)
                with self.assertRaises(ValueError):
                    scores(path,61)
            saves = sorted(folder.glob("*.zip"))
            self.assertEqual(len(saves), min(attempts,3))
            if attempts > 1:
                import csv
                summary = next(Path("logs/parties").glob("*.csv"))
                with summary.open(encoding="utf-8-sig") as stream:
                    rows = list(csv.DictReader(stream, delimiter=";"))
                self.assertEqual([r["modele"] for r in rows], [p.name for p in saves]+[saves[-1].name]*3)
                self.assertEqual([r["phase"] for r in rows], ["apprentissage"]*3+["validation"]*3)
                self.assertTrue(all(r["objectif"] == "economy_v1" for r in rows))
                self.assertTrue(all(r["choix_capitale"]=="59" and r["autres_choix"]=="1" for r in rows))
                self.assertEqual(next((folder/"best").glob("*.zip")).read_bytes(), saves[-1].read_bytes())
                record = (folder/"best"/replay.path.stem).with_suffix(".json")
                metadata = json.loads(record.read_text(encoding="utf-8"))
                self.assertEqual(metadata["context"], dict(identity="123|456", steps=60,
                                                           seed=42, objective="economy_v1"))
                self.assertAlmostEqual(metadata["score"], float(rows[-1]["score"]), delta=.00051)
            save = saves[-1]
            trained, initial = MaskablePPO.load(save), MaskablePPO.load(source)
            self.assertEqual(trained.objective, "economy_v1")
            self.assertEqual(trained.observation_version, "v2")
            if auto:
                self.assertGreater(trained.preferences["TECH_TECH_MINING"],0)
            self.assertEqual(trained.num_timesteps, initial.num_timesteps+60*len(saves))
            self.assertTrue(any(not a.equal(b) for a,b in
                                zip(trained.policy.parameters(), initial.policy.parameters())))


