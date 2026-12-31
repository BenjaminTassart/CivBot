"""Gestion de la capitale. Le simulateur et Civ VI partagent actions et observations."""
import json
import gymnasium as gym
import numpy as np
from gymnasium import spaces
from bridge.protocol import decode_game_state
from env.reward import RewardCalculator
from env import economic_score

# Indices persistants, indépendants des DLC et de l'ordre des tables GameInfo.
ITEMS = ("PASS", "BUILDING_GRANARY", "BUILDING_MONUMENT", "BUILDING_WATER_MILL",
         "BUILDING_LIBRARY", "BUILDING_ANCIENT_WALLS", "UNIT_SCOUT",
         "UNIT_SLINGER", "UNIT_WARRIOR", "BUILDING_MARKET", "BUILDING_WORKSHOP")
YIELDS = ("food", "production", "culture", "science", "gold")
EMPIRE_ITEMS = ITEMS + (
    "UNIT_SETTLER", "UNIT_BUILDER", "UNIT_TRADER", "DISTRICT_CAMPUS",
    "DISTRICT_COMMERCIAL_HUB", "DISTRICT_INDUSTRIAL_ZONE", "DISTRICT_THEATER",
    "DISTRICT_HARBOR", "BUILDING_LIGHTHOUSE", "BUILDING_AMPHITHEATER",
    "BUILDING_UNIVERSITY")


class Civ6Env(gym.Env):
    def __init__(self, driver=None, *, empire=False):
        super().__init__()
        self.items = EMPIRE_ITEMS if empire else ITEMS
        if driver is None:
            from bridge.live import LiveGame
            driver = LiveGame(self.items)
        self.driver = driver
        self.economic_score=False
        self.action_space = spaces.Discrete(len(self.items))
        size = 10 + len(self.items) + (7 if empire else 0)
        self.observation_space = spaces.Box(-1, 1, (size,), np.float32)
        self.reward_calc = RewardCalculator()

    def _observe(self, raw):
        mask = raw["action_mask"]
        if len(mask) != len(self.items) or not any(mask) or any(x not in (0, 1) for x in mask):
            raise ValueError(f"Masque invalide {mask}")
        self.mask = np.array(mask, dtype=bool)
        self.empire = raw.get("empire")
        self.unlocked = set(raw.get("unlocks", []))
        self.state = decode_game_state(json.dumps(raw))
        city = self.state.cities[0]
        self.phase_c = self.state.civics_unlocked.get("CIVIC_GUILDS", False)
        features = [self.state.turn / 250, city.population / 15, city.food_surplus / 6,
                    self.state.gold_per_turn / 20, float(self.phase_c)]
        features.extend(getattr(city.yields, k) / 15 for k in YIELDS)
        features.extend(mask)
        if self.items == EMPIRE_ITEMS:
            e = self.empire
            features.extend([e["villes"]/10, e["production"]/150, e["science"]/100,
                             e["culture"]/80, e["colons"]/3, e.get("batisseurs",0)/5,
                             float("TECH_CURRENCY" in self.unlocked)])
        return np.clip(np.array(features, dtype=np.float32), -1, 1)

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        obs = self._observe(self.driver.start(self.np_random))
        self.reward_calc.reset()
        self.reward_calc.begin(self.state)
        return obs, {"turn": self.state.turn}

    def action_masks(self):
        return self.mask.copy()

    def step(self, action):
        action = int(action)
        if not self.action_space.contains(action) or not self.mask[action]:
            raise ValueError(f"Action interdite {action}")
        previous = self.state
        empire, unlocked = self.empire, self.unlocked
        raw = self.driver.advance(previous.turn, action)
        if raw["turn"] != previous.turn + 1:
            raise RuntimeError("Tour inattendu, transition ignorée.")
        obs = self._observe(raw)
        reward, info = self.reward_calc.compute_reward(self.state, self.items[action], action)
        # Attendre la fin d'un chantier est obligatoire. Aucune pénalité.
        growth = self.state.cities[0].population - previous.cities[0].population
        reward = 10 * reward + 0.3 * growth
        if empire and self.empire:
            # Ne pas confondre la population dépensée pour un colon et la famine.
            if growth < 0 and self.empire["colons"] > empire["colons"]:
                reward -= 0.3 * growth
            reward += 2 * (self.empire["villes"] - empire["villes"])
            gains = self.unlocked - unlocked
            bonus = {"CIVIC_EARLY_EMPIRE":1.5, "CIVIC_POLITICAL_PHILOSOPHY":1.5,
                     "TECH_CURRENCY":2, "CIVIC_GUILDS":1.5, "TECH_APPRENTICESHIP":1.5,
                     "TECH_ENGINEERING":1.5, "TECH_INDUSTRIALIZATION":3}
            reward += sum(bonus.get(key, 0) for key in gains)
            if "CIVIC_FEUDALISM" in gains and self.state.turn < 45:
                reward += 5 if self.state.turn < 35 else 3
        reward = float(np.clip(reward, -5, 5))
        if self.economic_score and empire and self.empire:
            before=economic_score.output(empire,previous.cities[0],previous.gold_per_turn)
            after=economic_score.output(self.empire,self.state.cities[0],self.state.gold_per_turn)
            reward=economic_score.reward(before,after,self.state.gold_per_turn,self.state.cities[0].food_surplus)
            info["objective"]="economy_v1"
        info["action"] = getattr(self.driver, "last_order", None) or self.items[action]
        info["decisions"] = getattr(self.driver, "decisions", [])
        if getattr(self.driver, "journal", None):
            self.driver.note(f"Récompense du tour {previous.turn} : {reward:+.3f}")
        info.update(turn=self.state.turn, reward=reward)
        return obs, reward, False, raw.get("finished", False), info

    def close(self):
        self.driver.close()


