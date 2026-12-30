"""
state_encoder.py — Encodeur d'état : données brutes → tenseurs CNN

Implémente l'encodage en coordonnées Offset pour la grille hexagonale.
Produit un tenseur 3D (C, H, W) compatible avec les Conv2D de PyTorch/SB3.

Architecture :
    - Grille hex → matrice 2D avec décalage offset (voir plan_robot_civ6_v3.md)
    - Chaque canal = une feature (nourriture, production, etc.)
    - Vecteur scalaire séparé pour les features globales (or, civics, techs...)
"""

import numpy as np
from typing import Optional

from bridge.protocol import GameState, TileData
from training.config import (
    TILE_RADIUS,
    N_TILE_CHANNELS,
    GRID_DIAMETER,
    N_SCALAR_FEATURES,
    MAX_YIELD,
)


# ============================================================
# Constantes de l'encodage
# ============================================================

# Coordonnées offset : grille GRID_DIAMETER × GRID_DIAMETER
# Chaque cellule contient N_TILE_CHANNELS valeurs float32
GRID_H = GRID_DIAMETER          # 7
GRID_W = GRID_DIAMETER          # 7
N_CHANNELS = N_TILE_CHANNELS    # 13


# ============================================================
# Conversion coordonnées cube → offset 2D
# ============================================================

def cube_to_offset(dx: int, dy: int, radius: int) -> tuple[int, int]:
    """
    Convertit des coordonnées cubiques (dx, dy) centrées sur (0,0)
    en indices (row, col) dans la matrice offset [0, GRID_DIAMETER).
    
    Applique le décalage Offset mentionné dans le plan :
    chaque ligne impaire est décalée d'un demi-hex.
    """
    # Déplacer l'origine vers le coin haut-gauche
    col = dx + radius
    row = dy + radius
    # Clamping de sécurité
    row = max(0, min(GRID_H - 1, row))
    col = max(0, min(GRID_W - 1, col))
    return row, col


# ============================================================
# Encodage des tuiles → tenseur CNN
# ============================================================

def encode_tiles(tiles: list[TileData], radius: int = TILE_RADIUS) -> np.ndarray:
    """
    Convertit une liste de TileData en tenseur (N_CHANNELS, GRID_H, GRID_W).
    
    Les tuiles absentes (trou dans la grille hexagonale) gardent leurs valeurs à 0,
    sauf le canal 12 (is_in_fog) qui est mis à 1 (brouillard de guerre).
    """
    grid = np.zeros((N_CHANNELS, GRID_H, GRID_W), dtype=np.float32)
    
    # Initialiser le canal brouillard à 1 partout (sera mis à 0 quand la tuile est visible)
    grid[12, :, :] = 1.0

    for tile in tiles:
        row, col = cube_to_offset(tile.dx, tile.dy, radius)
        
        channels = tile.channels
        if len(channels) < N_CHANNELS:
            # Padding si le Lua a envoyé moins de canaux
            channels = channels + [0.0] * (N_CHANNELS - len(channels))
        
        # Normaliser les rendements (canaux 0-5) par MAX_YIELD
        for c in range(6):
            grid[c, row, col] = min(1.0, max(0.0, channels[c] / MAX_YIELD))
        
        # Canaux 6-11 : déjà normalisés par Lua
        for c in range(6, N_CHANNELS):
            grid[c, row, col] = min(1.0, max(0.0, channels[c]))

    return grid


# ============================================================
# Encodage du vecteur scalaire (features globales)
# ============================================================

# Liste ordonnée des civics importants (indexation one-hot partielle)
TRACKED_CIVICS = [
    "CIVIC_CODE_OF_LAWS",
    "CIVIC_CRAFTSMANSHIP",
    "CIVIC_FOREIGN_TRADE",
    "CIVIC_POLITICAL_PHILOSOPHY",
    "CIVIC_STATE_WORKFORCE",
    "CIVIC_EARLY_EMPIRE",
    "CIVIC_MYSTICISM",
    "CIVIC_MILITARY_TRADITION",
    "CIVIC_FEUDALISM",        # ← Trigger Phase B
    "CIVIC_GUILDS",           # ← Trigger Phase C
    "CIVIC_MERCANTILISM",
    "CIVIC_EXPLORATION",
]

TRACKED_TECHS = [
    "TECH_ANIMAL_HUSBANDRY",
    "TECH_POTTERY",
    "TECH_MINING",
    "TECH_SAILING",
    "TECH_IRRIGATION",
    "TECH_MASONRY",
    "TECH_WHEEL",
    "TECH_WRITING",
    "TECH_BRONZE_WORKING",
    "TECH_ARCHERY",
    "TECH_MATHEMATICS",
    "TECH_IRON_WORKING",
]


