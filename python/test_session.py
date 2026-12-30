"""Test complet de 60 tours sans connexion ni action dans le jeu."""

import tempfile
import unittest
from contextlib import redirect_stdout, chdir
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from bridge.live import LiveGame


class SessionTest(unittest.TestCase):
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

    def run_session(self, auto):
        from training.train import main
        from sb3_contrib import MaskablePPO
        source = Path("checkpoints/simulation/capital_v1.zip").resolve()
        turn = 1

        def command(game, mode, expected=-1, action=0):
            nonlocal turn
            self.assertEqual(game.lan, not auto)
            self.assertEqual(game.solo_online, auto)
            if mode=="check":
                return "OK"
            if mode in ("poll","start"):
                return (f"{turn},3,2,5,0,0,8,7,3,4,5|0,0,1,0,0,0,0,0,0,0,0|"
                        f"{1+int(turn>=22)},{8+int(turn>=10)},4,3,1,0,0,0|"+("TECH_CURRENCY" if turn>=14 else ""))
            self.assertEqual(turn,expected)
            if mode=="act":
                self.assertEqual(action,2)
                return "BUILD"
            if mode=="explore":
                return "READY"
            self.assertEqual(mode,"finish")
            turn += 1
            return "END"

        with tempfile.TemporaryDirectory() as root, chdir(root), redirect_stdout(StringIO()), \
             patch.object(LiveGame,"command",command), patch("bridge.live.time.sleep"), \
             patch("bridge.launch.launch") as launch, \
             patch("sys.argv",["train","--live","--auto" if auto else "--lan","--resume",str(source),"--steps","60"]):
            main()
            self.assertEqual(turn,61)
            log = next(Path("logs/parties").glob("*.txt")).read_text(encoding="utf-8")
            self.assertEqual(log.count("Décision T"),60)
            self.assertEqual(log.count("Débloqué TECH_CURRENCY"),1)
            self.assertIn("BILAN | 60 tours confirmés",log)
            self.assertIn("T60 science",log)
            self.assertIn("Variation villes +1",log)
            if auto:
                import json
                from training.report import scores
                launch.assert_called_once()
                path = next(Path("logs/parties").glob("*.jsonl"))
                rows = [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines()]
                self.assertEqual(rows[1]["choice"], "BUILDING_MONUMENT")
                self.assertAlmostEqual(scores(path,60)[8], rows[9]["reward"]+.05)
                self.assertIn("Rapport traité",log)
                with self.assertRaises(ValueError):
                    scores(path,61)
            save = next(Path("checkpoints/live").glob("*.zip"))
            trained, initial = MaskablePPO.load(save), MaskablePPO.load(source)
            self.assertEqual(trained.num_timesteps, initial.num_timesteps+60)
            self.assertTrue(any(not a.equal(b) for a,b in
                                zip(trained.policy.parameters(), initial.policy.parameters())))


