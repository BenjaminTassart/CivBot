import csv
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from bridge.live import LiveGame
from bridge.observe import Observer
from env.civ6_env import EMPIRE_ITEMS
from training.strategy import update_preferences, Validation
from test_empire import LuaRuntime


class LearningTest(unittest.TestCase):
    def test_credit_and_baseline(self):
        game = LiveGame(EMPIRE_ITEMS)
        game.decision("IA CITY_NEW 2 UNIT_BUILDER=0.4,UNIT_SETTLER=0.6")
        model = SimpleNamespace(preferences={}, baselines={})
        update_preferences(model, [game.decisions, []], [0, 3])
        first = model.preferences["CITY_NEW_UNIT_SETTLER"]
        self.assertGreater(first, 0)
        self.assertLess(model.preferences["CITY_NEW_UNIT_BUILDER"], 0)
        update_preferences(model, [game.decisions, []], [0, 1])
        self.assertLess(model.preferences["CITY_NEW_UNIT_SETTLER"], first)

    def test_best_is_frozen(self):
        with tempfile.TemporaryDirectory() as root:
            ranking = Validation()
            model = Path(root)/"candidate.zip"
            best = Path(root)/"best"/"series.zip"
            for payload,scores in [(b"one",[5,4,3]),(b"two",[9,1,1]),(b"three",[6,6,6])]:
                model.write_bytes(payload)
                for score in scores:
                    ranking.add(model,score,"series",Mock())
                self.assertEqual(best.read_bytes(),b"three" if payload==b"three" else b"one")

    def test_champion_survives_restart_and_newer_regression(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            identity = "123|456|LEADER_TRAJAN"
            older = folder/"civbot_20260101.zip"
            older.write_bytes(b"champion")
            first = Validation()
            for score in [6, 5, 5]:
                winner = first.add(older, score, "serie1", Mock(), identity=identity)
            newer = folder/"civbot_20260102.zip"
            newer.write_bytes(b"regression")
            restarted = Validation()
            # La nouvelle série a un autre nom de sauvegarde sur le même départ.
            for score in [8, 4, 3]:
                retained = restarted.add(newer, score, "serie2", Mock(), identity=identity)
            self.assertEqual(retained, winner)
            self.assertEqual(restarted.best, 16/3)
            self.assertEqual(Validation().champion(folder, identity), (winner, 16/3))
            self.assertEqual(winner.read_bytes(), b"champion")
            self.assertFalse((folder/"best"/"serie2.zip").exists())

    def test_separate_validation_contexts(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            model = folder/"civbot_1.zip"
            model.write_bytes(b"source")
            first = Validation()
            for score in [100, 100, 100]:
                winner = first.add(model, score, "serie1", Mock(), identity="1|2|A")
            for ranking, identity in [(Validation(), "9|2|A"), (Validation(), "1|9|A"),
                                      (Validation(), "1|2|B"), (Validation(steps=30), "1|2|A"),
                                      (Validation(seed=7), "1|2|A")]:
                self.assertEqual(ranking.champion(folder, identity), (winner, float("-inf")))
            other = Validation(objective="autre")
            self.assertEqual(other.champion(folder, "1|2|A"), (None, float("-inf")))
            for score in [-1, -2, -3]:
                second = first.add(model, score, "serie2", Mock(), identity="9|2|A")
                third = other.add(model, score, "serie3", Mock(), identity="1|2|A")
            self.assertNotEqual(second, winner)
            self.assertEqual(Validation().champion(folder, "1|2|A"), (winner, 100))
            self.assertEqual(Validation().champion(folder, "9|2|A"), (second, -2))
            self.assertEqual(other.champion(folder, "1|2|A"), (third, -2))

    def test_historical_validation_transfers_no_score(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            best = folder/"best"
            best.mkdir()
            old = best/"CivBot_T1_0123456789abcdef.zip"
            old.write_bytes(b"ancien")
            ranking = Validation()
            self.assertEqual(ranking.champion(folder, "1|2|A"), (None, float("-inf")))
            old.with_suffix(".txt").write_text(
                "Validation sur 3 essais | moyenne 99.000 | meilleure moyenne 99.000 | civbot_01.zip\n",
                encoding="utf-8")
            self.assertEqual(ranking.champion(folder, "1|2|A"), (old, float("-inf")))
            model = folder/"civbot_02.zip"
            model.write_bytes(b"nouveau")
            for score in [1, 2, 3]:
                winner = ranking.add(model, score, "serie", Mock(), identity="1|2|A")
            self.assertEqual(ranking.champion(folder, "1|2|A"), (winner, 2))
            self.assertEqual(old.read_bytes(), b"ancien")

    @unittest.skipUnless(LuaRuntime, "Installer lupa pour tester Lua")
    def test_live_empire_choices(self):
        game = LiveGame(EMPIRE_ITEMS)
        game.sock = object()
        game.context = 2
        game.preset = True
        game.configure_strategy({"CITY_NEW_UNIT_SETTLER": 4}, 42)
        lua = LuaRuntime()
        lua.execute("""
        local function yes() return true end
        local function no() return false end
        local function zero() return 0 end
        local function self(x) return x end
        local function rows(t)
            return setmetatable(t,{__call=function()
                local i=0
                return function() i=i+1; return t[i] end
            end})
        end
        GameConfiguration={IsHotseat=no,IsAnyMultiplayer=no}
        Game={GetLocalPlayer=zero,GetCurrentGameTurn=function() return 10 end,IsAllowStrategicCommands=yes}
        requests={}
        UI={IsProcessingMessages=no,RequestPlayerOperation=function(id,op,params)
            table.insert(requests,params[1] or params[3]) end}
        local cities={}
        for i=1,2 do
            cities[i]={GetID=function() return i end,GetName=function() return 'City'..i end,
                GetBuildQueue=self,GetPopulation=function() return 2 end,
                GetSize=zero,GetCurrentProductionTypeHash=zero,GetYield=zero,CanProduce=yes,
                GetOwner=zero,GetGrowth=self,GetFoodSurplus=zero}
        end
        local p={IsTurnActive=yes,GetCities=self,GetCapitalCity=function() return cities[1] end,
            GetUnits=function() return {Members=function() return ipairs({}) end} end,
            Members=function() return ipairs(cities) end,GetTrade=self,GetOutgoingRouteCapacity=zero,
            GetTechs=self,GetCulture=self,GetTreasury=self,HasTech=no,HasCivic=no,
            CanResearch=yes,HasBoostBeenTriggered=no,CanProgress=yes,
            GetResearchingTech=function() return -1 end,GetProgressingCivic=function() return -1 end,
            GetGoldYield=zero,GetTotalMaintenance=zero,GetScienceYield=zero,GetCultureYield=zero}
        Players={[0]=p}
        GameInfo={Units={UNIT_BUILDER={Hash=1},UNIT_SETTLER={Hash=2},UNIT_TRADER={Hash=3}},
            Districts={DISTRICT_CAMPUS={Hash=9,Index=9}},Buildings={BUILDING_GRANARY={Hash=4}},
            Technologies=rows({{TechnologyType="TECH_MINING",Index=1,Hash=11},
                               {TechnologyType="TECH_POTTERY",Index=2,Hash=12}}),
            Civics=rows({CIVIC_FEUDALISM={Index=1,Hash=20},CIVIC_CODE_OF_LAWS={Index=2,Hash=21}})}
        YieldTypes={SCIENCE=1,FOOD=2,PRODUCTION=3,CULTURE=4,GOLD=5}
        CityOperationTypes={PARAM_UNIT_TYPE=1,PARAM_BUILDING_TYPE=2,PARAM_INSERT_MODE=3,VALUE_APPEND=4,
            PARAM_DISTRICT_TYPE=5,PARAM_X=6,PARAM_Y=7,BUILD=8}
        CityOperationResults={PLOTS=1}
        PlayerOperations={PARAM_TECH_TYPE=1,PARAM_INSERT_MODE=2,PARAM_CIVIC_TYPE=3,VALUE_EXCLUSIVE=4}
        local plot={GetOwner=zero,GetImprovementType=function() return -1 end,GetResourceType=function() return -1 end,
            CanHaveDistrict=yes,GetX=zero,GetY=zero,GetYield=zero,GetAdjacencyYield=function() return 3 end}
        Map={GetPlotByIndex=function() return plot end}
        orders={}
        CityManager={GetOperationTargets=function() return {{15}} end,CanStartOperation=yes,
            RequestOperation=function(c,op,params) orders[c:GetID()]=params[5] or params[1] or params[2] end}
        """)
        messages=[]
        lua.globals().print = lambda msg: messages.append("O"+msg)
        game.sock = Mock()
        def send(tag,command):
            messages.clear()
            lua.execute(command.split(":",2)[2])
        with patch.object(game, "_send", send), patch.object(game, "_receive", lambda: messages.pop(0)):
            mask = game.command("read").split("|")[1].split(",")
            self.assertEqual({name for name,flag in zip(game.items,mask) if flag=="1"},
                             {"UNIT_BUILDER","UNIT_SETTLER","BUILDING_GRANARY","DISTRICT_CAMPUS"})
            self.assertEqual(game.decisions,[])
            action=game.items.index("DISTRICT_CAMPUS")
            self.assertEqual(game.command("act",10,action),"PLAN|DISTRICT_CAMPUS|9")
            self.assertEqual(lua.globals().orders[1],9)
            self.assertIn(lua.globals().orders[2],(1,2,4))
            self.assertEqual([d["group"] for d in game.decisions],["CITY_NEW","TECH","CIVIC"])
            self.assertNotIn("DISTRICT_CAMPUS",game.decisions[0]["choices"])
            draws, seed = game.decisions, game.rng.getstate()
            orders = dict(lua.globals().orders), dict(lua.globals().requests)
            lua.execute("requests={}; orders={}")
            game.decisions = []
            game.configure_strategy({"CITY_NEW_UNIT_SETTLER": 4}, 42)
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)/"test.jsonl"
                game.observer = Observer(path, "fixture")
                game.read()
                self.assertEqual(game.command("act",10,action),"PLAN|DISTRICT_CAMPUS|9")
                self.assertEqual((dict(lua.globals().orders),dict(lua.globals().requests)), orders)
                self.assertEqual((game.decisions,game.rng.getstate()),(draws,seed))
                lua.execute("""
                    Game.GetCurrentGameTurn=function() return 11 end
                    Players[0].HasTech=function() return true end
                    Players[0].HasCivic=function() return true end
                    Players[0].GetResearchingTech=function() return 2 end
                    Players[0].GetProgressingCivic=function() return 1 end
                """)
                game.read()
                game.command("act",11,action)
                self.assertEqual(len(lua.globals().requests),2)
                game.observer.export()
                self.assertEqual(game.observer.errors,0)
                with path.with_suffix(".csv").open(encoding="utf-8-sig") as stream:
                    rows = [r for r in csv.DictReader(stream, delimiter=";") if r["family"] in ("TECH","CIVIC")]
                self.assertEqual([r["lua"] for r in rows],["TECH_POTTERY","CIVIC_CODE_OF_LAWS"])
                self.assertTrue(all(r["match"]=="True" and r["status"]=="acheve" and r["delay"]=="1"
                                    for r in rows))
