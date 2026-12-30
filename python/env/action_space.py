"""
action_space.py — Définition de l'espace d'actions et Action Masking

L'espace d'actions est discret. Sa taille exacte est fournie par Lua au premier tour
(via le champ n_actions dans le JSON). En attendant, on utilise les estimations de config.py.

Structure de l'espace :
    [0]                               → PASS
    [1 .. n_buildings]                → Construire bâtiment i
    [n_buildings+1 .. n_buildings+n_districts] → Construire quartier i
    [n_buildings+n_districts+1 ..]    → Affecter citoyen à tuile i
"""

import numpy as np
import gymnasium as gym
from gymnasium import spaces
from typing import Optional

from training.config import (
    ESTIMATED_N_ACTIONS,
    ESTIMATED_N_BUILDINGS,
    ESTIMATED_N_DISTRICTS,
    ESTIMATED_N_TILES,
)


# ============================================================
# Gestionnaire de l'espace d'actions
# ============================================================

class Civ6ActionSpace:
    """
    Gère l'espace d'actions et implémente l'action masking.
    
    L'espace est initialisé avec des estimations, puis ajusté dynamiquement
    quand Lua envoie le premier message avec n_actions exact.
    """

    def __init__(
        self,
        n_buildings: int = ESTIMATED_N_BUILDINGS,
        n_districts: int = ESTIMATED_N_DISTRICTS,
        n_tiles: int = ESTIMATED_N_TILES,
    ):
        self.n_buildings = n_buildings
        self.n_districts = n_districts
        self.n_tiles = n_tiles
        
        # +1 pour PASS
        self.n_actions = 1 + n_buildings + n_districts + n_tiles
        
        # Gymnasium DiscreteSpace
        self.gym_space = spaces.Discrete(self.n_actions)
        
        # Masque courant (par défaut : toutes actions légales)
        self._current_mask = np.ones(self.n_actions, dtype=np.int8)
        # PASS toujours légal
        self._current_mask[0] = 1

    def update_from_lua(self, n_actions: int, mask: list[int]):
        """
        Met à jour l'espace d'actions avec les données reçues de Lua.
        Appelé au premier tour pour caler l'espace réel.
        """
        if n_actions != self.n_actions:
            print(f"[ActionSpace] Mise à jour : {self.n_actions} → {n_actions} actions")
            self.n_actions = n_actions
            self.gym_space = spaces.Discrete(n_actions)
        
        self.set_mask(mask)

    def set_mask(self, mask: list[int]):
        """Met à jour le masque d'actions (binaire, taille n_actions)."""
        arr = np.array(mask, dtype=np.int8)
        
        if len(arr) < self.n_actions:
            # Padding avec des 0 si le masque est plus court
            padded = np.zeros(self.n_actions, dtype=np.int8)
            padded[:len(arr)] = arr
            arr = padded
        elif len(arr) > self.n_actions:
            arr = arr[:self.n_actions]
        
        # PASS est TOUJOURS légal
        arr[0] = 1
        self._current_mask = arr

    def get_mask(self) -> np.ndarray:
        """Retourne le masque d'actions actuel."""
        return self._current_mask.copy()

    def get_legal_actions(self) -> list[int]:
        """Retourne la liste des indices d'actions légales."""
        return np.where(self._current_mask == 1)[0].tolist()

    def sample_legal(self) -> int:
        """Tire une action légale aléatoirement (pour exploration/tests)."""
        legal = self.get_legal_actions()
        return int(np.random.choice(legal))

    def decode_action(self, action_index: int) -> tuple[str, int]:
        """
        Convertit un index en (action_type, action_id).
        Utilisé pour construire le message envoyé à Lua.
        """
        from bridge.protocol import ActionType, index_to_action
        return index_to_action(action_index, self.n_buildings, self.n_districts)

    def is_legal(self, action_index: int) -> bool:
        """Vérifie si une action est légale avec le masque actuel."""
        if action_index < 0 or action_index >= self.n_actions:
            return False
        return bool(self._current_mask[action_index])

    def apply_mask_to_logits(self, logits: np.ndarray) -> np.ndarray:
        """
        Applique le masque sur les logits en mettant -inf sur les actions illégales.
        Utilisé pour l'action masking au niveau du réseau de neurones.
        """
        masked = logits.copy().astype(np.float32)
        masked[self._current_mask == 0] = -1e8  # Équivalent -inf après softmax
        return masked

    def __repr__(self):
        n_legal = int(self._current_mask.sum())
        return (
            f"Civ6ActionSpace("
            f"n_actions={self.n_actions}, "
            f"n_legal={n_legal}, "
            f"buildings={self.n_buildings}, "
            f"districts={self.n_districts}, "
            f"tiles={self.n_tiles})"
        )
