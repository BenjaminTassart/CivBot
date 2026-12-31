import unittest
import tempfile
from unittest.mock import patch
from pathlib import Path
from bridge.launch import launch, PRESET, START, BEGIN, READY, AUTO_START, HOST, RESTORE
from bridge.live import LiveGame
from bridge.replay import Replay


class LaunchTest(unittest.TestCase):
    def test_resume_from_menu(self):
        replay=Replay()
        replay.path.write_bytes(b"CIV6"+bytes(2000))
        replay.saved=replay.signature()
        game=LiveGame(())
        with patch.object(game,"contexts",side_effect=["LS:2:MainMenu","LS:9:InGame"]), \
             patch("bridge.launch.time.sleep"), \
             patch("bridge.launch.menu",side_effect=["ENABLED","READY","RESTORED"]) as menu, \
             patch("bridge.replay.menu",return_value="LOADING") as load:
            launch(game,saved=replay)
            load.assert_called_once()
            self.assertEqual(load.call_args.args[1],2)
            self.assertIn(replay.path.stem,load.call_args.args[2])
            self.assertIn("IsSavedGame",menu.call_args_list[1].args[2])

    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.config = Path(root.name) / "BOT.Civ6Cfg"
        self.config.touch()
        folder = patch("bridge.replay.save_folder", return_value=self.config.parent)
        folder.start()
        self.addCleanup(folder.stop)

    def test_missing_preset(self):
        self.config.unlink()
        with self.assertRaisesRegex(RuntimeError, "BOT.Civ6Cfg"):
            launch(LiveGame(()))

    def test_preset_requires_confirmation_and_no_barbarians(self):
        try:
            from lupa import LuaRuntime, LuaError
        except ImportError:
            self.skipTest("Installer lupa pour tester Lua")
        lua = LuaRuntime()
        lua.execute("""
        local function noop() end
        local function no() return false end
        ContextPtr={IsHidden=no}
        Events={LoadComplete={Add=function(f) callback=f end,Remove=noop}}
        SaveFileTypes={GAME_CONFIGURATION=42}
        SaveDirectories={DEFAULT=1}
        SaveTypes={SINGLE_PLAYER=2}
        SaveLocations={LOCAL_STORAGE=3}
        ServerType={SERVER_TYPE_NONE=0}
        GameConfiguration={SetToDefaults=noop,SetToPreGame=noop,RegenerateSeeds=noop,
            SetValue=function(k,v) options=v end,GetValue=function(k) return options end,
            IsAnyMultiplayer=no}
        PlayerConfigurations={[0]={GetLeaderTypeName=function() return "LEADER_OTHER" end}}
        Network={LoadGame=function(f) assert(f.Name=="BOT" and f.FileType==42) end,
                 HostGame=function() hosted=true end}
        BuildHeadlessGameSetup=noop
        RebuildPlayerParameters=noop
        GameSetup_RefreshParameters=noop
        ReleasePlayerParameters=noop
        HideGameSetup=noop
        """)
        self.assertEqual(lua.execute(PRESET), "LOADING")
        lua.execute("callback(0,2,0,99)")
        self.assertEqual(lua.execute(START), "WAIT")
        lua.execute("callback(0,2,0,42)")
        with self.assertRaises(LuaError):
            lua.execute(START)
        self.assertFalse(lua.globals().hosted)
        lua.execute(PRESET)
        lua.execute("options=true; callback(0,2,0,42)")
        self.assertEqual(lua.execute(START), "CONFIGURED")
        self.assertEqual(lua.execute(HOST), "STARTED")
        self.assertTrue(lua.globals().hosted)

    def test_reload_waits_without_starting_another_game(self):
        game = LiveGame(())
        with patch.object(game, "contexts", side_effect=[ConnectionError(), "LS:2:MainMenu",
                          "LS:7:LoadScreen", "LS:9:InGame"]), \
             patch("bridge.launch.os.startfile", create=True) as steam, \
             patch("bridge.launch.time.sleep"), \
             patch("bridge.launch.menu", side_effect=["CLOSED", "READY"]) as menu:
            launch(game, reloading=True)
            steam.assert_not_called()
            self.assertEqual(menu.call_args_list[0].args[2], BEGIN)
            self.assertIn("IsSavedGame", menu.call_args_list[1].args[2])

    def test_wait_for_button_even_with_in_game_context(self):
        game = LiveGame(())
        with patch.object(game, "contexts", side_effect=["LS:9:InGame",
                  "LS:7:LoadScreen\0" + "9:InGame", "LS:9:InGame"]), \
             patch("bridge.launch.time.sleep"), \
             patch("bridge.launch.menu", side_effect=["BUTTON","CLICKED","READY","RESTORED"]) as menu:
            launch(game, reloading=True, restore=True)
            self.assertEqual([call.args[1] for call in menu.call_args_list], [9,7,9,9])
            self.assertEqual(menu.call_args_list[-1].args[2], RESTORE)

    def test_wrong_map_or_missing_save(self):
        game = LiveGame(())
        game.context = 7
        with tempfile.TemporaryDirectory() as root:
            replay = Replay(root)
            with patch("bridge.replay.menu", side_effect=["1|123|456", "SAVING"]), \
                 patch("bridge.replay.time.monotonic", side_effect=[0, 61]):
                with self.assertRaises(TimeoutError):
                    replay.prepare(game, 1)
            with patch("bridge.replay.menu", return_value="1|123|789"):
                with self.assertRaisesRegex(RuntimeError, "carte"):
                    replay.prepare(game, 2)

    def test_existing_game(self):
        game = LiveGame(())
        with patch.object(game, "contexts", return_value="LS:4:InGame\0"), \
             patch.object(game, "execute") as execute:
            with self.assertRaisesRegex(RuntimeError, "déjà ouverte"):
                launch(game)
            execute.assert_not_called()

    def test_steam_to_turn_one(self):
        game = LiveGame(())
        states = [ConnectionError(), "LS:2:MainMenu", "LS:2:MainMenu",
                  "LS:7:LoadScreen", "LS:7:LoadScreen\0" + "9:InGame"]
        with patch.object(game, "contexts", side_effect=states), \
             patch("bridge.launch.os.startfile", create=True) as steam, \
             patch("bridge.launch.time.sleep"), \
             patch("bridge.launch.menu", side_effect=["LOADING", "WAIT", "CONFIGURED", "ENABLED",
                   "STARTED", "WAIT", "CLOSED", "READY", "RESTORED"]) as menu:
            launch(game)
            steam.assert_called_once_with("steam://rungameid/289070")
            self.assertEqual([call.args[1:] for call in menu.call_args_list],
                             [(2, PRESET), (2, START), (2, START), (2, AUTO_START), (2, HOST),
                              (7, BEGIN), (7, BEGIN), (9, READY), (9, RESTORE)])
