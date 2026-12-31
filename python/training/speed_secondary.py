"""Débit sur les cartes de réglage, avec deux processus mesurés à tour de rôle."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import median
import sys
import time

import torch

from training.benchmark import export
from training.evaluate_secondary import TUNING, frozen, load_network
from training.secondary import Choice
from training.train_secondary import BATCH, SEEDS, capital, rollout, vector


def peak_mib():
    """Pic de mémoire résidente du processus, y compris chargement et échauffement."""
    if sys.platform == "win32":
        import ctypes as ct
        from ctypes import wintypes as wt

        class Counters(ct.Structure):
            _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD),
                        ("PeakWorkingSetSize", ct.c_size_t), ("other", ct.c_size_t*7)]

        values = Counters()
        current = ct.windll.kernel32.GetCurrentProcess
        current.restype = wt.HANDLE
        read = ct.windll.psapi.GetProcessMemoryInfo
        read.argtypes = [wt.HANDLE, ct.POINTER(Counters), wt.DWORD]
        if not read(current(), ct.byref(values), ct.sizeof(values)):
            raise ct.WinError()
        return values.PeakWorkingSetSize / 2**20
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (2**20 if sys.platform == "darwin" else 1024)


@torch.inference_mode()
def run(root, seed, scale, expected, warmup=False):
    ppo = capital()
    model = load_network(root, seed) if scale is not None else None
    choices = [Choice("v1", model, scale) if model is not None else None for _ in range(BATCH)]
    seeds = TUNING[:BATCH] if warmup else TUNING
    torch.manual_seed(seeds.start)
    env = vector(ppo, seeds, choices)
    try:
        start = time.perf_counter()
        obs = env.reset()
        for i in range(0, len(seeds), BATCH):
            obs, worlds, _ = rollout(ppo, env, obs)
            if worlds != expected[i:i+BATCH]:
                raise RuntimeError("Cartes de chronométrage différentes du réglage")
        elapsed = time.perf_counter() - start
    finally:
        env.close()
    return dict(methode="v1" if model is not None else "actuel", graine=seed,
                secondes=elapsed, parties_min=60*len(seeds)/elapsed, pic_mio=peak_mib())


def measure_speed(root):
    scale, rows = frozen(root)
    expected = [int(r["graine_monde"]) for r in rows]
    if [int(r["graine"]) for r in rows] != list(TUNING):
        raise ValueError("Graines de réglage inattendues")
    results = []
    with ProcessPoolExecutor(1) as baseline, ProcessPoolExecutor(1) as candidate:
        methods = [(baseline, None), (candidate, scale)]
        for pool, k in methods:
            pool.submit(run, root, next(iter(SEEDS)), k, expected, True).result()
        for seed in SEEDS:
            for pool, k in methods:
                row = pool.submit(run, root, seed, k, expected).result()
                print(row, flush=True)
                results.append(row)
            methods.reverse()
    export(root/"debit.csv", results)
    speeds = [median(r["parties_min"] for r in results if r["methode"] == method)
              for method in ("actuel", "v1")]
    print(f"Variation du débit : {100*(speeds[1]/speeds[0]-1):+.2f} %")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    measure_speed(parser.parse_args().root)
