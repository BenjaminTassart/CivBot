"""
protocol.py — Protocole de communication Lua ↔ Python

Gère la sérialisation/désérialisation des messages échangés via TCP.
Le format est du JSON simple délimité par des retours à la ligne (\n).
"""

import json
import struct
from dataclasses import dataclass, field
from typing import Any, Optional


# ============================================================
# Types de messages
# ============================================================

class ActionType:
    PASS            = "PASS"
    BUILD_BUILDING  = "BUILD_BUILDING"
    BUILD_DISTRICT  = "BUILD_DISTRICT"
    ASSIGN_CITIZEN  = "ASSIGN_CITIZEN"
    PURCHASE_TILE   = "PURCHASE_TILE"


# ============================================================
# Structures de données (état du jeu)
# ============================================================

@dataclass
class TileData:
    dx: int
    dy: int
    channels: list[float]   # 13 canaux (voir GameBridge.lua)


@dataclass
class CityYields:
    food: float = 0.0
    production: float = 0.0
    science: float = 0.0
    culture: float = 0.0
    gold: float = 0.0
    faith: float = 0.0


@dataclass
class CityState:
    city_id: int
    city_name: str
    x: int
    y: int
    population: int
    food_surplus: float
    turns_to_grow: int
    current_production_type: int
    turns_to_finish: int
    yields: CityYields
    districts: list[int]
    buildings: list[str]
    tiles: list[TileData]

    # Rendements du tour précédent (calculés par le bridge Python pour ΔX)
    prev_yields: Optional[CityYields] = None


@dataclass
class GameState:
    version: str
    turn: int
    player_id: int
    gold: float
    gold_per_turn: float
    cities: list[CityState]
    techs_unlocked: dict[str, bool]
    civics_unlocked: dict[str, bool]
    resources: dict[str, int]
    action_mask: list[int]
    n_actions: int

    # Clé de dérivée pour le reward shaping (calculé en Python)
    delta_yields: Optional[CityYields] = None


# ============================================================
# Désérialisation : JSON Lua → GameState Python
# ============================================================

def decode_game_state(raw_json: str) -> Optional[GameState]:
    """
    Parse le JSON envoyé par le mod Lua et retourne un GameState structuré.
    Retourne None si le JSON est invalide.
    """
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError as e:
        print(f"[Protocol] Erreur JSON : {e}")
        return None

    player_data = data.get("player_state")
    if player_data is None:
        player_data = data

    # Désérialiser les cités
    cities = []
    for city_raw in player_data.get("cities", []):
        yields_raw = city_raw.get("yields", {})
        city_yields = CityYields(
            food=yields_raw.get("food", 0.0),
            production=yields_raw.get("production", 0.0),
            science=yields_raw.get("science", 0.0),
            culture=yields_raw.get("culture", 0.0),
            gold=yields_raw.get("gold", 0.0),
            faith=yields_raw.get("faith", 0.0),
        )

        tiles = []
        for tile_raw in city_raw.get("tiles", []):
            tiles.append(TileData(
                dx=tile_raw.get("dx", 0),
                dy=tile_raw.get("dy", 0),
                channels=tile_raw.get("channels", [0.0] * 13),
            ))

        city = CityState(
            city_id=city_raw.get("city_id", 0),
            city_name=city_raw.get("city_name", ""),
            x=city_raw.get("x", 0),
            y=city_raw.get("y", 0),
            population=city_raw.get("population", 0),
            food_surplus=city_raw.get("food_surplus", 0.0),
            turns_to_grow=city_raw.get("turns_to_grow", -1),
            current_production_type=city_raw.get("current_production_type", -1),
            turns_to_finish=city_raw.get("turns_to_finish", -1),
            yields=city_yields,
            districts=city_raw.get("districts", []),
            buildings=city_raw.get("buildings", []),
            tiles=tiles,
        )
        cities.append(city)

    return GameState(
        version=data.get("version", "unknown"),
        turn=data.get("turn", 0),
        player_id=player_data.get("player_id", 0),
        gold=player_data.get("gold", 0.0),
        gold_per_turn=player_data.get("gold_per_turn", 0.0),
        cities=cities,
        techs_unlocked=player_data.get("techs_unlocked", {}),
        civics_unlocked=player_data.get("civics_unlocked", {}),
        resources=player_data.get("resources", {}),
        action_mask=data.get("action_mask", [1]),
        n_actions=data.get("n_actions", 1),
    )


# ============================================================
# Sérialisation : action Python → JSON pour Lua
# ============================================================

def encode_action(action_type: str, action_id: int = 0) -> str:
    """
    Encode une action en JSON délimité par \n pour l'envoyer au mod Lua.
    """
    msg = {"type": action_type, "id": action_id}
    return json.dumps(msg)  # Pas de \n ici, le serveur l'ajoute


def encode_pass() -> str:
    return encode_action(ActionType.PASS, 0)


# ============================================================
# Conversion action index → message Lua
# ============================================================

def index_to_action(action_index: int, n_buildings: int, n_districts: int) -> tuple[str, int]:
    """
    Convertit un index de l'espace d'actions discret en (type, id) pour Lua.
    
    Structure de l'espace :
        [0]                      → PASS
        [1 .. n_buildings]       → BUILD_BUILDING (id = index dans GameInfo.Buildings)
        [n_buildings+1 .. n_buildings+n_districts]  → BUILD_DISTRICT
        [n_buildings+n_districts+1 ..]              → ASSIGN_CITIZEN (id = tile index)
    """
    if action_index == 0:
        return ActionType.PASS, 0

    idx = action_index - 1

    if idx < n_buildings:
        return ActionType.BUILD_BUILDING, idx

    idx -= n_buildings
    if idx < n_districts:
        return ActionType.BUILD_DISTRICT, idx

    idx -= n_districts
    return ActionType.ASSIGN_CITIZEN, idx
