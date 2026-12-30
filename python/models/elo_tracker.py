"""
elo_tracker.py — Système Elo local + Self-Play

Maintient un pool de checkpoints du modèle courant et organise des parties
d'évaluation entre le modèle actuel et ses versions précédentes.

Basé sur : https://en.wikipedia.org/wiki/Elo_rating_system

Architecture :
    - Le modèle est évalué périodiquement contre son pool de checkpoints
    - Le score Elo monte si le modèle bat ses prédécesseurs
    - Les checkpoints sont sauvegardés à intervalles réguliers
    - Le pool conserve les N derniers checkpoints (FIFO)
"""

import os
import json
import math
import logging
import random
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional
from pathlib import Path

from training.config import (
    ELO_INITIAL,
    ELO_K_FACTOR,
    SELF_PLAY_OPPONENT_POOL,
    SELF_PLAY_EVAL_GAMES,
    CHECKPOINT_DIR,
    LOG_DIR,
)

logger = logging.getLogger("CivBot.Elo")


# ============================================================
# Structures de données
# ============================================================

@dataclass
class PlayerRecord:
    """Enregistrement d'un modèle dans le système Elo."""
    model_path: str
    elo: float = ELO_INITIAL
    wins: int = 0
    losses: int = 0
    draws: int = 0
    timestep: int = 0
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    @property
    def games_played(self) -> int:
        return self.wins + self.losses + self.draws

    @property
    def winrate(self) -> float:
        if self.games_played == 0:
            return 0.0
        return self.wins / self.games_played


# ============================================================
# Calcul Elo
# ============================================================

def expected_score(rating_a: float, rating_b: float) -> float:
    """Probabilité de victoire attendue pour A contre B."""
    return 1.0 / (1.0 + 10.0 ** ((rating_b - rating_a) / 400.0))


def update_elo(
    rating_a: float,
    rating_b: float,
    score_a: float,   # 1.0 = victoire A, 0.5 = draw, 0.0 = défaite A
    k: float = ELO_K_FACTOR,
) -> tuple[float, float]:
    """
    Met à jour les ratings Elo après une partie.
    Retourne les nouveaux ratings (rating_a_new, rating_b_new).
    """
    ea = expected_score(rating_a, rating_b)
    eb = expected_score(rating_b, rating_a)
    score_b = 1.0 - score_a

    new_a = rating_a + k * (score_a - ea)
    new_b = rating_b + k * (score_b - eb)
    return new_a, new_b


# ============================================================
# Tracker Elo principal
# ============================================================

