import unittest
from pathlib import Path
from unittest.mock import patch
from bridge.live import LiveGame
from env.civ6_env import ITEMS

try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime = None


class DevelopmentTest(unittest.TestCase):
    @unittest.skipUnless(LuaRuntime, "lupa requis")
    def test_border_warning_only_for_solo_ai(self):
        script = LiveGame(ITEMS).script
        greeting = script[script.index("local function closeGreeting"):script.index("local function checkSession")]
        LuaRuntime().execute(greeting + """
            local function button(key)
                return {IsHidden=function() return false end, GetChildren=function()
                    return {{GetText=function() return key end}}
                end}
            end
            local prefix="LOC_DIPLO_WARNING_TOO_MANY_TROOPS_NEAR_ME_CHOICE_"
            local buttons={button(prefix.."POSITIVE"),button(prefix.."NEGATIVE")}
            local multi,human,answer=true,false,nil
            Locale={Lookup=function(key) return key end}
            GameConfiguration={IsAnyMultiplayer=function() return multi end}
            ContextPtr={LookUpControl=function(_,path)
                if path~="/InGame/DiplomacyDealView" then
                    return {IsHidden=function() return false end, GetChildren=function() return buttons end}
                end
            end}
            Players={[4]={IsHuman=function() return human end}}
            DiplomacyManager={
                FindOpenSessionID=function() return 7 end,
                GetSessionInfo=function() return {FromPlayer=4,ToPlayer=0} end,
                AddResponse=function(session,id,key)
                    assert(session==7 and id==0 and not answer)
                    answer=key
                end
            }
            function event() end
            assert(not closeGreeting(0))
            multi,human=false,true
            assert(not closeGreeting(0))
            human=false
            buttons[3]=button("OTHER")
            assert(not closeGreeting(0))
            buttons[3]=nil
            assert(closeGreeting(0) and answer=="POSITIVE")
            answer=nil
            local settlement="LOC_DIPLO_WARNING_DONT_SETTLE_NEAR_ME_CHOICE_"
            buttons[1]=button(settlement.."POSITIVE")
            assert(not closeGreeting(0) and not answer)
            buttons[2]=button(settlement.."NEGATIVE")
            multi=true
            assert(not closeGreeting(0) and not answer)
            multi=false
            assert(closeGreeting(0) and answer=="POSITIVE")

            -- Deux rencontres simultanées : la deuxième est à l'écran.
            buttons={button("LOC_DIPLO_CHOICE_EXIT")}
            local label,closed="B",nil
            local lookup=ContextPtr.LookUpControl
            ContextPtr.LookUpControl=function(self,path)
                if path=="/InGame/DiplomacyActionView/LeaderResponseName" then
                    return {GetText=function() return label end}
                end
                return lookup(self,path)
            end
            Locale.ToUpper=string.upper
            Locale.Lookup=function(key,name) return name or key end
            Players[2]=Players[4]
            PlayerConfigurations={[2]={GetLeaderName=function() return "a" end},
                                  [4]={GetLeaderName=function() return "b" end}}
            DiplomacyManager.FindOpenSessionID=function(_,i) return i+10 end
            DiplomacyManager.GetSessionInfo=function(n) return {ToPlayer=0,FromPlayer=n-10} end
            DiplomacyManager.CloseSession=function(n) closed=n end
            assert(closeGreeting(0) and closed==14)
            label,closed="unknown",nil
            assert(not closeGreeting(0) and not closed)
            label="B"
            PlayerConfigurations[2]=PlayerConfigurations[4]
            assert(not closeGreeting(0) and not closed)
        """)

    def test_wait_for_arrival_without_replaying_move(self):
        state = "2,1,1,5,0,0,3,3,3,6,5|1,0,0,0,0,0,0,0,0,0,0"
        game = LiveGame(ITEMS)
        replies = ["RELOCATE|1|42","WAIT","REST","WAIT","FOUNDING","NO_CITY",state]
        with patch.object(game, "command", side_effect=replies) as cmd, patch("bridge.live.time.sleep"):
            self.assertEqual(game.start(None)["turn"], 2)
            self.assertEqual([x.args for x in cmd.call_args_list], [
                ("start",), ("arrive",1,42), ("arrive",1,42), ("found",2,42),
                ("found",2,42), ("poll",), ("poll",)])

    @unittest.skipUnless(LuaRuntime, "Installer lupa pour tester Lua")
    def test_fountain_start(self):
        source = (Path(__file__).parent / "bridge/capital.lua").read_text(encoding="utf-8-sig")
        LuaRuntime().execute("""
        local function event() end
        """ + source + """
        local function no() return false end
        local function yes() return true end
        local function zero() return 0 end
        local function one() return 1 end
        local function self(x) return x end
        local function none() return -1 end
        local x,moves,founded=0,0,0
        local tile={GetIndex=one,GetX=one,GetY=zero,GetFeatureType=none,GetDistrictType=none,
            GetOwner=none,IsWater=no,IsImpassable=no,IsHills=no,IsFreshWater=yes,GetYield=one}
        Map={GetAdjacentPlot=function(_,_,d) if d==0 then return tile end end,
             GetPlot=function() return tile end}
        PlayersVisibility={[0]={IsRevealed=yes}}
        Game={GetLocalPlayer=zero,GetCurrentGameTurn=one}
        GameConfiguration={IsHotseat=no,IsAnyMultiplayer=no}
        UI={IsProcessingMessages=no,RequestAction=function() error("fin de tour inattendue") end}
        YieldTypes={}
        GameInfo={Units={{UnitType="UNIT_SETTLER"}},Features={}}
        local u={GetType=one,GetX=function() return x end,GetY=zero,GetMovesRemaining=one}
        Players={[0]={IsTurnActive=yes,GetCities=self,GetCapitalCity=function() end,
            GetUnits=self,Members=function() return ipairs({u}) end}}
        UnitOperationTypes={MOVE_TO=1,FOUND_CITY=2,PARAM_X=3,PARAM_Y=4}
        UnitManager={CanStartOperation=function(_,op) return op==1 or x==1 end,
            RequestOperation=function(_,op,t)
                if op==1 then moves=moves+1; x=t[3] else founded=founded+1 end
            end}
        assert(main("read",-1)=="NO_CITY" and moves==0)
        assert(main("start",-1)=="RELOCATE|1|1")
        assert(main("arrive",1,1)=="FOUNDING")
        assert(moves==1 and founded==1)
        """)

    def test_population_settles_before_decision(self):
        game = LiveGame(ITEMS)
        old = ("5,1,2,8,0,0,4,5,3.296875,2.5,8|1,0,0,0,0,0,0,0,0,0,0|"
               "1,5,2.5,3.296875,1,0,0,0|EUREKA_TECH_SAILING|UNIT_BUILDER|")
        new = old.replace("5,1,2,8", "5,2,2,8").replace("1,0,0,0|EUREKA", "1,0,1,0|EUREKA").replace("UNIT_BUILDER", "")
        with patch.object(game, "command", side_effect=[old,new,new]) as cmd, patch("bridge.live.time.sleep"):
            result = game.read(after=4)
            self.assertEqual(result["cities"][0]["population"], 2)
            self.assertTrue(game.expand)
            self.assertEqual(game.plan, "")
            self.assertEqual([c.args for c in cmd.call_args_list], [("poll",)]*3)

    @unittest.skipUnless(LuaRuntime, "Installer lupa pour tester Lua")
    def test_settler_avoids_returning(self):
        source = LiveGame(ITEMS).script
        LuaRuntime().execute(source + """
        local x,turn=0,30
        local function no() return false end
        local function yes() return true end
        local function plot(i)
            return {GetIndex=function() return i end,GetX=function() return i end,GetY=function() return 0 end,
                GetOwner=function() return -1 end,IsWater=no,IsImpassable=no,IsFreshWater=function() return i==0 end}
        end
        Game={GetCurrentGameTurn=function() return turn end}
        Map={GetPlot=function(i,y) if y==0 then return plot(i) end end,
            GetAdjacentPlot=function(i,y,d) if d<2 then return plot(i+1-2*d) end end,
            GetPlotDistance=function(a,b,c,d) return math.abs(a-c) end}
        PlayersVisibility={[0]={IsRevealed=yes}}
        PlayerManager={GetAlive=function() return {} end}
        GameInfo={Units={{UnitType="UNIT_SETTLER"}}}
        local u={GetID=function() return 3 end,GetType=function() return 1 end,
            GetMovesRemaining=function() return 2 end,GetX=function() return x end,GetY=function() return 0 end}
        local p={GetUnits=function() return {Members=function() return ipairs({u}) end} end}
        UnitOperationTypes={FOUND_CITY=1,MOVE_TO=2,PARAM_X=3,PARAM_Y=4}
        UnitManager={CanStartOperation=function(_,op) return op==2 end,
            RequestOperation=function(_,op,params) x=params[3] end}
        assert(settle(p,0))
        turn=31
        assert(settle(p,0))
        assert(math.abs(x)==2)
        -- Le moteur signale une case inaccessible puis un détour vers la cible.
        x,turn=0,40
        CivBotSettlerHistory={}
        CivBotTrips={}
        local pm,moves,founded=3,0,false
        u.GetMovesRemaining=function() return pm end
        event=function() end
        UnitManager.GetMoveToPathEx=function(_,i)
            if i~=2 then return {plots={}} end
            return {plots={0,-1,2},turns={1,1,1}}
        end
        UnitManager.CanStartOperation=function(_,op) return op==2 or x==2 end
        UnitManager.RequestOperation=function(_,op,params)
            if op==1 then founded=true return end
            assert(params[3]==2)
            moves=moves+1
            x=moves==1 and -1 or 2
            pm=pm-1
        end
        assert(settle(p,0,trackMove))
        assert(travel(p,0,-1)=="TRAVEL|-1")
        assert(travel(p,0,-1)=="MOVING")
        assert(founded and moves==2 and pm==1)
        trackMove(u,{[3]=3,[4]=0})
        assert(travel(p,0,-1)=="READY" and moves==2)
        strategy={seed=12345,weights={SITE_HERE=4}}
        turn=43
        YieldTypes={FOOD=1,PRODUCTION=2}
        Map.GetAdjacentPlot=function() return nil end
        UnitManager.GetMoveToPathEx=nil
        UnitManager.RequestOperation=function(_,op,params) selected=op end
        assert(settle(p,0))
        assert(strategy.seed~=12345 and selected==1)
        """)

    @unittest.skipUnless(LuaRuntime, "Installer lupa pour tester Lua")
    def test_wonder_queue(self):
        game = LiveGame(ITEMS)
        game.sock = object()
        game.context = 7
        game.wonder_context = game.find_context("7\0InGame\x008\0NaturalWonderPopup", "NaturalWonderPopup")
        self.assertEqual(game.wonder_context, 8)
        lua = LuaRuntime()
        lua.execute("""
        count=2
        ContextPtr={IsHidden=function() return count==0 end,
                    LookUpControl=function(self) return self end}
        Controls={Close=ContextPtr}
        OnClose=function() count=count-1 end
        Game={GetLocalPlayer=function() return 0 end}
        GameConfiguration={IsAnyMultiplayer=function() return false end,IsHotseat=function() return false end}
        print=function(s) result=s end
        """)
        def execute(context, code, mode):
            self.assertEqual(context, 8 if mode=="wonder" else 7)
            lua.execute(code)
            self.assertTrue(lua.globals().result.startswith("CIVRL|true|"))
            return lua.globals().result.split("|")[-1]
        with patch.object(game,"execute",execute):
            self.assertEqual(game.command("finish",1),"WAIT")
            self.assertEqual(game.command("travel",1),"WAIT")
            self.assertEqual(game.command("wonder"),"WAIT")
            self.assertEqual(lua.globals().count,0)

    def test_check_new_order_even_when_plan_changed(self):
        game = LiveGame(ITEMS)
        game.plan = "UNIT_BUILDER"
        with patch.object(game, "command", side_effect=[
                "PLAN|DISTRICT_CAMPUS|-123", "READY", "END"]) as cmd, \
                patch.object(game, "read", return_value={"turn": 65}), patch("bridge.live.time.sleep"):
            game.advance(64, 0)
            cmd.assert_called_with("verify", 64, -123)
            self.assertEqual(game.last_order, "DISTRICT_CAMPUS")

    @unittest.skipUnless(LuaRuntime, "Installer lupa pour tester Lua")
    def test_workers_and_expansion(self):
        source = (Path(__file__).parent / "bridge/development.lua").read_text(encoding="utf-8-sig")
        LuaRuntime().execute(source + """
        GameInfo={Units={UNIT_BUILDER={Hash=7}},Districts={DISTRICT_CAMPUS={Hash=8,Index=1}},Buildings={}}
        Game={GetCurrentGameTurn=function() return 20 end}
        CityOperationTypes={PARAM_UNIT_TYPE=1,PARAM_INSERT_MODE=2,VALUE_APPEND=3}
        YieldTypes={}
        local function city(id,hash)
            local q={GetSize=function() return hash==0 and 0 or 1 end,
                CanProduce=function(_,h) return h==7 end,
                GetCurrentProductionTypeHash=function() return hash end}
            return {GetID=function() return id end,GetBuildQueue=function() return q end,
                GetDistricts=function() return {HasDistrict=function() return false end} end}
        end
        local a,b=city(1,0),city(2,0)
        local p={GetCities=function() return {Members=function() return ipairs({a,b}) end} end}
        local plans=plansFor(p,a,{},2,true,true)
        assert(not plans[1] and plans[2].name=='UNIT_BUILDER')
        plans=plansFor(p,a,{},2,false,true)
        assert(plans[1].name=='UNIT_BUILDER' and not plans[2])
        b=city(2,7)
        assert(next(plansFor(p,a,{},2,false,true))==nil)
        """)
