"""
reward.py — Système de reward shaping par phases (A/B/C)

Le cœur du bot : décide combien l'agent est récompensé/pénalisé à chaque tour.

Architecture :
    - Phase A : Expansion initiale (jusqu'à CIVIC_FEUDALISM)
    - Phase B : Transition (interpolation progressive)
    - Phase C : Industrialisation (dogmes avancés débloqués)

Décision technique : on récompense les DÉRIVÉES (ΔX/tour) pas les valeurs absolues.
Les triggers de phase sont des événements réels (civic unlocks), pas des numéros de tour.
"""

from dataclasses import dataclass
from enum import Enum, auto
from typing import Optional
import math

from bridge.protocol import GameState, CityYields
from training.config import (
    REWARD_WEIGHTS,
    PHASE_B_TRIGGER_CIVIC,
    PHASE_C_TRIGGER_CIVIC,
)


# ============================================================
# Phases de récompense
# ============================================================

class RewardPhase(Enum):
    PHASE_A = auto()    # Expansion : focus nourriture + culture
    PHASE_B = auto()    # Transition : interpolation des poids
    PHASE_C = auto()    # Industrialisation : focus production + science


# ============================================================
# Tracker d'état inter-tours
# ============================================================

@dataclass
class TurnSnapshot:
    """Snapshot des rendements au tour T pour calculer les ΔX au tour T+1."""
    turn: int
    food: float = 0.0
    production: float = 0.0
    science: float = 0.0
    culture: float = 0.0
    gold: float = 0.0
    faith: float = 0.0
    population: int = 0
    phase: RewardPhase = RewardPhase.PHASE_A


# ============================================================
# Calculateur de récompense
# ============================================================