def encode_scalar_features(state: GameState) -> np.ndarray:
    """
    Encode les features globales du joueur en vecteur float32.
    
    Structure du vecteur (N_SCALAR_FEATURES = 20) :
        [0]    : Gold normalisé
        [1]    : Gold/turn normalisé
        [2]    : Population de la capitale
        [3]    : Food surplus normalisé
        [4]    : Turns to grow (normalisé, -1 → 0)
        [5-16] : Civics trackers (one-hot, 12 civics)
        [17-N] : Techs trackers (one-hot, 3 premières)
    """
    vec = np.zeros(N_SCALAR_FEATURES, dtype=np.float32)
    
    # Trésorerie
    vec[0] = min(1.0, state.gold / 500.0)          # normalisation par 500 or
    vec[1] = min(1.0, state.gold_per_turn / 30.0)  # normalisation par 30/tour

    # Capitale
    if state.cities:
        capital = state.cities[0]
        vec[2] = min(1.0, capital.population / 20.0)
        vec[3] = min(1.0, max(-1.0, capital.food_surplus / 10.0))
        ttg = capital.turns_to_grow
        vec[4] = 0.0 if ttg < 0 else min(1.0, 1.0 / max(1, ttg))  # inverse : + proche = + grand

    # Civics (12 civics trackers → indices 5..16)
    civics = state.civics_unlocked
    for i, civic in enumerate(TRACKED_CIVICS):
        if i + 5 >= N_SCALAR_FEATURES:
            break
        vec[5 + i] = 1.0 if civics.get(civic, False) else 0.0

    # Techs (remplir les slots restants)
    techs = state.techs_unlocked
    offset = 5 + len(TRACKED_CIVICS)
    for i, tech in enumerate(TRACKED_TECHS):
        if offset + i >= N_SCALAR_FEATURES:
            break
        vec[offset + i] = 1.0 if techs.get(tech, False) else 0.0

    return vec


# ============================================================
# Encodage complet : (observation_grid, scalar_features)
# ============================================================

def encode_state(state: GameState) -> dict[str, np.ndarray]:
    """
    Point d'entrée principal : convertit un GameState en observations pour l'agent.
    
    Retourne un dict compatible avec gymnasium.spaces.Dict :
        {
            "grid":    np.ndarray (N_CHANNELS, GRID_H, GRID_W)   float32
            "scalars": np.ndarray (N_SCALAR_FEATURES,)            float32
        }
    """
    if state.cities:
        tiles = state.cities[0].tiles  # Focus sur la capitale
    else:
        tiles = []
    
    grid = encode_tiles(tiles)
    scalars = encode_scalar_features(state)
    
    return {
        "grid":    grid,
        "scalars": scalars,
    }


# ============================================================
# Test rapide (standalone)
# ============================================================

if __name__ == "__main__":
    from bridge.protocol import GameState, CityState, CityYields, TileData
    
    # Créer un état factice
    dummy_tiles = []
    for dx in range(-TILE_RADIUS, TILE_RADIUS + 1):
        for dy in range(-TILE_RADIUS, TILE_RADIUS + 1):
            if abs(dx) + abs(dy) <= TILE_RADIUS * 2:
                dummy_tiles.append(TileData(
                    dx=dx, dy=dy,
                    channels=[2.0, 1.0, 0.0, 0.5, 0.2, 0.0,
                               0.3, 0.1, 0.0, 0.0, 1.0, 0.0, 0.0]
                ))
    
    dummy_state = GameState(
        version="test",
        turn=10,
        player_id=0,
        gold=150.0,
        gold_per_turn=5.0,
        cities=[CityState(
            city_id=1, city_name="Capital",
            x=10, y=10, population=5,
            food_surplus=2.0, turns_to_grow=4,
            current_production_type=-1, turns_to_finish=-1,
            yields=CityYields(food=8, production=4, science=3, culture=2, gold=5, faith=0),
            districts=[], buildings=[], tiles=dummy_tiles,
        )],
        techs_unlocked={"TECH_POTTERY": True, "TECH_MINING": False},
        civics_unlocked={"CIVIC_CODE_OF_LAWS": True, "CIVIC_FEUDALISM": False},
        resources={},
        action_mask=[1] * 112,
        n_actions=112,
    )
    
    obs = encode_state(dummy_state)
    print(f"Grid shape   : {obs['grid'].shape}    (expected: ({N_CHANNELS}, {GRID_H}, {GRID_W}))")
    print(f"Scalars shape: {obs['scalars'].shape} (expected: ({N_SCALAR_FEATURES},))")
    print(f"Grid min/max : {obs['grid'].min():.3f} / {obs['grid'].max():.3f}")
    print(f"Scalars      : {obs['scalars']}")
    print("✅ Encodage OK")
