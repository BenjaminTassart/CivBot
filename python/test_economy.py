import unittest

from env import economy as eco
from env.bassin_v2 import BasinV2Env,Borough
from env.economic_score import reward
from test_empire import LuaRuntime,run_lua


class EconomicTest(unittest.TestCase):
    def setUp(self):
        self.e=BasinV2Env()
        self.e.reset(seed=710)
        self.b=self.e.driver

    def test_treasury(self):
        b=self.b
        t=b.towns[0]
        b.known.add("TECH_POTTERY")
        b.choose=lambda group,labels,priors: labels.index("BUILDING_GRANARY") if "BUILDING_GRANARY" in labels else 0
        b.funds=100+eco.price(b,1)-1
        eco.invest(b)
        self.assertEqual(b.spent,0)
        b.funds+=1
        b.assign(t,1)
        eco.invest(b)
        self.assertEqual(b.spent,0)
        b.assign(t,12)
        t.work=3
        eco.invest(b)
        self.assertEqual((b.funds,t.job,t.work),(100,12,3))
        self.assertIn(1,t.built)
        self.assertEqual(len(b.purchases),1)

    def test_output_is_not_paid_twice(self):
        self.assertAlmostEqual(reward(10,20,1,1)+reward(20,10,1,1),30*.006)
        self.assertLess(reward(10,10,-3,-1),reward(10,10,0,1))

    def test_revenues_and_capacity(self):
        t=self.b.towns[0]
        self.assertEqual(eco.route_yields(t,""),[1,1,0,0,0])
        t.districts={14:(1,0),15:(0,1)}
        self.assertEqual(eco.route_yields(t,"",True),[4,2,0,0,0])
        self.assertEqual(eco.route_yields(None,"POLICY_CARAVANSARIES"),[0,0,0,0,5])
        self.b.known.add("CIVIC_FOREIGN_TRADE")
        t.built.update({9,19})
        self.assertEqual(eco.capacity(self.b),2)

    def test_luxuries(self):
        b=self.b
        b.towns=[Borough(1,0,0,pos=q,pop=3) for q in list(b.valley.tiles)[:6]]
        for t in b.towns:
            b.valley.tiles[t.pos].resource=""
        eco.amenities(b)
        before=sum(t.amenities for t in b.towns)
        b.luxuries.add("COTTON")
        b.valley.tiles[b.towns[0].pos].resource="COTTON"
        eco.amenities(b)
        self.assertEqual(sum(t.amenities for t in b.towns),before+4)
        self.assertLess(b.towns[-1].growth_factor,1.)

    def test_accounts_and_turns(self):
        for turn in range(60):
            _,r,done,_,info=self.e.step(self.b.legal[-1])
            self.assertEqual(info["objective"],"economy_v1")
            self.assertAlmostEqual(self.b.funds+self.b.spent,self.b.net_income)
            self.assertLessEqual(len(self.b.routes),eco.capacity(self.b))
            self.assertEqual(info["reward"],r)
        self.assertTrue(done)
        self.assertGreater(self.b.spent,0)
        self.assertEqual(sum(p[-1] for p in self.b.purchases),self.b.spent)

    @unittest.skipUnless(LuaRuntime,"lupa indisponible")
    def test_live_trade_choice(self):
        run_lua("""
        local function yes() return true end
        local function one() return 1 end
        local active
        local function city(id)
            return {GetID=function() return id end,GetName=function() return "Ville"..id end,
                    GetX=function() return id end,GetY=one,GetOwner=one,
                    GetTrade=function() return {GetOutgoingRoutes=function() return {} end} end}
        end
        local cap,home,other=city(1),city(2),city(3)
        local function cities(list)
            return {Members=function() return ipairs(list) end,GetCapitalCity=function() return cap end}
        end
        local me={GetID=one,GetCities=function() return cities({cap,home}) end,
            GetDiplomacy=function() return {HasMet=yes} end}
        local rival={GetID=function() return 2 end,GetCities=function() return cities({other}) end}
        local trader={GetX=one,GetY=one,GetMovesRemaining=one}
        CityManager={GetCityAt=function() return home end}
        UnitOperationTypes={PARAM_X0=1,PARAM_X1=2,PARAM_Y0=3,PARAM_Y1=4,MAKE_TRADE_ROUTE=5}
        Game={GetTradeManager=function() return {CanStartRoute=function(_,id,a,owner,b) return b~=2 end,
             CalculateOriginYieldFromPotentialRoute=one,CalculateOriginYieldFromPath=one} end}
        GameInfo={UnitOperations={}}
        PlayerManager={GetAlive=function() return {me,rival} end}
        PlayersVisibility={[1]={IsRevealed=yes}}
        Map={GetPlot=function() return {GetIndex=one} end}
        UnitManager={CanStartOperation=yes,RequestOperation=function(_,_,p) active=p[1] end}
        YieldTypes={FOOD=1,PRODUCTION=2,GOLD=3,CULTURE=4,SCIENCE=5}
        strategy={seed=12345,economy=true,weights={TRADE_FOREIGN=4,TRADE_CAPITAL=-4}}
        assert(route(me,1,trader) and active==3)
        strategy=nil
        assert(route(me,1,trader) and active==1)
        """)

    @unittest.skipUnless(LuaRuntime,"lupa indisponible")
    def test_live_investment(self):
        run_lua("""
        local balance,purchases,building=224,0,0
        local city={
            GetGold=function() return {GetPurchaseCost=function() return 125 end} end,
            GetBuildQueue=function() return {GetCurrentProductionTypeHash=function() return building end} end,
            GetPopulation=function() return 2 end,
            GetName=function() return "Rome" end,GetID=function() return 1 end}
        local player={GetCities=function() return {Members=function() return ipairs({city}) end} end,
            GetTreasury=function() return {GetGoldBalance=function() return balance end} end,
            GetTrade=function() return {} end}
        GameInfo={Units={},Buildings={BUILDING_GRANARY={Hash=42}}}
        MilitaryFormationTypes={STANDARD_MILITARY_FORMATION=0}
        CityCommandTypes={PARAM_PLOT_PURCHASE=1,PARAM_BUILDING_TYPE=2,PARAM_YIELD_TYPE=3,PURCHASE=4}
        CityCommandResults={PLOTS=1}
        CityManager={GetCommandTargets=function() return {} end,CanStartCommand=function() return true end,
            RequestCommand=function(_,_,params) assert(params[2]==42) purchases=purchases+1 end}
        YieldTypes={GOLD=4}
        strategy={seed=12345,economy=true,weights={INVEST_SAVE=-4,INVEST_BUILDING_GRANARY=4}}
        assert(not investment(player,{}, {},true))
        balance=225
        building=42
        assert(not investment(player,{}, {},true))
        building=0
        assert(investment(player,{}, {},true) and purchases==1)
        """)
