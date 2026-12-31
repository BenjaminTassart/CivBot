import unittest
from unittest.mock import patch
from bridge.live import LiveGame
from env.civ6_env import ITEMS
from test_empire import LuaRuntime, run_lua


class StrategyTest(unittest.TestCase):
    @unittest.skipUnless(LuaRuntime, "Installer lupa pour tester Lua")
    def test_commerce_before_campus(self):
        run_lua("""
        local function one() return 1 end
        local function zero() return 0 end
        local function self(x) return x end
        local ready=false
        local p={GetCities=self,Members=function(x) return ipairs({x}) end,GetID=one,
            GetTechs=self,HasTech=function() return ready end,GetBuildQueue=self,GetSize=zero,
            GetCurrentProductionTypeHash=zero,GetDistricts=self,HasDistrict=function() return false end}
        Game={GetCurrentGameTurn=function() return 14 end}
        GameInfo={Districts={DISTRICT_COMMERCIAL_HUB={Index=1}},Units={UNIT_BUILDER={Hash=7}},
            Technologies={TECH_CURRENCY={Index=1}}}
        CityOperationTypes={}
        YieldTypes={}
        district=function(city,name)
            if name=="DISTRICT_CAMPUS" then error("Campus premature") end
            if ready and name=="DISTRICT_COMMERCIAL_HUB" then
                return {name=name,hash=8,index=33,value=1,bonus=0}
            end
        end
        local units={UNIT_BUILDER=1,UNIT_SCOUT=1}
        assert(not plansFor(p,p,units,1,false,true)[1])
        ready=true
        assert(plansFor(p,p,units,1,false,true)[1].name=="DISTRICT_COMMERCIAL_HUB")
        """)

    @unittest.skipUnless(LuaRuntime, "Installer lupa pour tester Lua")
    def test_free_cards_for_current_and_planned_production(self):
        run_lua("""
        local function yes() return true end
        local function no() return false end
        local function one() return 1 end
        local function zero() return 0 end
        local function self(x) return x end
        local cost,orders=50,0
        Game={IsAllowStrategicCommands=yes}
        GameInfo={Governments={},GovernmentSlots={[0]={GovernmentSlotType='ECO'}},Types={},
            Units={UNIT_SETTLER={Hash=12},UNIT_BUILDER={Hash=13}},
            Policies=setmetatable({},{__call=function() return ipairs({}) end})}
        for i,k in ipairs({'POLICY_DISCIPLINE','POLICY_URBAN_PLANNING','POLICY_COLONIZATION','POLICY_ILKUM'}) do
            local row={Hash=i,GovernmentSlotType='ECO',PolicyType=k}
            GameInfo.Policies[k]=row
            GameInfo.Policies[i]=row
            GameInfo.Types[k]=row
        end
        local p={GetCulture=self,GetCurrentGovernment=zero,PolicyChangeMade=no,GetNumPolicySlotsOpen=zero,
            GetNumPolicySlots=function() return 2 end,GetSlotPolicy=function(_,s) return s+1 end,
            GetSlotType=zero,IsPolicyUnlocked=yes,IsPolicyObsolete=no,CivicCompletedThisTurn=no,
            GetCostToUnlockPolicies=function() return cost end,GetCities=self,GetID=one,
            Members=function(x) return ipairs({x}) end,GetBuildQueue=self,GetSize=one,
            GetCurrentProductionTypeHash=function() return 12 end,
            RequestPolicyChanges=function(_,clear,add)
                assert(#clear==2 and add[0]==3 and add[1]==4)
                orders=orders+1
            end}
        local plans={{name='UNIT_BUILDER'}}
        policyPlan(p,0,false,true,plans)
        assert(orders==0)
        cost=0
        policyPlan(p,0,false,true,plans)
        assert(orders==1)
        strategy={seed=123,weights={}}
        p.RequestPolicyChanges=function(_,clear,add)
            assert(#clear==2 and add[0]~=add[1])
            orders=orders+1
        end
        policyPlan(p,0,false,true,plans)
        assert(orders==2)
        local seed=strategy.seed
        cost=50
        policyPlan(p,0,false,true,plans)
        assert(orders==2 and strategy.seed==seed)
        """)

    def test_confirm_cut_before_end(self):
        game = LiveGame(ITEMS)
        replies = ["PLAN|UNIT_SETTLER|11", "CHOP|123", "CUT|45", "END"]
        with patch.object(game, "command", side_effect=replies) as cmd, patch("bridge.live.time.sleep"), \
                patch.object(game, "read", return_value={"turn": 10}):
            game.advance(9, 0)
            self.assertEqual([x.args[0] for x in cmd.call_args_list], ["act","explore","verify","postcut"])
            cmd.assert_called_with("postcut", 9, 45)
            self.assertEqual(game.pending_cut, -1)

    @unittest.skipUnless(LuaRuntime, "Installer lupa pour tester Lua")
    def test_wood_requires_confirmed_queue(self):
        run_lua("""
        local function yes() return true end
        local function one() return 1 end
        local function none() return -1 end
        local function self(p) return p end
        local size,commands=1,0
        local city={GetOwner=one,GetID=one,GetBuildQueue=self,GetName=function() return 'Rome' end,
            GetSize=function() return size end,GetAt=function(_,i) if i<size then return {} end end}
        local u={GetID=one,GetMovesRemaining=one,GetType=one,GetX=one,GetY=one}
        local player={GetID=one,GetUnits=self,Members=function() return ipairs({u}) end,GetTechs=self,HasTech=yes}
        local tile={GetOwner=one,GetResourceType=none,GetDistrictType=none,GetImprovementType=none,GetFeatureType=one}
        GameInfo={Units={{UnitType="UNIT_BUILDER"}},Technologies={TECH_BRONZE_WORKING={Index=1},TECH_MINING={Index=2}},
            Features={{FeatureType='FEATURE_JUNGLE'}}}
        Map={GetPlot=function() return tile end}
        Cities={GetPlotPurchaseCity=function() return city end}
        UnitOperationTypes={PARAM_X=1,PARAM_Y=2,REMOVE_FEATURE=3}
        UnitManager={CanStartOperation=yes,RequestOperation=function() commands=commands+1 end}
        assert(not performChop(player,1) and commands==0)
        size=2
        assert(performChop(player,1)==1 and commands==1)
        GameInfo.Features[1].FeatureType='FEATURE_FOREST'
        assert(performChop(player,1)==1 and commands==2)
        tile.GetImprovementType=one
        assert(not performChop(player,1) and commands==2)
        """)

    @unittest.skipUnless(LuaRuntime, "Installer lupa pour tester Lua")
    def test_magnus_promotion_before_other_appointments(self):
        run_lua("""
        local function yes() return true end
        local function one() return 1 end
        local function self(p) return p end
        local orders=0
        GameInfo={Governors={GOVERNOR_THE_RESOURCE_MANAGER={Hash=7,Index=2}},
            GovernorPromotions={GOVERNOR_PROMOTION_RESOURCE_MANAGER_SURPLUS_LOGISTICS={Hash=9,Index=8}}}
        PlayerOperations={PARAM_GOVERNOR_TYPE=4,PARAM_GOVERNOR_PROMOTION_TYPE=5,PROMOTE_GOVERNOR=6}
        UI={RequestPlayerOperation=function(id,op,args)
            assert(op==6 and args[4]==2 and args[5]==8)
            orders=orders+1
        end}
        local p={GetGovernors=self,GetCities=self,GetCapitalCity=self,GetID=one,HasGovernor=yes,
            GetGovernorPoints=function() return 2 end,GetGovernorPointsSpent=one,GetGovernor=self,
            GetAssignedCity=self,GetName=function() return 'Rome' end,HasPromotion=function() return false end,
            CanPromote=yes,CanPromoteGovernor=yes}
        governors(p,0,true)
        assert(orders==1)
        """)