class Simulation:
    """Petite économie déterministe après tirage des conditions initiales."""
    effects = {1: (2,0,0,0,0), 2: (0,0,2,0,0), 3: (1,1,0,0,0),
               4: (0,0,0,2,0), 5: (0,0,0,0,0), 9: (0,0,0,0,3),
               10: (0,2,0,0,0)}
    costs = (0, 14, 12, 16, 16, 17, 7, 9, 10, 18, 19)

    def start(self, rng):
        self.turn, self.pop, self.stock, self.remaining = 1, 1, 0, 0
        self.built = {ITEMS.index("UNIT_WARRIOR")}
        self.base = np.array([rng.integers(3, 6), rng.integers(2, 5), 1, 1, 2], float)
        return self.snapshot()

    def snapshot(self):
        self.values = self.base + [self.pop-1, (self.pop-1)*0.6, 0, self.pop*0.5, 0]
        self.surplus = self.values[0] - 2*self.pop
        unlock = [0, 5, 1, 10, 16, 5, 1, 1, 1, 24, 30]
        mask = [int(i not in self.built and self.turn >= unlock[i] and not self.remaining)
                for i in range(len(ITEMS))]
        mask[0] = int(bool(self.remaining))
        return dict(turn=self.turn, action_mask=mask, n_actions=len(mask),
                    finished=self.turn > 48, gold_per_turn=self.values[4],
                    civics_unlocked={"CIVIC_FEUDALISM": self.turn >= 22,
                                     "CIVIC_GUILDS": self.turn >= 32},
                    cities=[dict(population=self.pop, food_surplus=self.surplus,
                                 yields=dict(zip(YIELDS, self.values)))])

    def advance(self, turn, action):
        if action:
            self.item, self.remaining = action, self.costs[action]
        self.remaining = max(0, self.remaining - self.values[1])
        self.stock += self.surplus
        if self.stock >= 10 + self.pop*3:
            self.stock -= 10 + self.pop*3
            self.pop += 1
        if not self.remaining and self.item in self.effects:
            self.built.add(self.item)
            self.base += self.effects[self.item]
        self.turn += 1
        return self.snapshot()

    def close(self):
        pass

