"""Run training jobs side by side, one per GPU (Kaggle gives two T4s).

  from magiali.train.jobs import run_parallel
  run_parallel(["python -m magiali.train.lm extractor_shared --seed 1", ...])

Each job's output goes to results/logs/console/<n>.txt. A failed job does not stop the others.
"""
from __future__ import annotations

import os
import shlex
import subprocess
import time
from pathlib import Path


def gpu_count():
    try:
        import torch
        return max(1, torch.cuda.device_count())
    except Exception:
        return 1


def _name(cmd):
    parts = shlex.split(cmd)
    keep = [p for p in parts[3:] if not p.startswith("results/")][:6]
    return "_".join(p.strip("-").replace("/", "-") for p in keep) or "job"


def run_parallel(cmds, gpus=None, log_dir="results/logs/console"):
    gpus = gpus or gpu_count()
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    queue = list(cmds)
    running = {}  # gpu -> (proc, cmd, start, logfile)
    done = []
    last_note = time.time()
    while queue or running:
        for g in range(gpus):
            if g not in running and queue:
                cmd = queue.pop(0)
                lf = Path(log_dir) / f"{len(done) + len(running) + 1:02d}_{_name(cmd)}.txt"
                env = {**os.environ, "CUDA_VISIBLE_DEVICES": str(g), "PYTHONUNBUFFERED": "1"}
                f = open(lf, "w")
                running[g] = (subprocess.Popen(cmd, shell=True, stdout=f, stderr=subprocess.STDOUT, env=env), cmd, time.time(), lf, f)
                print(f"[GPU {g}] start: {cmd}", flush=True)
        time.sleep(10)
        if time.time() - last_note > 300:  # every 5 minutes: the last line of each running job
            last_note = time.time()
            for g, (p, cmd, t0, lf, f) in running.items():
                f.flush()
                lines = [l for l in lf.read_text(errors="replace").replace("\r", "\n").splitlines() if l.strip()]
                print(f"[GPU {g}] {(time.time() - t0) / 60:5.1f} min, {_name(cmd)}: {lines[-1][:160] if lines else '...'}", flush=True)
        for g, (p, cmd, t0, lf, f) in list(running.items()):
            if p.poll() is not None:
                f.close()
                mins = (time.time() - t0) / 60
                ok = p.returncode == 0
                print(f"[GPU {g}] {'OK  ' if ok else 'FAIL'} {mins:5.1f} min: {cmd}", flush=True)
                if not ok:
                    print("   last lines:\n   " + "\n   ".join(lf.read_text(errors="replace").splitlines()[-15:]), flush=True)
                done.append((cmd, ok, mins))
                del running[g]
    return done
