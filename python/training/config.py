"""
config.py — Hyperparamètres centralisés

Toutes les valeurs importantes en un seul endroit.
"""

from dataclasses import dataclass, field


# ============================================================
# Communication Lua ↔ Python
# ============================================================

HOST = "127.0.0.1"
PORT = 54321
BUFFER_SIZE = 1024 * 512   # 512 KB max par message (état complet du jeu)
CONNECTION_TIMEOUT = 30.0  # secondes


# ============================================================
# Représentation de l'état
# ============================================================

TILE_RADIUS = 3             # Doit correspondre à GameBridge.lua
N_TILE_CHANNELS = 13        # Nombre de canaux par tuile (voir GameBridge.lua)

# Taille de la grille en offset (couvre le rayon TILE_RADIUS)
# Diamètre = 2*TILE_RADIUS + 1 = 7 → grille 7x7 mais hexagonale, ~37 hexes valides
GRID_DIAMETER = 2 * TILE_RADIUS + 1   # 7
GRID_H = GRID_DIAMETER                 # Hauteur de la grille CNN (7)
GRID_W = GRID_DIAMETER                 # Largeur de la grille CNN (7)

# Taille du vecteur d'état scalaire (features globales du joueur)
N_SCALAR_FEATURES = 20

# Bornes de normalisation pour les rendements (clipping + normalisation)
MAX_YIELD = 50.0


# ============================================================
# Espace d'actions (doit correspondre à action_space.py)
# ============================================================

# Ces valeurs sont des estimations — elles sont recalculées dynamiquement
# au premier échange avec Lua qui fournit n_actions exact.
ESTIMATED_N_BUILDINGS = 50
ESTIMATED_N_DISTRICTS = 12
ESTIMATED_N_TILES = GRID_DIAMETER * GRID_DIAMETER  # 49 (hexes + padding)
ESTIMATED_N_ACTIONS = 1 + ESTIMATED_N_BUILDINGS + ESTIMATED_N_DISTRICTS + ESTIMATED_N_TILES


# ============================================================
# Reward Shaping — Phases A/B/C
# ============================================================

# Triggers : civics qui déclenchent les transitions de phase
PHASE_B_TRIGGER_CIVIC = "CIVIC_FEUDALISM"     # Féodalité → transition vers production
PHASE_C_TRIGGER_CIVIC = "CIVIC_GUILDS"        # Guildes → industrialisation complète

# Poids des récompenses par phase
# Format : {yield_name: weight}
REWARD_WEIGHTS = {
    "phase_A": {
        "delta_food":       1.0,
        "delta_culture":    0.8,
        "delta_production": 0.1,
        "delta_science":    0.2,
        "delta_gold":       0.1,
        "famine_penalty":  -0.5,
    },
    "phase_B": {
        # Transition progressive : interpolée dynamiquement
        "delta_food":       0.4,
        "delta_culture":    0.3,
        "delta_production": 0.6,
        "delta_science":    0.5,
        "delta_gold":       0.2,
        "famine_penalty":  -0.3,
    },
    "phase_C": {
        "delta_food":       0.1,
        "delta_culture":    0.1,
        "delta_production": 1.0,
        "delta_science":    1.0,
        "delta_gold":       0.3,
        "famine_penalty":  -0.2,
    },
}

# Récompense de survie (bonus par tour joué sans famine)
SURVIVAL_REWARD = 0.01

# Pénalité pour inaction répétée (PASS trop souvent)
PASS_PENALTY = -0.005


# ============================================================
# PPO — Hyperparamètres Stable-Baselines3
# ============================================================

PPO_CONFIG = {
    "learning_rate":        3e-4,
    "n_steps":              2048,
    "batch_size":           64,
    "n_epochs":             10,
    "gamma":                0.99,
    "gae_lambda":           0.95,
    "clip_range":           0.2,
    "ent_coef":             0.01,    # Encourage l'exploration
    "vf_coef":              0.5,
    "max_grad_norm":        0.5,
    "verbose":              1,
    "tensorboard_log":      "./logs/tensorboard/",
}

TOTAL_TIMESTEPS = 10_000_000    # 10M steps pour un premier entraînement sérieux
SAVE_EVERY_STEPS = 100_000      # Sauvegarder un checkpoint toutes les 100K steps
CHECKPOINT_DIR = "./checkpoints/"
LOG_DIR = "./logs/"


# ============================================================
# Architecture CNN
# ============================================================

CNN_CONFIG = {
    "in_channels":      N_TILE_CHANNELS,   # 13 canaux par tuile
    "conv_filters":     [32, 64, 64],      # Filtres par couche conv
    "kernel_sizes":     [3, 3, 3],
    "fc_hidden":        [512, 256],        # Couches FC après flatten
    "dropout":          0.1,
}


# ============================================================
# Self-play & Elo
# ============================================================

ELO_INITIAL = 1000
ELO_K_FACTOR = 32
SELF_PLAY_OPPONENT_POOL = 5     # Nombre de checkpoints conservés pour self-play
SELF_PLAY_EVAL_GAMES = 10       # Parties d'évaluation pour mettre à jour l'Elo


# ============================================================
# Curriculum Learning
# ============================================================

CURRICULUM_STAGES = [
    {
        "name": "Démarrage isolé",
        "description": "1 cité, carte petite (Duel), ressources abondantes, aucun adversaire",
        "map_size": "Duel",
        "difficulty": 0,          # Settler
        "n_cities_max": 1,
        "target_elo": 1100,
    },
    {
        "name": "Expansion limitée",
        "description": "2-3 cités, carte standard, ressources normales",
        "map_size": "Small",
        "difficulty": 2,          # Prince
        "n_cities_max": 3,
        "target_elo": 1250,
    },
    {
        "name": "Jeu complet",
        "description": "Cités multiples, adversaires IA, terrain varié",
        "map_size": "Standard",
        "difficulty": 4,          # Emperor
        "n_cities_max": 10,
        "target_elo": 1400,
    },
]
