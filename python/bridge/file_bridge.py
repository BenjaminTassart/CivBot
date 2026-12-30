"""
file_bridge.py — Bridge par fichiers (remplace le serveur TCP)

Surveille civbot_state.json écrit par Lua à chaque tour,
calcule une action (aléatoire ou via l'agent RL) et écrit
civbot_action.json que Lua lira.

Usage :
    python -m bridge.file_bridge           # Agent aléatoire (debug)
    python -m bridge.file_bridge --watch   # Mode surveillance continu

Ce script doit tourner dans le dossier où Civ6 écrit ses fichiers.
Sur Windows, Civ6 écrit dans le dossier courant au lancement de Steam/Epic.

Pour trouver le bon dossier : chercher où civbot_ready.txt apparaît
après avoir lancé une partie avec le mod activé.
"""

import os
import sys
import time
import json
import random
import logging
import argparse
from pathlib import Path
from datetime import datetime

# ============================================================
# Setup path
# ============================================================
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from bridge.protocol import decode_game_state, encode_action, ActionType, GameState

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [FileBridge] %(levelname)s: %(message)s",
)
logger = logging.getLogger("FileBridge")

# ============================================================
# Fichiers de communication (meme noms que GameBridge.lua)
# ============================================================

STATE_FILE  = "civbot_state.json"
ACTION_FILE = "civbot_action.json"
READY_FILE  = "civbot_ready.txt"

POLL_INTERVAL = 0.05   # 50ms entre chaque vérification


# ============================================================
# Watcher principal
# ============================================================

