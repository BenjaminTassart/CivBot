"""
cnn_policy.py — Politique CNN personnalisée pour Stable-Baselines3

Architecture :
    - Feature extractor : CNN sur la grille hexagonale (offset) + MLP sur scalaires
    - Fusion des features via concaténation
    - Têtes Actor-Critic standard de PPO
    - Action Masking intégré via sb3-contrib MaskablePPO

Compatible avec : stable-baselines3 >= 2.0, sb3-contrib >= 2.0
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
import numpy as np
from typing import Callable, Dict, List, Optional, Tuple, Type, Union

from stable_baselines3.common.policies import ActorCriticPolicy
from stable_baselines3.common.torch_layers import BaseFeaturesExtractor
from stable_baselines3.common.type_aliases import PyTorchObs
import gymnasium as gym

from training.config import CNN_CONFIG, N_TILE_CHANNELS, GRID_H, GRID_W, N_SCALAR_FEATURES


# ============================================================
# Extracteur CNN pour la grille hexagonale
# ============================================================

class HexGridCNN(nn.Module):
    """
    CNN qui traite la grille hexagonale en offset encoding.
    
    Input  : (batch, N_CHANNELS, GRID_H, GRID_W)
    Output : vecteur de features aplati
    """

    def __init__(
        self,
        in_channels: int = N_TILE_CHANNELS,
        conv_filters: list = None,
        kernel_sizes: list = None,
        dropout: float = 0.1,
    ):
        super().__init__()
        
        conv_filters = conv_filters or CNN_CONFIG["conv_filters"]   # [32, 64, 64]
        kernel_sizes = kernel_sizes or CNN_CONFIG["kernel_sizes"]   # [3, 3, 3]
        dropout = dropout or CNN_CONFIG["dropout"]

        layers = []
        prev_channels = in_channels
        
        for filters, ks in zip(conv_filters, kernel_sizes):
            layers.extend([
                nn.Conv2d(prev_channels, filters, kernel_size=ks, padding=ks // 2),
                nn.BatchNorm2d(filters),
                nn.ReLU(inplace=True),
                nn.Dropout2d(p=dropout),
            ])
            prev_channels = filters
        
        # Global Average Pooling pour être invariant à la taille
        layers.append(nn.AdaptiveAvgPool2d((3, 3)))
        
        self.conv = nn.Sequential(*layers)
        self.output_dim = prev_channels * 3 * 3

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.conv(x)
        return x.flatten(start_dim=1)


# ============================================================
# Extracteur de features scalaires (MLP)
# ============================================================

class ScalarMLP(nn.Module):
    """
    MLP simple pour traiter les features scalaires globales.
    
    Input  : (batch, N_SCALAR_FEATURES)
    Output : vecteur de features
    """

    def __init__(
        self,
        input_dim: int = N_SCALAR_FEATURES,
        hidden_dim: int = 64,
        output_dim: int = 64,
        dropout: float = 0.1,
    ):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.ReLU(inplace=True),
            nn.Dropout(p=dropout),
            nn.Linear(hidden_dim, output_dim),
            nn.ReLU(inplace=True),
        )
        self.output_dim = output_dim

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


# ============================================================
# Feature Extractor combiné (compatible SB3)
# ============================================================

class Civ6FeaturesExtractor(BaseFeaturesExtractor):
    """
    Extracteur de features SB3 qui combine :
        1. CNN sur la grille hexagonale
        2. MLP sur les features scalaires
    
    Le masque d'actions est ignoré ici (géré par MaskablePPO au niveau supérieur).
    
    Output : vecteur concatené de taille (cnn_out_dim + scalar_out_dim)
    """

    def __init__(self, observation_space: gym.spaces.Dict):
        # Calculer la taille de sortie totale
        cnn_model = HexGridCNN()
        scalar_model = ScalarMLP()
        total_features = cnn_model.output_dim + scalar_model.output_dim
        
        super().__init__(observation_space, features_dim=total_features)
        
        self.cnn = cnn_model
        self.scalar_mlp = scalar_model

    def forward(self, observations: dict) -> torch.Tensor:
        grid = observations["grid"]        # (batch, C, H, W)
        scalars = observations["scalars"]  # (batch, N_SCALAR)
        
        cnn_features    = self.cnn(grid)
        scalar_features = self.scalar_mlp(scalars)
        
        return torch.cat([cnn_features, scalar_features], dim=1)


# ============================================================
# Policy complète (Actor-Critic avec Action Masking)
# ============================================================

class Civ6MaskedPolicy(ActorCriticPolicy):
    """
    Politique Actor-Critic avec :
    - Feature extractor combiné (CNN + MLP)
    - Têtes FC pour actor et critic
    - Action masking intégré
    
    À utiliser avec sb3_contrib.MaskablePPO.
    """

    def __init__(
        self,
        observation_space: gym.spaces.Dict,
        action_space: gym.spaces.Discrete,
        lr_schedule: Callable[[float], float],
        *args,
        **kwargs,
    ):
        kwargs["features_extractor_class"] = Civ6FeaturesExtractor
        kwargs["features_extractor_kwargs"] = {}
        
        # Têtes FC après l'extracteur
        fc_hidden = CNN_CONFIG["fc_hidden"]  # [512, 256]
        kwargs["net_arch"] = dict(
            pi=fc_hidden,   # Tête actor
            vf=fc_hidden,   # Tête critic
        )

        super().__init__(
            observation_space,
            action_space,
            lr_schedule,
            *args,
            **kwargs,
        )


# ============================================================
# Utilitaires de debug
# ============================================================

def count_parameters(model: nn.Module) -> int:
    """Compte le nombre de paramètres entraînables."""
    return sum(p.numel() for p in model.parameters() if p.requires_grad)


def print_model_summary(extractor: Civ6FeaturesExtractor):
    """Affiche un résumé de l'architecture."""
    print("\n" + "="*60)
    print("Civ6 Feature Extractor")
    print("="*60)
    print(f"CNN output dim   : {extractor.cnn.output_dim}")
    print(f"Scalar MLP output: {extractor.scalar_mlp.output_dim}")
    print(f"Total features   : {extractor.features_dim}")
    print(f"CNN params       : {count_parameters(extractor.cnn):,}")
    print(f"MLP params       : {count_parameters(extractor.scalar_mlp):,}")
    print(f"Total params     : {count_parameters(extractor):,}")
    print("="*60 + "\n")


