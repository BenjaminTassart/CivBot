import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from bridge.live import LiveGame
from bridge.observe import Observer, outcome, replay
from env.civ6_env import EMPIRE_ITEMS
from test_empire import LuaRuntime
from training import observe


class ObserverTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "obs.jsonl"
        self.audit = Observer(self.path, "TEST")

    def events(self, kind):
        rows = [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines()]
        return [r for r in rows if r["event"] == kind]

    def lua(self, code, mode="act"):
        if not LuaRuntime:
            self.skipTest("Installer lupa pour tester Lua")
        runtime = LuaRuntime()
        messages = []
        runtime.globals().print = messages.append
        runtime.execute(self.audit.prefix(mode) + LiveGame(EMPIRE_ITEMS).script + """
            local function yes() return true end
            local function no() return false end
            local function zero() return 0 end
            local function self(x) return x end
            local turn=2
            Game={GetCurrentGameTurn=function() return turn end,GetLocalPlayer=zero,
                  IsAllowStrategicCommands=yes}
        """ + code)
        for msg in messages:
            if msg.startswith("CIVOBS|"):
                self.audit.receive(msg.split("|", 1)[1])
        self.assertEqual(self.events("error"), [])
        return messages

    def test_research_fallback_and_no_selection(self):
        self.lua("""
            shadow("research","TECH",{{label="TECH_MINING"},{label="X"}},"X",{})
            shadow("research","CIVIC",{{label="Y"}},"Y",{})
            turn=3
            shadow("research","TECH",{},nil,{})
        """)
        a, b, empty = self.events("decision")
        self.assertFalse(a["fallback"])
        self.assertTrue(b["fallback"])
        self.assertIsNone(empty["match"])
        self.assertEqual(self.audit.rows[3]["status"], "sans_ordre")
        self.assertEqual(outcome({"family":"TECH","target":"X"}, {"active":"TECH_MINING"}, False), None)

    def test_expansion_relative_and_preview(self):
        self.audit.start = 2
        self.lua("""
            local c={GetID=zero,GetPopulation=function() return 2 end}
            local options={{name="UNIT_TRADER",label="UNIT_TRADER"},{name="UNIT_SETTLER",label="UNIT_SETTLER"}}
            local function test(cities,preview)
                shadow("production",c,cities,{},options,options[1],{},{},{},preview)
            end
            turn=39
            test(5,true)
            test(5)
            turn=40
            test(5)
        """)
        self.lua("""
            turn=38
            local c={GetID=zero,GetPopulation=function() return 2 end}
            local options={{name="UNIT_TRADER",label="UNIT_TRADER"},{name="UNIT_SETTLER",label="UNIT_SETTLER"}}
            shadow("production",c,6,{},options,options[1],{},{},{})
        """)
        a, b, c = self.events("decision")
        self.assertEqual([a["relative"], b["relative"]], [38, 39])
        self.assertFalse(a["revised"])
        self.assertEqual([r["lua"] for r in (a,b,c)], ["UNIT_SETTLER","UNIT_TRADER","UNIT_TRADER"])
        self.assertTrue(all(r["match"] for r in (a,b,c)))
        row = dict(family="PRODUCTION", tile=33, confirmed=False)
        self.assertIsNone(outcome(row, dict(hash=8,expected=8), True))
        self.assertEqual(outcome(row, dict(hash=8,expected=8,tile=32), True), "divergence")
        self.assertEqual(outcome(row, dict(complete=True,tile=33), True), "acheve")

    def test_cards_with_joker_cost_and_slot_evidence(self):
        self.lua("""
            local cost,orders=30,0
            GameInfo={Governments={},GovernmentSlots={[0]={GovernmentSlotType="SLOT_ECONOMIC"},
                [1]={GovernmentSlotType="SLOT_WILDCARD"}},Types={},Units={UNIT_SETTLER={Hash=12},
                UNIT_BUILDER={Hash=13}},Policies=setmetatable({},{__call=function() return ipairs({}) end})}
            for i,k in ipairs({"POLICY_ILKUM","POLICY_URBAN_PLANNING","POLICY_COLONIZATION","POLICY_GOD_KING"}) do
                local row={Hash=i,GovernmentSlotType="SLOT_ECONOMIC",PolicyType=k}
                GameInfo.Policies[k]=row
                GameInfo.Policies[i]=row
                GameInfo.Types[k]=row
            end
            local k={GetCulture=self,GetCurrentGovernment=zero,PolicyChangeMade=no,GetNumPolicySlotsOpen=zero,
                GetNumPolicySlots=function() return 3 end,GetSlotPolicy=function(_,s) return ({4,1,2})[s+1] end,
                GetSlotType=function(_,i) return i==2 and 1 or 0 end,IsPolicyUnlocked=yes,IsPolicyObsolete=no,
                CivicCompletedThisTurn=no,GetCostToUnlockPolicies=function() return cost end,
                GetCities=self,GetID=zero,Members=function(x) return ipairs({x}) end,
                GetBuildQueue=self,GetSize=zero,GetCurrentProductionTypeHash=function() return 12 end,
                RequestPolicyChanges=function() orders=orders+1 end}
            strategy={seed=123,weights={}}
            policyPlan(k,0,false,true,{})
            assert(orders==0 and strategy.seed==123)
            turn=3
            cost=0
            policyPlan(k,0,false,true,{})
            assert(orders==1)
        """)
        a,b,c,d = self.events("decision")
        self.assertEqual((a["reason"], b["reason"]), ("payant", "payant"))
        self.assertEqual(c["lua"], "POLICY_COLONIZATION")
        self.assertNotIn(c["lua"], d["options"])
        self.assertNotIn("POLICY_URBAN_PLANNING", c["options"])
        self.assertTrue(c["match"] and d["match"])
        r = dict(family="ECONOMIC", target="A", entity=1, government=3, action="POLICY_CHANGES")
        self.assertEqual(outcome(r,dict(government=3, slots=[dict(slot=1,card="B"),dict(slot=2,card="A")]),
                                 True), "divergence")

    def test_sites_ties_reservations_and_unknown_cost(self):
        self.lua("""
            local function plot(i)
                return {GetIndex=function() return i end,GetX=function() return i end,GetY=zero,
                    IsWater=no,IsImpassable=no,IsHills=no,IsFreshWater=yes,
                    GetFeatureType=function() return -1 end,GetRouteType=function() return -1 end}
            end
            Map={GetPlot=plot,GetPlotByIndex=plot,GetAdjacentPlot=function() end}
            local vis={IsRevealed=yes}
            local u={GetID=function() return 1 end,GetX=zero,GetY=zero}
            for i=1,3 do
                u.GetID=function() return i end
                shadow("candidate",plot(8),{0,8},0,vis)
                shadow("candidate",plot(5),{0,5},0,vis)
                if i==3 then shadow("candidate",plot(12),nil,0,vis) end
                shadow("site",u,false,plot(8),false)
            end
        ""","explore")
        a,b,c = self.events("decision")
        self.assertEqual((a["lua"],b["lua"]), (5,8))
        self.assertEqual(b["excluded"]["5"], "reservee_observation")
        self.assertIsNone(c["match"])
        self.assertEqual(c["reason"], "cout_inconnu")
        self.assertEqual(replay(dict(a, previous=8)), (8, None))
        row = dict(family="SITE", target=8, action="FOUND_CITY")
        self.assertIsNone(outcome(row, dict(present=False), True))
        self.assertEqual(outcome(row, dict(city=123), True), "acheve")

    def test_existing_settler_orders_until_foundation(self):
        self.lua("""
            local x=0
            local function plot(i)
                return {GetIndex=function() return i end,GetX=function() return i end,GetY=zero,
                    IsWater=no,IsImpassable=no,IsHills=no,IsFreshWater=yes,GetOwner=function() return -1 end,
                    GetFeatureType=function() return -1 end,GetRouteType=function() return -1 end}
            end
            Map={GetPlot=function(i,y) if y==0 and (i==0 or i==1) then return plot(i) end end,
                 GetPlotByIndex=plot,GetAdjacentPlot=function() end,GetPlotDistance=function() return 1 end}
            GameInfo={Units={{UnitType="UNIT_SETTLER"}},Features={}}
            PlayerManager={GetAlive=function() return {} end}
            PlayersVisibility={[0]={IsRevealed=yes}}
            local u={GetID=function() return 7 end,GetX=function() return x end,GetY=zero,
                GetType=function() return 1 end,GetMovesRemaining=function() return 3-x end}
            local p={GetUnits=function() return {Members=function() return ipairs({u}) end} end}
            UnitOperationTypes={FOUND_CITY=1,MOVE_TO=2,PARAM_X=3,PARAM_Y=4}
            local requests={}
            UnitManager={CanStartOperation=function(_,op) return op==2 or x==1 end,
                GetMoveToPathEx=function() return {plots={0,1}} end,
                RequestOperation=function(_,op,params)
                    table.insert(requests,op)
                    if params then x=params[3] end
                end}
            strategy={seed=123,weights={}}
            CivBotTrips={}
            assert(settle(p,0,trackMove))
            assert(travel(p,0,-1)=="MOVING")
            assert(#requests==2 and requests[1]==2 and requests[2]==1 and strategy.seed==123)
        ""","explore")
        self.assertEqual(len(self.events("decision")),1)
        self.assertEqual([r["action"] for r in self.events("order")],["MOVE_TO","FOUND_CITY"])
        self.lua("""
            turn=3
            Map={GetPlot=function() return {GetIndex=function() return 1 end} end}
            local c={GetID=function() return 22 end,GetX=zero,GetY=zero}
            shadow("inspect",{GetUnits=function() return {Members=function() return ipairs({}) end} end,
                              GetCities=function() return {Members=function() return ipairs({c}) end} end})
        ""","poll")
        self.audit.stable(3)
        self.assertEqual(self.audit.rows[1]["status"],"acheve")
        self.assertEqual(self.audit.rows[1]["evidence"]["city"],22)

    def test_no_game_calls_in_recommendations(self):
        self.assertNotRegex(self.audit.source, r"Request\w+\s*\(|\bchoose\s*\(|math\.random|strategy\.seed")
    def test_retries_and_incomplete_capture(self):
        self.lua("""
            shadow("research","TECH",{{label="TECH_POTTERY"}},"TECH_POTTERY",{})
            shadow("order","TECH",0,"RESEARCH","TECH_POTTERY")
            shadow("order","TECH",0,"RESEARCH","TECH_POTTERY")
        """)
        self.audit.receive("3|8|broken")
        self.audit.export()
        self.assertEqual(self.audit.errors, 1)
        with self.path.with_suffix(".csv").open(encoding="utf-8-sig") as file:
            rows = list(csv.DictReader(file, delimiter=";"))
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["attempts"], rows[0]["status"]), ("2","demande"))
        with self.path.with_suffix(".familles.csv").open(encoding="utf-8-sig") as file:
            tech = next(csv.DictReader(file, delimiter=";"))
        self.assertEqual((tech["unresolved"],tech["confirmed"]), ("1","0"))

    def test_pair_archive_without_game(self):
        def fake(folder, fingerprint, expected=None):
            path = folder / ("A.jsonl" if expected is None else "B.jsonl")
            path.write_text('{"turn":1}\n', encoding="utf-8")
            return "identity", path, []
        with patch.object(observe, "MODEL", self.path), patch.object(observe, "play", side_effect=fake) as play, \
                patch.object(observe, "Path", side_effect=lambda name: self.root / name), \
                patch("builtins.input", return_value=""), patch.object(observe.torch, "set_num_threads"):
            observe.main()
        self.assertEqual(play.call_args.args[-1],"identity")
        with ZipFile(next(self.root.rglob("*.zip"))) as archive:
            self.assertIn("comparaison.csv",archive.namelist())
            self.assertIn("aucun",archive.read("comparaison.txt").decode())
