"""
log_bridge.py — Bridge qui lit l'etat depuis Lua.log et ecrit civbot_action.lua

Deux canaux :
  Civ6 → Python : print() dans Lua.log (toujours disponible)
  Python → Civ6 : civbot_action.lua via dofile() (si disponible dans Lua)

Usage:
    python -m bridge.log_bridge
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

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from bridge.protocol import decode_game_state, ActionType, GameState
from bridge.tuner_client import TunerClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [LogBridge] %(levelname)s: %(message)s",
)
logger = logging.getLogger("LogBridge")


# ============================================================
# Chemins
# ============================================================

LUA_LOG_PATH = Path(os.environ.get("LOCALAPPDATA", "")) / \
    "Firaxis Games" / "Sid Meier's Civilization VI" / "Logs" / "Lua.log"

POLL_INTERVAL = 0.1   # 100ms


# ============================================================
# Lecteur du Lua.log
# ============================================================

class LuaLogWatcher:
    """
    Surveille le Lua.log de Civ6 et extrait les blocs [CIVBOT_STATE_BEGIN/END].
    """

    def __init__(self, log_path: Path):
        self.log_path = log_path
        self._file_pos = 0   # Position dans le fichier (on lit seulement le nouveau)
        self._in_state = False
        self._state_lines = []

        # Se positionner a la fin du fichier actuel (ignorer l'historique)
        if log_path.exists():
            self._file_pos = log_path.stat().st_size
            logger.info(f"Lua.log trouve ({self._file_pos} octets) — surveillance des nouvelles lignes")
        else:
            logger.warning(f"Lua.log introuvable : {log_path}")

    def poll(self) -> list[str]:
        """
        Lit les nouvelles lignes depuis la derniere position.
        Retourne les JSON complets extraits des blocs [CIVBOT_STATE_BEGIN/END].
        """
        if not self.log_path.exists():
            return []

        states_found = []

        try:
            with open(self.log_path, "r", encoding="utf-8", errors="replace") as f:
                f.seek(self._file_pos)
                new_text = f.read()
                self._file_pos = f.tell()
        except Exception as e:
            logger.error(f"Erreur lecture Lua.log: {e}")
            return []

        if not new_text:
            return []

        for line in new_text.splitlines():
            # Supprimer le prefixe "GameBridge: " que Civ6 ajoute
            clean = line
            for prefix in ["GameBridge: ", "CivBot: "]:
                if prefix in clean:
                    clean = clean[clean.index(prefix) + len(prefix):]
                    break

            if "[CIVBOT_STATE_BEGIN]" in clean:
                self._in_state = True
                self._state_lines = []

            elif "[CIVBOT_STATE_END]" in clean:
                if self._in_state and self._state_lines:
                    full_json = "".join(self._state_lines)
                    states_found.append(full_json)
                self._in_state = False
                self._state_lines = []

            elif self._in_state:
                # Supprimer le prefixe de chunk si present
                if "[CIVBOT_CHUNK] " in clean:
                    chunk_idx = clean.index("[CIVBOT_CHUNK] ") + len("[CIVBOT_CHUNK] ")
                    clean = clean[chunk_idx:]
                if clean.strip():
                    self._state_lines.append(clean)

        return states_found



# ============================================================
# Agent aleatoire
# ============================================================

def random_action(state: GameState) -> tuple[str, int]:
    """Choisit une action legale aleatoire."""
    mask = state.action_mask
    legal = [i for i, m in enumerate(mask) if m == 1]
    if not legal:
        return ActionType.PASS, 0
    idx = random.choice(legal)
    if idx == 0:
        return ActionType.PASS, 0
    return ActionType.BUILD_BUILDING, idx - 1


# ============================================================
# Boucle principale
# ============================================================

class LogBridge:

    def __init__(self, action_callback=None):
        self.watcher = LuaLogWatcher(LUA_LOG_PATH)
        self.action_callback = action_callback or random_action
        self.tuner_client = TunerClient()
        self._turn_count = 0

    def run(self):
        logger.info("LogBridge demarre")
        logger.info(f"Surveillance : {LUA_LOG_PATH}")
        logger.info("Lance Civ6 avec le mod et commence une partie...")

        while True:
            try:
                self._poll_once()
            except KeyboardInterrupt:
                logger.info("Arret.")
                break
            except Exception as e:
                logger.error(f"Erreur: {e}")
            time.sleep(POLL_INTERVAL)

    def _poll_once(self):
        states = self.watcher.poll()
        for raw_json in states:
            self._process_state(raw_json)

    def _process_state(self, raw_json: str):
        # Nettoyer le JSON (Lua.log peut avoir des artefacts)
        raw_json = raw_json.strip()

        state = decode_game_state(raw_json)
        if state is None:
            logger.error(f"JSON invalide (longueur={len(raw_json)}) — PASS envoye")
            logger.debug(f"Debut du JSON: {raw_json[:200]}")
            self.tuner_client.send_action(ActionType.PASS, 0)
            return

        self._turn_count += 1
        logger.info(
            f"--- Tour {state.turn} | "
            f"{len(state.cities)} cite(s) | "
            f"Actions legales: {sum(state.action_mask)}/{state.n_actions}"
        )

        if state.cities:
            city = state.cities[0]
            logger.info(
                f"    Capitale '{city.city_name}': "
                f"pop={city.population} | "
                f"food={city.yields.food:.1f} | "
                f"prod={city.yields.production:.1f} | "
                f"sci={city.yields.science:.1f}"
            )

        # Calculer l'action
        action_type, action_id = self.action_callback(state)
        logger.info(f"    --> Action: {action_type} (id={action_id})")

        # Envoyer l'action via FireTuner
        self.tuner_client.send_action(action_type, action_id)


# ============================================================
# Point d'entree
# ============================================================

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CivBot Log Bridge")
    parser.add_argument("--log", type=str, default=str(LUA_LOG_PATH),
                        help="Chemin vers Lua.log")
    args = parser.parse_args()

    bridge = LogBridge()
    bridge.run()
