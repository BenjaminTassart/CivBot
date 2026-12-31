"""Courbes descriptives du lot 5, sans lecture des modèles ni sélection."""
import argparse
from pathlib import Path

from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter
import numpy as np

from training.evaluate_secondary import read_csv
from training.train_secondary import LOTS, SEEDS


def plot(root):
    fig = Figure(figsize=(13, 7.6), facecolor="#f5f7fa")
    axes = fig.subplots(2, 1, sharex=True)
    fig.subplots_adjust(left=.085, right=.965, bottom=.12, top=.8, hspace=.36)
    ink = "#182c46"
    fig.text(.085, .93, "CivBot   /   Productions et fondations", size=19, weight="bold", color=ink)
    fig.text(.085, .882, "128 lots de 16 parties par graine    •    60 tours par partie    •    "
             "Valeurs avant la mise à jour du lot", size=11, color="#475b71")
    colors = ("#1554ac", "#c04b0b", "#00816d")
    for seed, color in zip(SEEDS, colors):
        rows = read_csv(root/f"courbe_{seed}.csv")
        x = [int(r["lot"]) for r in rows]
        if x != list(range(1, LOTS+1)):
            raise ValueError(f"Courbe incomplète pour la graine {seed}")
        scores = [float(r["score_moyen"]) for r in rows]
        axes[0].plot(x, scores, color=color, alpha=.26, lw=.9)
        axes[0].plot(x[7:], np.convolve(scores, np.ones(8)/8, mode="valid"), color=color, lw=2)
        axes[1].plot(x, [float(r["norme_rms"]) for r in rows], color=color, label=str(seed), lw=2)
    axes[0].set_title("Score moyen par lot   ·   trait épais sur les 8 derniers lots",
                      loc="left", weight="bold", color=ink, pad=10)
    axes[1].set_title("Norme quadratique moyenne de la correction par option légale",
                      loc="left", weight="bold", color=ink, pad=10)
    axes[1].set_ylim(bottom=0)
    axes[1].set_xlim(1, LOTS)
    axes[1].set_xticks([1, *range(16, LOTS+1, 16)])
    axes[1].set_xlabel("N° du lot", color=ink, labelpad=8)
    fig.legend(loc="upper right", ncol=3, bbox_to_anchor=(.975, .967), frameon=False,
               labelcolor=ink, fontsize=11)
    for ax in axes:
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=6, colors=ink)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{y:g}".replace(".", ",")))
        ax.grid(axis="y", color="#e1e8f0")
        ax.set_axisbelow(True)
    with (root/"courbes.png").open("xb") as file:
        fig.savefig(file, format="png", dpi=145)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    plot(parser.parse_args().root)
