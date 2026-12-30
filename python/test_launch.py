import unittest
from unittest.mock import patch
from bridge.launch import launch, START, BEGIN, READY
from bridge.live import LiveGame


class LaunchTest(unittest.TestCase):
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
             patch("bridge.launch.menu", side_effect=["STARTED", "WAIT", "CLOSED", "READY"]) as menu:
            launch(game)
            steam.assert_called_once_with("steam://rungameid/289070")
            self.assertEqual([call.args[1:] for call in menu.call_args_list],
                             [(2, START), (7, BEGIN), (7, BEGIN), (9, READY)])