class RewardCalculator:
    """
    Calcule la récompense à chaque tour en fonction de :
    - L'état du jeu actuel (GameState)
    - L'état du tour précédent (TurnSnapshot)
    - La phase de récompense courante (A/B/C)
    - L'action choisie (pour pénaliser le PASS excessif)
    """

    def __init__(self):
        self.phase = RewardPhase.PHASE_A
        self.prev_snapshot: Optional[TurnSnapshot] = None
        self.phase_b_progress: float = 0.0    # 0.0 → 1.0 pour la transition B
        self.phase_b_duration: int = 20        # Durée de transition en tours
        self.turn_count: int = 0

    def reset(self):
        """Appelé en début de partie."""
        self.phase = RewardPhase.PHASE_A
        self.prev_snapshot = None
        self.phase_b_progress = 0.0
        self.turn_count = 0

    def begin(self, state):
        self._update_phase(state)
        self._update_snapshot(state)

    def compute_reward(
        self,
        state: GameState,
        action_type: str,
        action_id: int,
    ) -> tuple[float, dict]:
        """
        Calcule la récompense scalaire et un dictionnaire de métriques pour TensorBoard.
        
        Returns:
            (reward, info_dict)
        """
        self.turn_count += 1
        info = {}

        # --- 1. Mise à jour de la phase ---
        self._update_phase(state)
        info["phase"] = self.phase.name

        # --- 2. Calcul des ΔX ---
        deltas = self._compute_deltas(state)
        info.update(deltas)

        # --- 3. Calcul de la récompense selon la phase ---
        weights = self._get_current_weights()
        reward = 0.0

        reward += weights.get("delta_food",       0.0) * deltas.get("delta_food",       0.0)
        reward += weights.get("delta_culture",    0.0) * deltas.get("delta_culture",    0.0)
        reward += weights.get("delta_production", 0.0) * deltas.get("delta_production", 0.0)
        reward += weights.get("delta_science",    0.0) * deltas.get("delta_science",    0.0)
        reward += weights.get("delta_gold",       0.0) * deltas.get("delta_gold",       0.0)

        # --- 4. Pénalité famine ---
        famine_penalty = self._compute_famine_penalty(state)
        reward += weights.get("famine_penalty", -0.5) * famine_penalty
        info["famine_penalty"] = famine_penalty

        # --- 7. Clipping de la récompense ---
        reward = max(-5.0, min(5.0, reward))
        info["reward"] = reward

        # --- 8. Mettre à jour le snapshot ---
        self._update_snapshot(state)

        return reward, info

    # ----------------------------------------------------------
    # Mise à jour de la phase
    # ----------------------------------------------------------

    def _update_phase(self, state: GameState):
        """
        Détecte les triggers de phase dans civics_unlocked.
        Transition event-driven, jamais basée sur le numéro de tour.
        """
        civics = state.civics_unlocked

        if civics.get(PHASE_C_TRIGGER_CIVIC):
            self.phase = RewardPhase.PHASE_C
        elif civics.get(PHASE_B_TRIGGER_CIVIC):
            if self.phase == RewardPhase.PHASE_B:
                self.phase_b_progress = min(1., self.phase_b_progress + 1/self.phase_b_duration)
            self.phase = RewardPhase.PHASE_B

    def _get_current_weights(self) -> dict:
        """Retourne les poids interpolés selon la phase courante."""
        if self.phase == RewardPhase.PHASE_A:
            return REWARD_WEIGHTS["phase_A"]

        elif self.phase == RewardPhase.PHASE_B:
            # Interpolation linéaire entre A et C
            t = self.phase_b_progress
            w_a = REWARD_WEIGHTS["phase_A"]
            w_c = REWARD_WEIGHTS["phase_C"]
            return {
                k: (1 - t) * w_a.get(k, 0.0) + t * w_c.get(k, 0.0)
                for k in set(list(w_a.keys()) + list(w_c.keys()))
            }

        else:  # PHASE_C
            return REWARD_WEIGHTS["phase_C"]

    # ----------------------------------------------------------
    # Calcul des ΔX
    # ----------------------------------------------------------

    def _compute_deltas(self, state: GameState) -> dict:
        """
        Calcule les variations de rendement par rapport au tour précédent.
        Normalise par MAX_YIELD pour avoir des valeurs dans [-1, 1].
        """
        from training.config import MAX_YIELD

        if not state.cities:
            return {k: 0.0 for k in ["delta_food", "delta_production", "delta_science",
                                       "delta_culture", "delta_gold", "delta_faith"]}

        # Focus sur la ville principale (capitale)
        city = state.cities[0]
        curr = city.yields

        if self.prev_snapshot is None:
            # Premier tour : pas de delta disponible
            return {
                "delta_food":       0.0,
                "delta_production": 0.0,
                "delta_science":    0.0,
                "delta_culture":    0.0,
                "delta_gold":       0.0,
                "delta_faith":      0.0,
            }

        prev = self.prev_snapshot
        return {
            "delta_food":       (curr.food       - prev.food)       / MAX_YIELD,
            "delta_production": (curr.production - prev.production) / MAX_YIELD,
            "delta_science":    (curr.science    - prev.science)    / MAX_YIELD,
            "delta_culture":    (curr.culture    - prev.culture)    / MAX_YIELD,
            "delta_gold":       (curr.gold       - prev.gold)       / MAX_YIELD,
            "delta_faith":      (curr.faith      - prev.faith)      / MAX_YIELD,
        }

    def _compute_famine_penalty(self, state: GameState) -> float:
        """
        Retourne 1.0 si la ville principale est en famine (food_surplus < 0), 0.0 sinon.
        Inclut une pénalité proportionnelle à la sévérité de la famine.
        """
        if not state.cities:
            return 0.0
        city = state.cities[0]
        if city.food_surplus < 0:
            # Normalise la sévérité (max pénalité à -10 nourriture)
            severity = min(1.0, abs(city.food_surplus) / 10.0)
            return severity
        return 0.0

    def _update_snapshot(self, state: GameState):
        """Sauvegarde les rendements actuels pour le calcul des deltas au prochain tour."""
        if not state.cities:
            return
        city = state.cities[0]
        self.prev_snapshot = TurnSnapshot(
            turn=state.turn,
            food=city.yields.food,
            production=city.yields.production,
            science=city.yields.science,
            culture=city.yields.culture,
            gold=city.yields.gold,
            faith=city.yields.faith,
            population=city.population,
            phase=self.phase,
        )