class EloTracker:
    """
    Gère le pool de checkpoints et les évaluations Elo pour le self-play.
    
    Utilisation :
        tracker = EloTracker()
        
        # Après chaque checkpoint sauvegardé :
        tracker.add_checkpoint(path, timestep)
        
        # Pour évaluer le modèle courant :
        results = tracker.evaluate_current(current_model, env_factory)
        tracker.update_current_elo(results)
    """

    def __init__(
        self,
        checkpoint_dir: str = CHECKPOINT_DIR,
        log_dir: str = LOG_DIR,
        pool_size: int = SELF_PLAY_OPPONENT_POOL,
    ):
        self.checkpoint_dir = Path(checkpoint_dir)
        self.log_dir = Path(log_dir)
        self.pool_size = pool_size
        
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        
        # Pool de checkpoints (FIFO, max pool_size)
        self.opponent_pool: list[PlayerRecord] = []
        
        # Modèle courant
        self.current: PlayerRecord = PlayerRecord(
            model_path="current",
            elo=ELO_INITIAL,
        )
        
        # Historique des évaluations
        self.evaluation_history: list[dict] = []
        
        # Charger l'historique si existant
        self._load_state()

    # ----------------------------------------------------------
    # Gestion des checkpoints
    # ----------------------------------------------------------

    def add_checkpoint(self, model_path: str, timestep: int):
        """
        Ajoute un checkpoint au pool d'adversaires.
        Le checkpoint hérite du rating Elo actuel.
        """
        record = PlayerRecord(
            model_path=model_path,
            elo=self.current.elo,    # Hérite du rating courant
            timestep=timestep,
        )
        self.opponent_pool.append(record)
        
        # Garder seulement les N derniers
        if len(self.opponent_pool) > self.pool_size:
            removed = self.opponent_pool.pop(0)
            logger.info(f"[Elo] Checkpoint retiré du pool : {removed.model_path} (Elo={removed.elo:.0f})")
        
        logger.info(f"[Elo] Checkpoint ajouté : {model_path} (Elo={record.elo:.0f}, pool={len(self.opponent_pool)})")
        self._save_state()

    # ----------------------------------------------------------
    # Sélection de l'adversaire
    # ----------------------------------------------------------

    def sample_opponent(self, strategy: str = "uniform") -> Optional[PlayerRecord]:
        """
        Sélectionne un adversaire depuis le pool.
        
        Strategies :
            "uniform"  : Aléatoire parmi tous les checkpoints
            "latest"   : Dernier checkpoint (plus difficile)
            "weakest"  : Checkpoint avec le plus faible Elo (pour calibration)
            "closest"  : Checkpoint avec le rating le plus proche du courant
        """
        if not self.opponent_pool:
            logger.warning("[Elo] Pool d'adversaires vide — pas de self-play possible")
            return None

        if strategy == "uniform":
            return random.choice(self.opponent_pool)
        elif strategy == "latest":
            return self.opponent_pool[-1]
        elif strategy == "weakest":
            return min(self.opponent_pool, key=lambda r: r.elo)
        elif strategy == "closest":
            return min(self.opponent_pool, key=lambda r: abs(r.elo - self.current.elo))
        else:
            return random.choice(self.opponent_pool)

    # ----------------------------------------------------------
    # Mise à jour Elo après évaluation
    # ----------------------------------------------------------

    def record_game_result(
        self,
        opponent: PlayerRecord,
        outcome: str,  # "win", "loss", "draw"
    ):
        """
        Enregistre le résultat d'une partie et met à jour les ratings.
        
        Args:
            opponent: Le checkpoint adversaire
            outcome: Résultat du point de vue du modèle courant
        """
        score_map = {"win": 1.0, "draw": 0.5, "loss": 0.0}
        score = score_map.get(outcome, 0.5)

        old_elo_current = self.current.elo
        old_elo_opponent = opponent.elo

        new_elo_current, new_elo_opponent = update_elo(
            self.current.elo,
            opponent.elo,
            score,
        )

        self.current.elo = new_elo_current
        opponent.elo = new_elo_opponent

        if outcome == "win":
            self.current.wins += 1
            opponent.losses += 1
        elif outcome == "loss":
            self.current.losses += 1
            opponent.wins += 1
        else:
            self.current.draws += 1
            opponent.draws += 1

        logger.info(
            f"[Elo] {outcome.upper()} | "
            f"Current {old_elo_current:.0f} → {new_elo_current:.0f} | "
            f"Opponent {old_elo_opponent:.0f} → {new_elo_opponent:.0f}"
        )

        self.evaluation_history.append({
            "timestamp": datetime.now().isoformat(),
            "outcome": outcome,
            "elo_current": new_elo_current,
            "elo_opponent": new_elo_opponent,
            "opponent_path": opponent.model_path,
        })
        self._save_state()

    # ----------------------------------------------------------
    # Évaluation automatisée
    # ----------------------------------------------------------

    def evaluate_vs_pool(
        self,
        evaluate_fn,   # Callable[[str], str] : prend un chemin de checkpoint, retourne "win"/"loss"/"draw"
        n_games: int = SELF_PLAY_EVAL_GAMES,
    ) -> dict:
        """
        Lance N parties d'évaluation contre des adversaires du pool.
        
        Args:
            evaluate_fn: Fonction qui fait jouer le modèle courant contre un checkpoint
                         et retourne "win", "loss", ou "draw"
            n_games: Nombre de parties à jouer
            
        Returns:
            Résumé des résultats
        """
        if not self.opponent_pool:
            logger.warning("[Elo] Pool vide — évaluation ignorée")
            return {"wins": 0, "losses": 0, "draws": 0, "elo": self.current.elo}

        results = {"wins": 0, "losses": 0, "draws": 0}

        for i in range(n_games):
            opponent = self.sample_opponent(strategy="closest")
            if opponent is None:
                break

            logger.info(f"[Elo] Partie {i+1}/{n_games} vs {Path(opponent.model_path).name} (Elo={opponent.elo:.0f})")

            try:
                outcome = evaluate_fn(opponent.model_path)
                self.record_game_result(opponent, outcome)
                results[outcome + "s"] += 1
            except Exception as e:
                logger.error(f"[Elo] Erreur pendant l'évaluation : {e}")

        results["elo"] = self.current.elo
        results["winrate"] = results["wins"] / max(1, n_games)

        logger.info(
            f"[Elo] Résumé : {results['wins']}W / {results['losses']}L / {results['draws']}D | "
            f"Elo final : {self.current.elo:.0f}"
        )
        return results

    # ----------------------------------------------------------
    # Affichage
    # ----------------------------------------------------------

    def print_leaderboard(self):
        """Affiche le classement Elo du pool + modèle courant."""
        print("\n" + "="*60)
        print("🏆 CLASSEMENT ELO — CivBot Self-Play")
        print("="*60)
        
        all_records = [self.current] + self.opponent_pool
        all_records.sort(key=lambda r: r.elo, reverse=True)
        
        for i, record in enumerate(all_records, 1):
            name = "★ CURRENT" if record.model_path == "current" else Path(record.model_path).stem
            bar_len = int(record.elo / 100)
            bar = "█" * min(bar_len, 20)
            print(f"  {i:2d}. {name:<25} Elo={record.elo:6.0f}  {bar}")
        
        print("="*60 + "\n")

    # ----------------------------------------------------------
    # Persistance
    # ----------------------------------------------------------

    def _save_state(self):
        """Sauvegarde l'état du tracker en JSON."""
        state_path = self.log_dir / "elo_state.json"
        state = {
            "current": asdict(self.current),
            "pool": [asdict(r) for r in self.opponent_pool],
            "history": self.evaluation_history[-100:],  # Garder les 100 derniers
        }
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, ensure_ascii=False)

    def _load_state(self):
        """Charge l'état du tracker depuis JSON si disponible."""
        state_path = self.log_dir / "elo_state.json"
        if not state_path.exists():
            return

        try:
            with open(state_path, "r", encoding="utf-8") as f:
                state = json.load(f)
            
            # Restaurer le modèle courant
            curr_data = state.get("current", {})
            self.current = PlayerRecord(**curr_data)
            
            # Restaurer le pool
            self.opponent_pool = [
                PlayerRecord(**r) for r in state.get("pool", [])
            ]
            
            # Restaurer l'historique
            self.evaluation_history = state.get("history", [])
            
            logger.info(
                f"[Elo] État chargé : "
                f"Elo courant={self.current.elo:.0f}, "
                f"pool={len(self.opponent_pool)} checkpoints"
            )
        except Exception as e:
            logger.warning(f"[Elo] Impossible de charger l'état : {e}")
