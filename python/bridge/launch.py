"""Démarrage d'une nouvelle carte solo depuis le menu de Civ VI."""
import os
import time

START = """
if ContextPtr:IsHidden() then return "WAIT" end
GameConfiguration.SetToDefaults()
GameConfiguration.SetValue("RULESET", nil)
BuildHeadlessGameSetup()
RebuildPlayerParameters(true)
GameSetup_RefreshParameters()
ReleasePlayerParameters()
HideGameSetup()
GameConfiguration.SetGameSpeedType(DB.MakeHash("GAMESPEED_ONLINE"))
PlayerConfigurations[0]:SetLeaderTypeName("LEADER_TRAJAN")
Network.HostGame(ServerType.SERVER_TYPE_NONE)
return "STARTED"
"""
BEGIN = """
if ContextPtr:IsHidden() then return "CLOSED" end
if Controls.ActivateButton:IsHidden() then return "WAIT" end
OnActivateButtonClicked()
return "CLOSED"
"""
READY = """
local id = Game.GetLocalPlayer()
if not id or id < 0 or not Players[id] or not Players[id]:IsTurnActive() then return "WAIT" end
if Game.GetCurrentGameTurn() ~= 1 or GameConfiguration.IsSavedGame()
    or PlayerConfigurations[id]:GetLeaderTypeName() ~= "LEADER_TRAJAN" then
    error("Nouvelle partie de Trajan au tour 1 attendue")
end
return "READY"
"""


def menu(game, context, script):
    code = "local ok,r=pcall(function()\n" + script + '\nend)\nprint("CIVRL|"..tostring(ok).."|"..tostring(r))'
    return game.execute(context, code, "menu")


def launch(game, timeout=360):
    deadline = time.monotonic() + timeout
    steam = started = False
    status = "menu principal"
    while time.monotonic() < deadline:
        try:
            contexts = game.contexts()
            main = game.find_context(contexts, "MainMenu")
            loaded = game.find_context(contexts, "InGame")
            screen = game.find_context(contexts, "LoadScreen")
            if not started:
                if loaded is not None:
                    raise RuntimeError("Partie déjà ouverte. Revenir au menu principal ou choisir 4.")
                if main is not None:
                    # Une déconnexion pendant HostGame laisse le résultat incertain.
                    # Ne jamais envoyer une seconde demande de création.
                    started = True
                    status = "chargement de la carte"
                    if menu(game, main, START) == "WAIT":
                        started = False
                        status = "menu principal"
                    else:
                        print("Création de la partie solo avec Trajan…", flush=True)
            elif screen is not None and menu(game, screen, BEGIN) == "WAIT":
                status = "écran de chargement"
            elif loaded is not None and menu(game, loaded, READY) == "READY":
                return
        except OSError:
            if not steam and not started:
                print("Ouverture de Civ VI via Steam…", flush=True)
                os.startfile("steam://rungameid/289070")
                steam = True
        finally:
            game.close()
        time.sleep(2)
    raise TimeoutError(f"En attente de {status}. Vérifier Steam, FireTuner et les fenêtres de Civ VI.")
