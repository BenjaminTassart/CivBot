"""Démarrage d'une nouvelle carte solo depuis le menu de Civ VI."""
import os
import time

PRESET = """
if ContextPtr:IsHidden() then return "WAIT" end
if CivBotConfigCallback then Events.LoadComplete.Remove(CivBotConfigCallback) end
GameConfiguration.SetToDefaults()
GameConfiguration.SetValue("GAME_NO_BARBARIANS",false)
CivBotConfigReady=false
CivBotConfigCallback=function(result,kind,options,fileType)
    if fileType~=SaveFileTypes.GAME_CONFIGURATION then return end
    Events.LoadComplete.Remove(CivBotConfigCallback)
    CivBotConfigCallback=nil
    CivBotConfigReady=true
end
Events.LoadComplete.Add(CivBotConfigCallback)
local file={Name="BOT",Location=SaveLocations.LOCAL_STORAGE,Type=SaveTypes.SINGLE_PLAYER,
    FileType=SaveFileTypes.GAME_CONFIGURATION,Directory=SaveDirectories.DEFAULT,
    IsAutosave=false,IsQuicksave=false}
if Network.LoadGame(file,ServerType.SERVER_TYPE_NONE)==false then
    Events.LoadComplete.Remove(CivBotConfigCallback)
    CivBotConfigCallback=nil
    error("Impossible de charger BOT.Civ6Cfg")
end
return "LOADING"
"""

CHECK_PRESET = """
if GameConfiguration.IsAnyMultiplayer() then error("BOT doit etre une configuration solo") end
local disabled=GameConfiguration.GetValue("GAME_NO_BARBARIANS")
if disabled~=true and disabled~=1 and disabled~="1" then
    error("BOT non charge ou option Sans barbares inactive. Verifier BOT.Civ6Cfg")
end
"""

START = """
if not CivBotConfigReady then return "WAIT" end
CivBotConfigReady=false
GameConfiguration.SetToPreGame()
GameConfiguration.RegenerateSeeds()
BuildHeadlessGameSetup()
RebuildPlayerParameters(true)
GameSetup_RefreshParameters()
ReleasePlayerParameters()
HideGameSetup()
local leader=PlayerConfigurations[0]:GetLeaderTypeName()
if not leader or leader=="" or leader=="RANDOM" then
    PlayerConfigurations[0]:SetLeaderTypeName("LEADER_TRAJAN")
end
""" + CHECK_PRESET + """
return "CONFIGURED"
"""

AUTO_START = """
if not Automation or not Automation.SetAutoStartEnabled or not Automation.IsAutoStartEnabled then
    return "UNAVAILABLE"
end
if Automation.IsAutoStartEnabled() then return "ALREADY" end
Automation.SetAutoStartEnabled(true)
return Automation.IsAutoStartEnabled() and "ENABLED" or "UNAVAILABLE"
"""
RESTORE = """
Automation.SetAutoStartEnabled(false)
return "RESTORED"
"""
HOST = """
if Network.HostGame(ServerType.SERVER_TYPE_NONE)==false then error("Creation de partie refusee") end
return "STARTED"
"""
BEGIN = """
if ContextPtr:IsHidden() then return "CLOSED" end
if not Controls.ActivateButton or Controls.ActivateButton:IsHidden() then return "WAIT" end
if Input.GetActiveContext()~=InputContext.Ready then return "WAIT" end
OnActivateButtonClicked()
return "CLICKED"
"""
SCREEN_CHECK = """
if Input.GetActiveContext()==InputContext.Ready then return "BUTTON" end
"""
READY = SCREEN_CHECK + """
local id = Game.GetLocalPlayer()
if not id or id < 0 or not Players[id] or not Players[id]:IsTurnActive() then return "WAIT" end
if Game.GetCurrentGameTurn() ~= 1 or GameConfiguration.IsSavedGame() then
    error("Nouvelle partie au tour 1 attendue")
end
""" + CHECK_PRESET + """
return "READY"
"""


def menu(game, context, script):
    code = "local ok,r=pcall(function()\n" + script + '\nend)\nprint("CIVRL|"..tostring(ok).."|"..tostring(r))'
    return game.execute(context, code, "menu")


def enable_start(game, context):
    result = menu(game, context, AUTO_START)
    game.note(f"Démarrage automatique Civ VI : {result}")
    return result == "ENABLED"


def launch(game, timeout=360, *, reloading=False, restore=False, saved=None):
    if not reloading and saved is None:
        from bridge.replay import save_folder
        preset = save_folder() / "BOT.Civ6Cfg"
        if not preset.is_file():
            raise RuntimeError(f"Préréglage solo introuvable : {preset}")
    deadline = time.monotonic() + timeout
    steam = False
    started = reloading
    status = "rechargement du tour 1" if reloading else "menu principal"
    ready = READY
    if reloading or saved is not None:
        # Le contexte précédent peut encore être actif pendant le chargement.
        ready = SCREEN_CHECK + """
if Game.GetCurrentGameTurn() ~= 1 or not GameConfiguration.IsSavedGame() then return "WAIT" end
local id = Game.GetLocalPlayer()
if not id or id < 0 or not Players[id] or not Players[id]:IsTurnActive() then return "WAIT" end
""" + CHECK_PRESET + """
return "READY"
"""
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
                    if saved is not None:
                        started = True
                        status = "reprise de la sauvegarde du tour 1"
                        saved.load(game, main)
                        restore = saved.restore_start
                    elif menu(game, main, PRESET) == "LOADING":
                        print("Chargement de BOT.Civ6Cfg…", flush=True)
                        status = "chargement de BOT.Civ6Cfg"
                        limit = min(deadline, time.monotonic() + 45)
                        while time.monotonic() < limit:
                            if menu(game, main, START) == "CONFIGURED":
                                restore = enable_start(game, main)
                                # Une déconnexion pendant HostGame ne doit pas provoquer un second lancement.
                                started = True
                                status = "chargement de la carte"
                                menu(game, main, HOST)
                                print("Préréglage BOT chargé, barbares désactivés.", flush=True)
                                break
                            time.sleep(.5)
                        else:
                            raise RuntimeError("Civ VI n'a pas confirmé le chargement de BOT.Civ6Cfg.")
            else:
                state = menu(game, screen, BEGIN) if screen is not None else "CLOSED"
                if state != "CLOSED":
                    status = "écran de chargement"
                    if state == "CLICKED":
                        game.note("Bouton Commencer activé via LoadScreen")
                elif loaded is not None:
                    result = menu(game, loaded, ready)
                    if result == "BUTTON":
                        status = "fermeture du bouton Commencer"
                    elif result == "READY":
                        if restore:
                            menu(game, loaded, RESTORE)
                        game.note("Écran de chargement fermé | tour 1 actif")
                        game.note("Préréglage BOT | absence de barbares vérifiée")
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
