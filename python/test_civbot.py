import unittest
from unittest.mock import patch
import struct
from env.civ6_env import Civ6Env, Simulation, ITEMS
from bridge.live import LiveGame

try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime = None


class Tests(unittest.TestCase):
    def test_interrupted_end_turn(self):
        game = LiveGame(ITEMS)
        state = "39,5,6,7,0,0,16,8,5,4,7|1,0,0,0,0,0,0,0,0,0,0"
        replies = ["BUILD", "MOVING", "END", "WAIT", state, "END", state.replace("39,", "40,")]
        with patch.object(game, "command", side_effect=replies) as command, \
                patch("bridge.live.time.sleep"), \
                patch("bridge.live.time.monotonic", side_effect=range(0,100,3)):
            self.assertEqual(game.advance(39, 2)["turn"], 40)
            self.assertEqual([call.args[0] for call in command.call_args_list],
                             ["act","explore","finish","poll","poll","retry","poll"])

    def test_rewards_masks(self):
        env = Civ6Env(Simulation())
        obs, _ = env.reset(seed=5)
        self.assertTrue(env.observation_space.contains(obs))
        self.assertFalse(env.action_masks()[0])
        with self.assertRaises(ValueError):
            env.step(0)
        obs, reward, _, _, _ = env.step(2)
        while env.action_masks()[0]:
            self.assertEqual(env.action_masks().sum(), 1)
            obs, reward, _, _, _ = env.step(0)
        self.assertGreater(reward, 0)
        self.assertFalse(env.action_masks()[2])
        self.assertTrue((env.action_masks() == obs[-len(ITEMS):]).all())

    def test_missing_turn(self):
        env = Civ6Env(Simulation())
        env.reset(seed=5)
        env.driver.turn += 1
        with self.assertRaises(RuntimeError):
            env.step(2)

    @unittest.skipUnless(LuaRuntime, "Installer lupa pour tester Lua")
    def test_tuner(self):
        lua = LuaRuntime()
        lua.execute("""
        turn=1
        function zero() return 0 end
        function yes() return true end
        function no() return false end
        function self(x) return x end
        GameConfiguration={IsAnyMultiplayer=no,IsHotseat=no}
        Game={GetLocalPlayer=zero,GetCurrentGameTurn=function() return turn end}
        UI={IsProcessingMessages=no,RequestAction=function() turn=turn+1 end}
        Players={[0]={IsTurnActive=yes,GetCities=self,GetCapitalCity=self,GetBuildQueue=self,
            GetSize=function() return current and 1 or 0 end,CanProduce=function(q,h,visible) return not visible or h~=-33 end,GetTechs=self,
            GetCulture=self,GetGrowth=self,GetTreasury=self,GetFoodSurplus=zero,
            GetPopulation=function() return 2 end,GetYield=zero,GetGoldYield=zero,
            GetTotalMaintenance=zero,GetProgressingCivic=zero,GetResearchingTech=zero,
            GetCurrentProductionTypeHash=function() return current end,
            GetScienceYield=zero,GetCultureYield=zero,HasCivic=no,
            GetUnits=function() return {Members=function() return ipairs(army) end} end,
            Members=function(p) return ipairs({p}) end}}
        army={}
        GameInfo={Buildings={BUILDING_MONUMENT={Hash=-32},BUILDING_GRANARY={Hash=-33}},Units={},Civics={},UnitOperations={}}
        YieldTypes={}
        local empty={__call=function() return ipairs({}) end}
        GameInfo.Technologies=setmetatable({},empty)
        GameInfo.Civics=setmetatable({CIVIC_FEUDALISM={Index=1}},empty)
        CityOperationTypes={PARAM_BUILDING_TYPE=1,PARAM_INSERT_MODE=2,VALUE_APPEND=3}
        CityManager={RequestOperation=function(city,op,params) current=params[1] end}
        ActionTypes={ACTION_ENDTURN=1}
        """)
        class Socket:
            data = b""
            def settimeout(self, seconds):
                assert seconds > 0
            def sendall(self, packet):
                size, tag = struct.unpack("<II", packet[:8])
                assert len(packet) == 8 + size
                message = packet[8:-1].decode()
                if tag == 4:
                    self.reply("APP" if message == "APP:" else "0\x00GameCore_Tuner\x007\x00InGame")
                else:
                    assert message.startswith("CMD:7:")
                    lua.globals().print = lambda line: self.reply("O\x00InGame: "+line)
                    lua.execute(message[6:])
            def reply(self, value):
                body = value.encode()+b"\x00"
                self.data = struct.pack("<II",len(body),3)+body
            def recv(self,n):
                n = min(n,3)
                buf,self.data = self.data[:n],self.data[n:]
                return buf
        with patch("socket.create_connection", return_value=Socket()):
            game = LiveGame(ITEMS)
            env = Civ6Env(game)
            env.reset()
            self.assertEqual(env.action_masks().nonzero()[0].tolist(), [2])
            env.step(2)
            self.assertEqual(env.action_masks().nonzero()[0].tolist(), [0])
            env.step(0)
            self.assertEqual(env.state.turn,3)
            # Lecture réelle du message Lua, y compris une direction hors carte.
            lua.execute("""
            GameInfo.Buildings.BUILDING_MONUMENT.Index=1
            GameInfo.Buildings.BUILDING_GRANARY.Index=2
            Players[0].GetBuildings=self
            Players[0].HasBuilding=function(_,index) return index==1 end
            Players[0].GetX=zero
            Players[0].GetY=zero
            YieldTypes={FOOD=1,PRODUCTION=2,GOLD=3}
            Map={GetAdjacentPlot=function(x,y,d)
                if d<5 then return {GetYield=function(_,index) return index end} end
            end}
            """)
            city = game.read()["cities"][0]
            self.assertEqual(city["buildings"], ["BUILDING_MONUMENT"])
            self.assertEqual(city["neighbors"], [5,5,10,15])
            lua.execute("Map=nil")
            lua.execute("""
            Players[2]={}
            local label={GetText=function() return response end}
            local button={IsHidden=no,GetChildren=function() return {label} end}
            ContextPtr={LookUpControl=function(self,path)
                if path:find("DiplomacyDealView") then return dealView end
                return self
            end,IsHidden=no,GetChildren=function() return {button} end}
            Locale={Lookup=function(k) return k end}
            DiplomacyManager={
                FindOpenSessionID=function() return 7 end,
                GetSessionInfo=function() return {FromPlayer=2,ToPlayer=0} end,
                CloseSession=function(s) closed=s end}
            response="OTHER"
            """)
            game.command("poll")
            self.assertIsNone(lua.globals().closed)
            lua.execute("response='LOC_DIPLO_CHOICE_NO_MANS_NO_EXCHANGE'")
            game.command("read")
            self.assertIsNone(lua.globals().closed)
            self.assertEqual(game.command("poll"), "MEETING")
            self.assertEqual(lua.globals().closed, 7)
            lua.execute("""
            closed=nil
            response='LOC_DIPLO_CHOICE_EXIT'
            """)
            self.assertEqual(game.command("poll"), "MEETING")
            lua.execute("""
            closed=nil
            ContextPtr.GetChildren=function()
                return {{IsHidden=no,GetChildren=function()
                    return {{GetText=function() return response end}} end},
                    {IsHidden=no,GetChildren=function() return {} end}}
            end
            """)
            game.command("poll")
            self.assertIsNone(lua.globals().closed)
            lua.execute("""
            ContextPtr.GetChildren=function()
                return {{IsHidden=no,GetChildren=function()
                    return {{GetText=function() return response end},
                            {GetText=function() return 'LOC_DIPLO_DELEGATION_CHOICE_NEGATIVE' end}}
                end},{IsHidden=no,GetChildren=function() return {} end}}
            end
            """)
            self.assertEqual(game.command("poll"), "MEETING")
            self.assertEqual(lua.globals().closed, 7)
            lua.execute("""
            dealView={IsHidden=no,GetText=function() return "LOC_DIPLOMACY_DEAL_REFUSE_DEAL" end}
            PlayerManager={GetAliveMajors=function() return {{GetID=function() return 2 end,
                IsHuman=function() return false end}} end}
            DealManager={HasPendingDeal=function() return pending end}
            DiplomacyManager.AddResponse=function(session,id,r) reply=r end
            pending=true
            """)
            game.command("poll")
            self.assertIsNone(lua.globals().reply)
            lua.execute("pending=false")
            self.assertEqual(game.command("poll"), "MEETING")
            self.assertEqual(lua.globals().reply, "NEGATIVE")
            lua.execute("ContextPtr=nil")
            self.assertEqual(game.command("retry",2), "ADVANCED")
            self.assertEqual(lua.globals().turn,3)
            lua.execute("""
            current=nil
            GameInfo.Units.UNIT_WARRIOR={Hash=123,UnitType="UNIT_WARRIOR"}
            GameInfo.Units[1]=GameInfo.Units.UNIT_WARRIOR
            army={{GetType=function() return 1 end}}
            """)
            self.assertEqual(game.read()["action_mask"][ITEMS.index("UNIT_WARRIOR")],0)
            lua.execute("""
            army={}
            GameConfiguration.IsLANMultiplayer=yes
            GameConfiguration.IsInternetMultiplayer=no
            GameConfiguration.GetGameSpeedType=zero
            GameInfo.GameSpeeds={[0]={GameSpeedType="GAMESPEED_ONLINE"}}
            PlayerManager={GetAliveMajors=function() return {} end}
            GameConfiguration.IsAnyMultiplayer=yes
            """)
            game.lan=True
            self.assertEqual(game.command("check"),"OK")
            game.lan=False
            game.solo_online=True
            with self.assertRaises(RuntimeError):
                game.command("check")
            lua.execute("GameConfiguration.IsAnyMultiplayer=no")
            self.assertEqual(game.command("check"),"OK")
            lua.execute("GameConfiguration.IsAnyMultiplayer=yes")
            game.solo_online=False
            game.lan=True
            self.assertEqual(game.read()["action_mask"][ITEMS.index("UNIT_WARRIOR")],1)
            lua.execute("""
            GameInfo.Units.UNIT_SETTLER={Hash=456}
            CityOperationTypes.PARAM_UNIT_TYPE=1
            orders=0
            CityManager.RequestOperation=function(city,op,params)
                orders=orders+1
                current=params[1]
            end
            """)
            self.assertEqual(game.read()["action_mask"],[1]+[0]*(len(ITEMS)-1))
            # Reproduire T5 : le bâtisseur était prévu avant la croissance.
            game.expand=False
            game.plan="UNIT_BUILDER"
            game.advance(3,0)
            self.assertEqual(lua.globals().current,456)
            self.assertEqual(lua.globals().orders,1)
            self.assertEqual(game.last_order,"UNIT_SETTLER")
            self.assertEqual(lua.globals().turn,4)
            self.assertEqual(game.command("act",4,len(ITEMS)),"BUSY")
            self.assertEqual(lua.globals().orders,1)
            lua.execute("""
            current=nil
            GameInfo.Units[1]={UnitType="UNIT_SETTLER"}
            army={{GetType=function() return 1 end,GetMovesRemaining=yes,
                   GetX=zero,GetY=zero}}
            army[1].GetMovesRemaining=function() return 2 end
            UnitOperationTypes={FOUND_CITY=17}
            UnitManager={CanStartOperation=yes,RequestOperation=function(u,op) founded=op end}
            """)
            game.read()
            self.assertFalse(game.expand)
            self.assertEqual(game.command("explore",4),"MOVING")
            self.assertEqual(lua.globals().founded,17)
            lua.execute("PlayerManager.GetAliveMajors=function() return {{GetID=function() return 2 end,IsHuman=yes}} end")
            with self.assertRaises(RuntimeError):
                game.read()
            lua.execute("PlayerManager.GetAliveMajors=function() return {} end")
            lua.execute("GameInfo.GameSpeeds[0].GameSpeedType='GAMESPEED_STANDARD'")
            with self.assertRaises(RuntimeError):
                game.read()
            lua.execute("GameConfiguration.IsInternetMultiplayer=yes")
            with self.assertRaises(RuntimeError):
                game.command("act",1,2)
            lua.execute("GameConfiguration.IsAnyMultiplayer=yes")
            with self.assertRaises(RuntimeError):
                game.read()


if __name__ == "__main__":
    unittest.main()