# ============================================================
# Test standalone
# ============================================================

if __name__ == "__main__":
    import torch
    
    # Simuler une observation
    batch_size = 4
    dummy_obs = {
        "grid":    torch.rand(batch_size, N_TILE_CHANNELS, GRID_H, GRID_W),
        "scalars": torch.rand(batch_size, N_SCALAR_FEATURES),
    }
    
    # Tester le CNN seul
    cnn = HexGridCNN()
    cnn_out = cnn(dummy_obs["grid"])
    print(f"CNN output shape   : {cnn_out.shape}   (expected: ({batch_size}, {cnn.output_dim}))")
    
    # Tester le MLP scalaire
    mlp = ScalarMLP()
    mlp_out = mlp(dummy_obs["scalars"])
    print(f"Scalar MLP shape   : {mlp_out.shape}  (expected: ({batch_size}, {mlp.output_dim}))")
    
    # Tester l'extracteur combiné
    from gymnasium import spaces
    obs_space = spaces.Dict({
        "grid":        spaces.Box(0, 1, (N_TILE_CHANNELS, GRID_H, GRID_W), np.float32),
        "scalars":     spaces.Box(-1, 1, (N_SCALAR_FEATURES,), np.float32),
        "action_mask": spaces.MultiBinary(112),
    })
    
    extractor = Civ6FeaturesExtractor(obs_space)
    features = extractor(dummy_obs)
    print(f"Extractor output   : {features.shape}  (expected: ({batch_size}, {extractor.features_dim}))")
    
    print_model_summary(extractor)
    print("✅ Architecture CNN OK")