class FileBridge:
    """
    Surveille les fichiers ecrits par le mod Lua et repond avec des actions.
    """

    def __init__(self, watch_dir: str = ".", action_callback=None):
        self.watch_dir = Path(watch_dir)
        self.state_path  = self.watch_dir / STATE_FILE
        self.action_path = self.watch_dir / ACTION_FILE
        self.ready_path  = self.watch_dir / READY_FILE
        self.action_callback = action_callback or self._random_action
        self._last_mtime = 0
        self._turn_count = 0

    def wait_for_mod(self, timeout: float = 300.0):
        """Attend que le mod Lua signale qu'il est pret (fichier civbot_ready.txt) en testant plusieurs dossiers."""
        candidates = [
            self.watch_dir,
            Path("."),
            Path(os.environ.get("LOCALAPPDATA", "")) / "Firaxis Games" / "Sid Meier's Civilization VI",
            Path(os.environ.get("USERPROFILE", "")) / "Documents" / "My Games" / "Sid Meier's Civilization VI",
        ]
        
        # Supprimer les doublons et les chemins invalides
        unique_candidates = []
        for p in candidates:
            try:
                p_res = p.resolve() if p else None
                if p_res and p_res.exists() and p_res not in unique_candidates:
                    unique_candidates.append(p_res)
            except Exception:
                pass

        logger.info("En attente du mod Lua. Recherche de civbot_ready.txt dans :")
        for p in unique_candidates:
            logger.info(f"  -> {p}")
        logger.info("Lance Civ6 avec le mod active et commence une partie...")

        deadline = time.time() + timeout
        while time.time() < deadline:
            for path in unique_candidates:
                ready_path = path / READY_FILE
                if ready_path.exists():
                    try:
                        content = ready_path.read_text().strip()
                        logger.info(f"Mod Lua detecte dans {path} ! ({content})")
                        
                        # Re-configurer les chemins avec ce dossier trouve
                        self.watch_dir = path
                        self.state_path  = self.watch_dir / STATE_FILE
                        self.action_path = self.watch_dir / ACTION_FILE
                        self.ready_path  = self.watch_dir / READY_FILE
                        return True
                    except Exception:
                        pass
            time.sleep(0.5)

        logger.error("Timeout : le mod Lua ne s'est pas signale.")
        logger.error("Verifie que le mod est bien active dans le jeu et qu'une partie est lancee.")
        return False

    def run(self):
        """Boucle principale : surveille civbot_state.json et repond."""
        logger.info("FileBridge demarre — surveillance des fichiers...")
        logger.info(f"Dossier surveille : {self.watch_dir.resolve()}")

        while True:
            try:
                self._poll_once()
            except KeyboardInterrupt:
                logger.info("Arret demande.")
                break
            except Exception as e:
                logger.error(f"Erreur inattendue : {e}")
            time.sleep(POLL_INTERVAL)

    def _poll_once(self):
        """Verifie si un nouvel etat est disponible."""
        if not self.state_path.exists():
            return

        # Verifier si le fichier a ete mis a jour
        try:
            mtime = self.state_path.stat().st_mtime
        except FileNotFoundError:
            return

        if mtime <= self._last_mtime:
            return  # Pas de nouveau fichier

        self._last_mtime = mtime

        # Lire et parser l'etat
        try:
            raw = self.state_path.read_text(encoding="utf-8")
        except Exception as e:
            logger.error(f"Erreur lecture state : {e}")
            return

        if not raw.strip():
            return

        state = decode_game_state(raw)
        if state is None:
            logger.error("JSON invalide recu depuis Lua — PASS envoye")
            self._write_action(ActionType.PASS, 0)
            return

        self._turn_count += 1
        logger.info(
            f"Tour {state.turn} | "
            f"{len(state.cities)} cite(s) | "
            f"Actions legales : {sum(state.action_mask)}/{state.n_actions}"
        )

        if state.cities:
            city = state.cities[0]
            logger.info(
                f"  Capitale : pop={city.population} | "
                f"food={city.yields.food:.1f} | "
                f"prod={city.yields.production:.1f} | "
                f"sci={city.yields.science:.1f}"
            )

        # Calculer l'action
        action_type, action_id = self.action_callback(state)
        logger.info(f"  --> Action : {action_type} (id={action_id})")

        self._write_action(action_type, action_id)

    def _write_action(self, action_type: str, action_id: int):
        """Ecrit l'action dans civbot_action.json."""
        payload = encode_action(action_type, action_id)
        try:
            self.action_path.write_text(payload, encoding="utf-8")
        except Exception as e:
            logger.error(f"Erreur ecriture action : {e}")

    @staticmethod
    def _random_action(state: GameState) -> tuple[str, int]:
        """Agent aleatoire : choisit une action legale au hasard."""
        mask = state.action_mask
        legal = [i for i, m in enumerate(mask) if m == 1]
        if not legal:
            return ActionType.PASS, 0

        idx = random.choice(legal)
        if idx == 0:
            return ActionType.PASS, 0

        # Determiner le type selon l'index
        # (approximation : en vrai, utiliser index_to_action avec n_buildings/n_districts)
        return ActionType.BUILD_BUILDING, idx - 1


# ============================================================
# Trouver automatiquement le dossier Civ6
# ============================================================

def find_civ6_folder() -> str:
    """
    Cherche automatiquement le dossier ou Civ6 ecrit ses fichiers.
    Strategies dans l'ordre :
      1. Dossier courant (si civbot_ready.txt existe deja)
      2. AppData local Firaxis
      3. Dossier Steam courant
    """
    candidates = [
        Path("."),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Firaxis Games" / "Sid Meier's Civilization VI",
        Path(os.environ.get("USERPROFILE", "")) / "Documents" / "My Games" / "Sid Meier's Civilization VI",
    ]

    for path in candidates:
        if path.exists():
            ready = path / READY_FILE
            if ready.exists():
                logger.info(f"Dossier Civ6 trouve : {path.resolve()}")
                return str(path)

    # Retourner le dossier courant par defaut
    return "."


# ============================================================
# Point d'entree
# ============================================================

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CivBot File Bridge")
    parser.add_argument(
        "--dir", type=str, default=None,
        help="Dossier a surveiller (auto-detecte si absent)"
    )
    parser.add_argument(
        "--no-wait", action="store_true",
        help="Ne pas attendre le signal du mod (utile pour debug)"
    )
    args = parser.parse_args()

    watch_dir = args.dir or find_civ6_folder()
    bridge = FileBridge(watch_dir=watch_dir)

    if not args.no_wait:
        ok = bridge.wait_for_mod(timeout=300.0)
        if not ok:
            sys.exit(1)

    bridge.run()
