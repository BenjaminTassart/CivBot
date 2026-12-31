"""Sauvegarde locale de référence et rechargement entre deux essais."""
import os
import re
import time
from pathlib import Path
from uuid import uuid4

from bridge.launch import menu, enable_start


def save_folder():
    documents = Path.home() / "Documents"
    if os.name == "nt":
        import winreg
        key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as folders:
            documents = Path(os.path.expandvars(winreg.QueryValueEx(folders, "Personal")[0]))
    return documents / "My Games" / "Sid Meier's Civilization VI" / "Saves" / "Single"


IDENTITY = """
if GameConfiguration.IsAnyMultiplayer() then error("Solo uniquement") end
local seed=MapConfiguration.GetValue("RANDOM_SEED")
local sync=GameConfiguration.GetValue("GAME_SYNC_RANDOM_SEED")
if seed==nil or sync==nil then error("Graines de partie indisponibles") end
local leader=PlayerConfigurations[Game.GetLocalPlayer()]:GetLeaderTypeName()
return tostring(Game.GetCurrentGameTurn()).."|"..tostring(seed).."|"..tostring(sync).."|"..tostring(leader)
"""


def start_identity(game):
    """Graines de carte et de partie, puis dirigeant, indépendamment du nom de sauvegarde."""
    turn, seeds = menu(game, game.context, IDENTITY).split("|", 1)
    if turn != "1":
        raise RuntimeError("Tour 1 attendu avant de jouer.")
    return seeds


class Replay:
    restore_start = False

    def __init__(self, folder=None, name=None):
        root = save_folder() if folder is None else Path(folder)
        if not root.is_dir():
            raise RuntimeError(f"Dossier des sauvegardes solo introuvable : {root}")
        if name is not None and not re.fullmatch(r"CivBot_T1_[0-9a-f]{16}\.Civ6Save", name):
            raise ValueError("Nom de sauvegarde invalide")
        self.path = root / (name or f"CivBot_T1_{uuid4().hex[:16]}.Civ6Save")
        self.file_lua = """
local file={Name="%s",Location=SaveLocations.LOCAL_STORAGE,Type=SaveTypes.SINGLE_PLAYER,
            IsAutosave=false,IsQuicksave=false,Directory=SaveDirectories.DEFAULT}
""" % self.path.stem

    def signature(self):
        with self.path.open("rb") as stream:
            if stream.read(4) != b"CIV6":
                return None
        stat = self.path.stat()
        if stat.st_size > 1024:
            return stat.st_size, stat.st_mtime_ns

    def prepare(self, game, attempt):
        seeds = start_identity(game)
        if attempt > 1:
            if seeds != self.seeds:
                raise RuntimeError("La carte rechargée ne correspond pas au départ enregistré.")
            game.note("Retour au tour 1 vérifié")
            return

        self.seeds = seeds
        if self.path.exists():
            raise RuntimeError("Sauvegarde déjà présente, écrasement refusé.")
        result = menu(game, game.context, self.file_lua + """
if Game.GetCurrentGameTurn()~=1 or GameConfiguration.IsAnyMultiplayer() then error("Départ invalide") end
if Network.SaveGame(file)==false then error("Sauvegarde refusée") end
return "SAVING"
""")
        if result != "SAVING":
            raise RuntimeError("Demande de sauvegarde non confirmée.")
        # L'écriture par Civ VI est asynchrone.
        previous = None
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            time.sleep(1)
            try:
                current = self.signature()
            except (FileNotFoundError, PermissionError):
                current = None
            if current and current == previous:
                self.saved = current
                game.note(f"Départ sauvegardé {self.path}")
                print(f"Tour 1 sauvegardé dans {self.path}", flush=True)
                return
            previous = current
        raise TimeoutError(f"Sauvegarde du tour 1 non confirmée : {self.path}")

    def reload(self, game, expected_turn):
        if self.signature() != self.saved:
            raise RuntimeError("Sauvegarde de départ modifiée, rechargement annulé.")
        if menu(game, game.context, IDENTITY) != f"{expected_turn}|{self.seeds}":
            raise RuntimeError("Partie ou tour inattendu, rechargement annulé.")
        self.load(game, game.context)

    def load(self, game, context):
        if self.signature() != self.saved:
            raise RuntimeError("Sauvegarde de départ modifiée, rechargement annulé.")
        print("Rechargement du tour 1…", flush=True)
        self.restore_start = enable_start(game, context)
        try:
            result = menu(game, context, self.file_lua + """
if Network.LoadGame(file,ServerType.SERVER_TYPE_NONE)==false then error("Chargement refusé") end
return "LOADING"
""")
        except (ConnectionError, TimeoutError):
            # Le changement de carte peut fermer FireTuner avant la réponse.
            # launch attendra la confirmation, sans relancer la commande.
            game.note("Connexion interrompue pendant le chargement, vérification au prochain essai")
            return
        if result != "LOADING":
            raise RuntimeError("Demande de rechargement non confirmée.")
