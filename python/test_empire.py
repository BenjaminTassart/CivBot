import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from bridge.journal import Journal

try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime = None


def run_lua(test):
    root = Path(__file__).parent / "bridge"
    source = "\n".join((root / f).read_text(encoding="utf-8-sig")
                       for f in ("strategy.lua", "development.lua", "empire.lua"))
    LuaRuntime().execute(source + "\n" + test)


class EmpireTest(unittest.TestCase):
    def test_cards_must_be_observed(self):
        with TemporaryDirectory() as folder:
            j = Journal("test", 1, folder)
            j.write("  Cartes demandees POLICY_DISCIPLINE,POLICY_GOD_KING")
            j.observe(dict(turn=6, cities=[dict(population=2)],
                           civics_unlocked={"CIVIC_FEUDALISM": False},
                           empire=dict(villes=1, guerriers=1, colons=0, production=6, science=3, culture=3),
                           details=["Carte 0 POLICY_DISCIPLINE", "Carte 1 vide"]))
            self.assertIn("Cartes non confirmées : POLICY_GOD_KING", j.path.read_text(encoding="utf-8"))

    @unittest.skipUnless(LuaRuntime, "Installer lupa pour tester Lua")
    def test_district_purchase(self):
        run_lua("""
        local function yes() return true end
        local function one() return 1 end
        local function empty() return -1 end
        local balance,bonus,bought=159,3,0
        local tile={GetOwner=empty,IsImpassable=function() return false end,GetX=one,GetY=one,
            GetImprovementType=empty,GetResourceType=empty,GetYield=one,CanHaveDistrict=yes,
            GetAdjacencyYield=function() return bonus end}
        local city={GetID=one,GetOwner=one,GetName=function() return 'Rome' end,
            GetGold=function() return {GetPlotPurchaseCost=function() return 60 end} end}
        local player={GetTrade=function() return {} end,
            GetTreasury=function() return {GetGoldBalance=function() return balance end} end,
            GetCities=function() return {Members=function() return ipairs({city}) end} end}
        GameInfo={Units={},Districts={DISTRICT_CAMPUS={Index=1}}}
        YieldTypes={}
        Map={GetPlotByIndex=function() return tile end}
        CityCommandTypes={PARAM_PLOT_PURCHASE=1,PARAM_X=2,PARAM_Y=3,PURCHASE=4}
        CityCommandResults={PLOTS=1}
        CityManager={GetCommandTargets=function() return {{1}} end,CanStartCommand=yes,
            RequestCommand=function() bought=bought+1 end}
        local plan={{name='DISTRICT_CAMPUS',index=7,bonus=1,value=5}}
        assert(not investment(player,{},plan,true))
        balance=160
        assert(investment(player,{},plan,false) and bought==0)
        bonus=1
        assert(not investment(player,{},plan,true))
        bonus=3
        assert(investment(player,{},plan,true) and bought==1)
        """)

    @unittest.skipUnless(LuaRuntime, "Installer lupa pour tester Lua")
    def test_resource_visibility(self):
        run_lua("""
        GameInfo={Resources={[1]={Hash=77}}}
        local p={GetResources=function() return {IsResourceVisible=function(_,h) return h==77 and visible end} end}
        local tile={GetResourceType=function() return 1 end}
        visible=false
        assert(not knownResource(p,tile))
        visible=true
        assert(knownResource(p,tile).Hash==77)
        """)

    @unittest.skipUnless(LuaRuntime, "Installer lupa pour tester Lua")
    def test_chiefdom(self):
        run_lua("""
        local function yes() return true end
        local function no() return false end
        local function zero() return 0 end
        local function two() return 2 end
        local function self(p) return p end
        local orders=0
        Game={IsAllowStrategicCommands=yes}
        GameInfo={Governments={[0]={GovernmentType='GOVERNMENT_CHIEFDOM'}},
            GovernmentSlots={[0]={GovernmentSlotType='MIL'},[1]={GovernmentSlotType='ECO'}},Types={},
            Policies=setmetatable({},{__call=function() return ipairs({}) end})}
        for i,k in ipairs({'POLICY_DISCIPLINE','POLICY_GOD_KING','POLICY_URBAN_PLANNING'}) do
            GameInfo.Policies[k]={Hash=i,GovernmentSlotType=i==1 and 'MIL' or 'ECO'}
            GameInfo.Types[k]={Hash=i}
        end
        local p={GetCulture=self,GetReligion=self,GetPantheon=function() return -1 end,
            CanCreatePantheon=no,GetFaithYield=zero,GetCurrentGovernment=zero,PolicyChangeMade=no,
            GetNumPolicySlotsOpen=two,GetNumPolicySlots=two,GetSlotPolicy=function() return -1 end,
            GetSlotType=function(_,i) return i end,IsPolicyUnlocked=yes,IsPolicyObsolete=no,
            RequestPolicyChanges=function(_,clear,add)
                assert(#clear==2 and add[0]==1 and add[1]==2)
                orders=orders+1
            end}
        policyPlan(p,0,false,false)
        assert(orders==0)
        policyPlan(p,0,false,true)
        assert(orders==1)
        """)

