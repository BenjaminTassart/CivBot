import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from bridge.live import LiveGame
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
        UI={IsProcessingMessages=no,RequestPlayerOperation=function() end}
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
        lua.globals().print = messages.append
        def execute(context,code,mode):
            messages.clear()
            lua.execute(code)
            for msg in messages:
                if msg.startswith("CIVACT|IA "):
                    game.decision(msg.split("|",1)[1])
            status,result=messages[-1].split("|",2)[1:]
            self.assertEqual(status,"true",result)
            return result
        with patch.object(game, "execute", execute):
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
