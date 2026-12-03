#!/usr/bin/env python3
"""
Experiment harness for the ODT adaptive-synchronization study.

WHAT THIS SCRIPT IS
    A deterministic, trace-driven discrete-event emulation of the k3d prototype
    (app_fixed.py + adaptive_sync_fixed.py + a Chaos Mesh pod-kill schedule).
    It replays the same control logic as the deployed sync agent on an emulated
    clock, so the full factorial design (3 workloads x 8 static intervals x
    6 controllers x 10 seeds, plus a hazard-sensitivity study) runs in minutes
    on one machine.

WHAT IS MEASURED AND WHAT IS MODELLED
    * Measured on this host (Stage 0): the wall-clock cost of ONE
      synchronization event exactly as adaptive_sync_fixed.py performs it
      (copy the whole journal to a temp file, os.replace onto the replica,
      append one line to the sync log), as a function of journal size.
      A linear model c(S) = c0 + s*S is fitted and used for every sync event.
    * Validated (Stage 4): a subset of arms is re-run performing the REAL file
      copies; busy time and loss are compared with the calibrated-model run.
    * Modelled: the clock, the pod kill (end of a pod life), and the 2 s
      restart gap.  Pod lifetimes are drawn from a seeded distribution and are
      shared by every arm with the same seed (paired design).
    * NOT measured here: failover / pod-restart latency.  That requires the
      k3d testbed (see README, Option B) and is not reported from this script.

Usage
    python run_all_experiments.py                 # full suite (default)
    python run_all_experiments.py --quick         # smoke test, 2 seeds
    python run_all_experiments.py --no-validate   # skip the real-copy stage

Outputs (in --out, default ./results)
    complete_experimental_results.json   every per-episode number + summaries
    summary.md                           the tables used in the paper
"""

import argparse
import json
import math
import os
import platform
import random
import shutil
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# Parameters (identical to adaptive_deploy.yaml / adaptive_sync_fixed.py)
# ---------------------------------------------------------------------------
PAYLOAD = "A" * 200
LADDER = [0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0]          # v2 ladder (s)
LADDER_V1 = [0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0]  # v1 ladder (s)
STATIC_SWEEP = LADDER + [30.0]                           # B1 sweep incl. B0
W1, W2 = 0.5, 0.5
KAPPA = 0.1             # configured, as in the deployed controller
LAMBDA = 1.0 / 120.0    # configured hazard = 1 / mean pod life
ALPHA = 0.5             # EWMA factor
RHO_MAX = 0.10          # CPU budget for synchronization (fraction of a core)
RESTART_GAP = 2.0       # s between kill and restart
RATE_CAP = 1000.0       # peak generation rate, used by the B4 heuristic
BURST_PHASE = 30.0      # app_fixed.py: 100 / 1000 updates/s alternating every 30 s
RAMP_PERIOD = 600.0     # app_fixed.py: 100 -> 1000 updates/s over 10 min
MEAN_LIFE = 120.0       # Chaos Mesh '@every 120s'
LIVES_PER_EPISODE = 5   # kills per episode
PROFILES = ["steady", "burst", "ramp"]
MEAN_RATE = {"steady": 100.0, "burst": 550.0, "ramp": 550.0}
REC_BYTES = len(json.dumps({"seq": 100000, "ts": 1794837827.697593,
                            "payload": PAYLOAD})) + 1


# ---------------------------------------------------------------------------
# Workload: cumulative number of records the generator would have produced by
# wall-clock time t (rates follow app_fixed.py, which keys them to wall time).
# ---------------------------------------------------------------------------
def cum_gen(profile, t):
    if profile == "steady":
        return 100.0 * t
    if profile == "burst":
        p = BURST_PHASE
        full = int(t // (2 * p))
        rem = t - full * 2 * p
        return full * 1100.0 * p + 100.0 * min(rem, p) + 1000.0 * max(0.0, rem - p)
    if profile == "ramp":
        p = RAMP_PERIOD
        full = int(t // p)
        rem = t - full * p
        return full * 550.0 * p + 100.0 * rem + 450.0 * rem * rem / p
    raise ValueError(profile)


def snap(x, ladder=LADDER):
    return min(ladder, key=lambda a: abs(a - x))


def sqrt_law(rate, lam):
    return math.sqrt((2 * W1 * KAPPA) / (W2 * lam * rate))


# ---------------------------------------------------------------------------
# Arms
# ---------------------------------------------------------------------------
def arm(name, kind, static=None, alpha=ALPHA, safety=False, atomic=True):
    return {"name": name, "kind": kind, "static": static, "alpha": alpha,
            "safety": safety, "atomic": atomic}


def controller_arms(profile):
    b3 = snap(sqrt_law(MEAN_RATE[profile], LAMBDA))
    return [
        arm("B3 closed-form static", "static", static=b3),
        arm("B4 threshold heuristic", "threshold"),
        arm("v1 (original agent)", "v1", atomic=False),
        arm("v2 raw rate (no EWMA)", "sqrt", alpha=1.0),
        arm("v2 square-root law", "sqrt"),
        arm("Proposed (v2 + safety layer)", "sqrt", safety=True),
        arm("Cost-calibrated (post hoc)", "young", safety=True),
    ]


# ---------------------------------------------------------------------------
# Synchronization cost: calibrated model or real file copies
# ---------------------------------------------------------------------------
class ModelCost:
    def __init__(self, c0, s):
        self.c0, self.s = c0, s

    def reset(self):
        pass

    def __call__(self, journal_records, atomic):
        return self.c0 + self.s * journal_records * REC_BYTES


class RealCost:
    """Performs the real sync operation on a real journal of the right size."""

    def __init__(self, workdir):
        self.dir = workdir
        self.journal = os.path.join(workdir, "state_journal.log")
        self.replica = os.path.join(workdir, "synced_state.log")
        self.tmp = self.replica + ".tmp"
        self.log = os.path.join(workdir, "sync_log.jsonl")
        self.reset()

    def reset(self):
        for f in (self.journal, self.replica, self.tmp, self.log):
            if os.path.exists(f):
                os.remove(f)
        open(self.journal, "w").close()
        self.records = 0
        self.bytes_copied = 0

    def _grow(self, n):
        if n <= self.records:
            return
        with open(self.journal, "a", encoding="utf-8") as f:
            f.write("".join(json.dumps({"seq": i, "ts": 1794837827.697593,
                                        "payload": PAYLOAD}) + "\n"
                            for i in range(self.records + 1, n + 1)))
        self.records = n

    def __call__(self, journal_records, atomic):
        self._grow(journal_records)
        t0 = time.perf_counter()
        if atomic:
            shutil.copyfile(self.journal, self.tmp)
            os.replace(self.tmp, self.replica)
        else:
            shutil.copyfile(self.journal, self.replica)
        with open(self.log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.time(), "seq": journal_records}) + "\n")
        dt = time.perf_counter() - t0
        self.bytes_copied += os.path.getsize(self.journal)
        return dt


# ---------------------------------------------------------------------------
# One episode = LIVES_PER_EPISODE pod lives, each ended by a kill.
# ---------------------------------------------------------------------------
def make_lives(seed, mean_life=MEAN_LIFE, k=LIVES_PER_EPISODE):
    rng = random.Random(10007 * seed + 17)
    return [rng.uniform(0.75 * mean_life, 1.25 * mean_life) for _ in range(k)]


def run_episode(a, profile, lives, cost, lam=LAMBDA, trace=None):
    """trace: optional list; receives (sync_time_s, copy_s) for every committed sync."""
    cost.reset()
    t = 0.0
    prior = 0                      # records in the journal before this life
    kills, intervals = [], []
    busy = write_bytes = 0.0
    syncs = periods = violations = truncations = 0
    live_time = 0.0
    prev_life_last_v1 = 0          # v1 app restarts its sequence at 1

    for life in lives:
        a0, b = t, t + life
        base = math.floor(cum_gen(profile, a0))

        def n_life(x):
            return int(math.floor(cum_gen(profile, x))) - base

        replica_n = 0              # records of THIS life held by the replica
        ts = a0
        Q = 0.0
        if a["kind"] == "static":
            delta = a["static"]
        else:
            delta = 0.5
        rate = None
        c_hat = None
        prev_n, prev_t = n_life(a0), a0
        v1_last_seq, v1_last_t = 0, a0

        while ts < b:
            # ---- v1: rate is computed BEFORE the copy, from raw seq numbers
            if a["kind"] == "v1":
                cur = n_life(ts) if n_life(ts) > 0 else prev_life_last_v1
                td = ts - v1_last_t
                td = td if td > 0 else 1e-4      # first loop: microseconds
                r = (cur - v1_last_seq) / td
                delta = LADDER_V1[-1] if r <= 0 else snap(sqrt_law(r, LAMBDA), LADDER_V1)
                v1_last_seq, v1_last_t = cur, ts

            # ---- synchronization event at ts
            n_cap = n_life(ts)
            c = cost(prior + n_cap, a["atomic"])
            commit = ts + c
            syncs += 1
            if commit <= b:
                busy += c
                write_bytes += (prior + n_cap) * REC_BYTES
                replica_n = n_cap
            else:                                   # killed during the copy
                f = (b - ts) / c
                busy += b - ts
                write_bytes += f * (prior + n_cap) * REC_BYTES
                if not a["atomic"]:                 # truncated replica
                    truncations += 1
                    replica_n = max(0, int(f * (prior + n_cap)) - prior)
                break
            intervals.append(delta)
            if trace is not None:
                trace.append((ts, c))

            # ---- sleep, then (v2 family) update the rate and choose delta
            t2 = commit + delta
            if t2 >= b:
                break
            period = t2 - ts
            o = c / period
            periods += 1
            violations += o > RHO_MAX
            Q = max(0.0, Q + o - RHO_MAX)

            if a["kind"] != "v1":
                n2 = n_life(t2)
                inst = (n2 - prev_n) / (t2 - prev_t)
                rate = inst if rate is None else a["alpha"] * inst + (1 - a["alpha"]) * rate
                prev_n, prev_t = n2, t2
                if a["kind"] == "threshold":
                    i = LADDER.index(delta)
                    u = rate / RATE_CAP
                    if u > 0.5:
                        i = max(i - 1, LADDER.index(0.1))
                    elif u < 0.2:
                        i = min(i + 1, LADDER.index(1.0))
                    delta = LADDER[i]
                elif a["kind"] in ("sqrt", "young"):
                    if a["kind"] == "sqrt":
                        delta = LADDER[-1] if rate <= 0 else snap(sqrt_law(rate, lam))
                    else:
                        # Post-hoc variant: when loss is measured as a fraction
                        # of generated state, r cancels and the optimum is
                        # Young's sqrt(2 w1 c / (w2 lambda)) with c = measured
                        # cost of one sync (EWMA of the agent's own timings).
                        c_hat = c if c_hat is None else ALPHA * c + (1 - ALPHA) * c_hat
                        delta = snap(math.sqrt(2 * W1 * c_hat / (W2 * lam)))
                    if a["safety"]:
                        # Tier 1: project onto the CPU-feasible set using the
                        # cost of the latest sync, then back off one more rung
                        # while the virtual queue holds accumulated violation.
                        i = LADDER.index(delta)
                        while i < len(LADDER) - 1 and c / (c + LADDER[i]) > RHO_MAX:
                            i += 1
                        if Q > 0 and i < len(LADDER) - 1:
                            i += 1
                        delta = LADDER[i]
            ts = t2

        gen = n_life(b)
        lost = max(0, gen - replica_n)
        kills.append({"life_s": round(life, 3), "generated": gen, "lost": lost,
                      "loss_pct": 100.0 * lost / gen if gen else 0.0})
        live_time += life
        prev_life_last_v1 = gen
        prior += gen
        t = b + RESTART_GAP

    loss = [k["loss_pct"] for k in kills]
    busy_pct = 100.0 * busy / live_time
    med = statistics.median(loss)
    return {
        "kills": kills,
        "generated": sum(k["generated"] for k in kills),
        "lost": sum(k["lost"] for k in kills),
        "median_loss_pct": med,
        "mean_loss_pct": statistics.mean(loss),
        "sync_events": syncs,
        "syncs_per_min": 60.0 * syncs / live_time,
        "sync_busy_pct": busy_pct,
        "replica_write_mb": write_bytes / 2 ** 20,
        "mean_interval_s": statistics.mean(intervals) if intervals else None,
        "cpu_violation_frac": violations / periods if periods else 0.0,
        "truncated_replicas": truncations,
        "J": W1 * busy_pct + W2 * med,
    }


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------
def quartiles(v):
    if len(v) < 2:
        return [v[0], v[0]]
    q = statistics.quantiles(v, n=4, method="inclusive")
    return [q[0], q[2]]


def boot_ci_median(v, B=10000, seed=2026):
    rng = random.Random(seed)
    n = len(v)
    meds = sorted(statistics.median(rng.choices(v, k=n)) for _ in range(B))
    return [meds[int(0.025 * B)], meds[int(0.975 * B) - 1]]


def wilcoxon_exact(x, y):
    """Exact two-sided Wilcoxon signed-rank test (zero differences dropped)."""
    d = [a - b for a, b in zip(x, y) if abs(a - b) > 1e-12]
    n = len(d)
    if n == 0:
        return {"n": 0, "W": None, "p": 1.0}
    order = sorted(range(n), key=lambda i: abs(d[i]))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(abs(d[order[j + 1]]) - abs(d[order[i]])) < 1e-12:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2.0 + 1.0
        i = j + 1
    wplus = sum(r for r, di in zip(ranks, d) if di > 0)
    total = n * (n + 1) / 2.0
    mean = total / 2.0
    obs = abs(wplus - mean)
    count = 0
    for mask in range(1 << n):
        s = sum(ranks[k] for k in range(n) if mask >> k & 1)
        if abs(s - mean) >= obs - 1e-9:
            count += 1
    return {"n": n, "W": min(wplus, total - wplus), "p": count / float(1 << n)}


def cliffs_delta(x, y):
    more = sum(1 for a in x for b in y if a > b)
    less = sum(1 for a in x for b in y if a < b)
    return (more - less) / float(len(x) * len(y))


def holm(tests):
    order = sorted(range(len(tests)), key=lambda i: tests[i]["p"])
    m = len(tests)
    running = 0.0
    for rank, i in enumerate(order):
        adj = min(1.0, (m - rank) * tests[i]["p"])
        running = max(running, adj)
        tests[i]["p_holm"] = running
    return tests


def summarize(eps):
    out = {}
    for key in ("median_loss_pct", "sync_busy_pct", "J", "syncs_per_min",
                "replica_write_mb", "mean_interval_s", "cpu_violation_frac"):
        v = [e[key] for e in eps if e[key] is not None]
        out[key] = {"median": statistics.median(v), "iqr": quartiles(v)}
    out["J"]["ci95"] = boot_ci_median([e["J"] for e in eps])
    out["median_loss_pct"]["ci95"] = boot_ci_median([e["median_loss_pct"] for e in eps])
    out["generated"] = sum(e["generated"] for e in eps)
    out["lost"] = sum(e["lost"] for e in eps)
    out["pooled_loss_pct"] = 100.0 * out["lost"] / out["generated"]
    out["truncated_replicas"] = sum(e["truncated_replicas"] for e in eps)
    return out


# ---------------------------------------------------------------------------
# Stage 0: calibration microbenchmark (REAL measurement)
# ---------------------------------------------------------------------------
def calibrate(workdir, sizes_mb=(0.25, 1, 4, 16, 32, 64), reps=25):
    rc = RealCost(workdir)
    pts = []
    cpu_ratio = []
    for mb in sizes_mb:
        n = int(mb * 2 ** 20 / REC_BYTES)
        rc._grow(n)
        for _ in range(3):                       # warm-up
            rc(n, True)
        walls = []
        p0, w0 = time.process_time(), time.perf_counter()
        for _ in range(reps):
            walls.append(rc(n, True))
        cpu_ratio.append((time.process_time() - p0) / (time.perf_counter() - w0))
        pts.append((n * REC_BYTES, statistics.median(walls), quartiles(walls)))
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    mx, my = statistics.mean(xs), statistics.mean(ys)
    s = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    c0 = my - s * mx if my - s * mx > 0 else min(ys)
    ss_res = sum((y - (c0 + s * x)) ** 2 for x, y in zip(xs, ys))
    ss_tot = sum((y - my) ** 2 for y in ys)
    rc.reset()
    return {
        "points": [{"journal_mb": x / 2 ** 20, "median_s": y, "iqr_s": q} for x, y, q in pts],
        "c0_s": c0, "s_per_byte": s, "s_per_mb": s * 2 ** 20,
        "r2": 1 - ss_res / ss_tot if ss_tot else 1.0,
        "cpu_to_wall_ratio": statistics.median(cpu_ratio),
        "reps_per_size": reps,
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results")
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--no-validate", action="store_true")
    args = ap.parse_args()
    seeds = list(range(1, (2 if args.quick else args.seeds) + 1))
    os.makedirs(args.out, exist_ok=True)
    work = tempfile.mkdtemp(prefix="odt_sync_")
    t_start = time.time()

    print("Stage 0: calibrating the sync-event cost on this host ...", flush=True)
    cal = calibrate(work, reps=5 if args.quick else 25)
    print(f"  c(S) = {cal['c0_s']*1e3:.3f} ms + {cal['s_per_mb']*1e3:.3f} ms/MB "
          f"(R^2 = {cal['r2']:.4f})", flush=True)
    model = ModelCost(cal["c0_s"], cal["s_per_byte"])

    episodes = {p: {} for p in PROFILES}
    print("Stage 1: fixed-interval sweep (B0/B1) ...", flush=True)
    for p in PROFILES:
        for d in STATIC_SWEEP:
            name = f"Static {d:g} s"
            episodes[p][name] = [run_episode(arm(name, "static", static=d), p,
                                             make_lives(s), model) for s in seeds]

    # B2 = oracle best static: ladder element with the lowest median J on the
    # SAME seeds (optimistic for the baseline).
    best_static = {}
    for p in PROFILES:
        best = min(LADDER, key=lambda d: statistics.median(
            e["J"] for e in episodes[p][f"Static {d:g} s"]))
        best_static[p] = best

    print("Stage 2: controllers (B3, B4, v1, v2, proposed) ...", flush=True)
    for p in PROFILES:
        for a in controller_arms(p):
            episodes[p][a["name"]] = [run_episode(a, p, make_lives(s), model) for s in seeds]

    summary = {p: {k: summarize(v) for k, v in episodes[p].items()} for p in PROFILES}

    print("Stage 3: paired statistics ...", flush=True)
    tests = []
    prop = "Proposed (v2 + safety layer)"
    post = "Cost-calibrated (post hoc)"
    for p in PROFILES:
        b2 = f"Static {best_static[p]:g} s"
        pairs = [(prop, b2), (prop, "B3 closed-form static"), (prop, "B4 threshold heuristic"),
                 (prop, "v2 square-root law"), (post, b2)]
        for a_name, other in pairs:
            for metric in ("J", "median_loss_pct"):
                x = [e[metric] for e in episodes[p][a_name]]
                y = [e[metric] for e in episodes[p][other]]
                w = wilcoxon_exact(x, y)
                tests.append({"profile": p, "metric": metric, "a": a_name, "b": other,
                              "post_hoc": a_name == post,
                              "median_a": statistics.median(x),
                              "median_b": statistics.median(y),
                              "W": w["W"], "n": w["n"], "p": w["p"],
                              "cliffs_delta": cliffs_delta(x, y)})
    holm([t for t in tests if not t["post_hoc"]])     # pre-declared family
    holm([t for t in tests if t["post_hoc"]])         # post-hoc family

    print("Stage 3b: hazard sensitivity (burst) ...", flush=True)
    sens = {}
    for ml in (60.0, 120.0, 300.0):
        lam = 1.0 / ml
        res = {}
        for d in LADDER:
            res[f"Static {d:g} s"] = [run_episode(arm("s", "static", static=d), "burst",
                                                  make_lives(s, ml), model) for s in seeds]
        b2 = min(LADDER, key=lambda d: statistics.median(e["J"] for e in res[f"Static {d:g} s"]))
        for tag, lam_ctl in (("matched", lam), ("fixed 1/120", LAMBDA)):
            res[f"Proposed, lambda {tag}"] = [
                run_episode(arm("p", "sqrt", safety=True), "burst", make_lives(s, ml), model, lam=lam_ctl)
                for s in seeds]
        res["Cost-calibrated, lambda matched"] = [
            run_episode(arm("c", "young", safety=True), "burst", make_lives(s, ml), model, lam=lam)
            for s in seeds]
        b2e = res[f"Static {b2:g} s"]
        cce = res["Cost-calibrated, lambda matched"]
        sens[f"{ml:g}"] = {
            "mean_life_s": ml, "best_static_s": b2,
            "best_static": summarize(b2e),
            "proposed_matched": summarize(res["Proposed, lambda matched"]),
            "proposed_fixed": summarize(res["Proposed, lambda fixed 1/120"]),
            "cost_calibrated": summarize(cce),
            "wilcoxon_J_matched_vs_best_static": wilcoxon_exact(
                [e["J"] for e in res["Proposed, lambda matched"]], [e["J"] for e in b2e]),
            "wilcoxon_J_costcal_vs_best_static": wilcoxon_exact(
                [e["J"] for e in cce], [e["J"] for e in b2e]),
        }

    validation = None
    if not args.no_validate:
        print("Stage 4: real-copy validation ...", flush=True)
        validation = []
        real = RealCost(work)
        for p, a, k in (("steady", arm(prop, "sqrt", safety=True), 2),
                        ("steady", arm("Static 0.5 s", "static", static=0.5), 2),
                        ("burst", arm(prop, "sqrt", safety=True), 1)):
            lives = make_lives(1)[:k]
            er = run_episode(a, p, lives, real)
            em = run_episode(a, p, lives, model)
            validation.append({"profile": p, "arm": a["name"], "lives": k,
                               "real": {x: er[x] for x in ("median_loss_pct", "sync_busy_pct", "sync_events", "J")},
                               "model": {x: em[x] for x in ("median_loss_pct", "sync_busy_pct", "sync_events", "J")},
                               "real_bytes_copied_gb": real.bytes_copied / 2 ** 30})
            print(f"  {p:6s} {a['name']:30s} busy real {er['sync_busy_pct']:.3f}% "
                  f"model {em['sync_busy_pct']:.3f}% | loss real {er['median_loss_pct']:.3f}% "
                  f"model {em['median_loss_pct']:.3f}%", flush=True)
    shutil.rmtree(work, ignore_errors=True)

    out = {
        "meta": {
            "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "python": sys.version.split()[0], "platform": platform.platform(),
            "processor": platform.processor(), "seeds": seeds,
            "params": {"ladder": LADDER, "w1": W1, "w2": W2, "kappa": KAPPA,
                       "lambda": LAMBDA, "alpha": ALPHA, "rho_max": RHO_MAX,
                       "restart_gap_s": RESTART_GAP, "mean_life_s": MEAN_LIFE,
                       "life_distribution": "uniform[0.75, 1.25] x mean",
                       "lives_per_episode": LIVES_PER_EPISODE,
                       "burst_phase_s": BURST_PHASE, "ramp_period_s": RAMP_PERIOD,
                       "record_bytes": REC_BYTES},
            "runtime_s": round(time.time() - t_start, 1),
            "J_definition": "J = w1 * sync_busy_pct + w2 * median_loss_pct (both in %)",
        },
        "calibration": cal,
        "best_static": best_static,
        "summary": summary,
        "tests": tests,
        "sensitivity": sens,
        "validation": validation,
        "episodes": episodes,
    }
    path = os.path.join(args.out, "complete_experimental_results.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    write_markdown(out, os.path.join(args.out, "summary.md"))
    print(f"Done in {time.time() - t_start:.0f} s -> {path}")


def write_markdown(out, path):
    L = ["# Results summary (generated by run_all_experiments.py)", ""]
    c = out["calibration"]
    L += [f"Calibrated sync cost: c(S) = {c['c0_s']*1e3:.3f} ms + {c['s_per_mb']*1e3:.3f} ms/MB, "
          f"R^2 = {c['r2']:.4f}; CPU/wall ratio = {c['cpu_to_wall_ratio']:.2f}", ""]
    for p in PROFILES:
        L += [f"## {p} (best static = {out['best_static'][p]:g} s)", "",
              "| Arm | median loss % [IQR] | busy % | J [95% CI] | syncs/min | mean Δ s | CPU viol. |",
              "|---|---|---|---|---|---|---|"]
        for name, s in out["summary"][p].items():
            ml, b, j = s["median_loss_pct"], s["sync_busy_pct"], s["J"]
            mi = s["mean_interval_s"]["median"]
            L.append(f"| {name} | {ml['median']:.3f} [{ml['iqr'][0]:.3f}, {ml['iqr'][1]:.3f}] | "
                     f"{b['median']:.3f} | {j['median']:.3f} [{j['ci95'][0]:.3f}, {j['ci95'][1]:.3f}] | "
                     f"{s['syncs_per_min']['median']:.1f} | {mi:.3f} | "
                     f"{s['cpu_violation_frac']['median']:.3f} |")
        L.append("")
    L += ["## Paired tests (exact Wilcoxon, Holm-adjusted within the pre-declared and post-hoc families)", "",
          "| profile | metric | arm a | vs arm b | median a | median b | W | p | p_holm | Cliff δ |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for t in out["tests"]:
        L.append(f"| {t['profile']} | {t['metric']} | {t['a']} | {t['b']} | {t['median_a']:.3f} | "
                 f"{t['median_b']:.3f} | {t['W']} | {t['p']:.4f} | {t['p_holm']:.4f} | {t['cliffs_delta']:.2f} |")
    L.append("")
    L += ["## Hazard sensitivity (burst)", "",
          "| mean life s | best static s | J best static | J proposed (λ matched) | J proposed (λ=1/120) | p | J cost-calibrated | p |",
          "|---|---|---|---|---|---|---|---|"]
    for k, s in out["sensitivity"].items():
        L.append(f"| {k} | {s['best_static_s']:g} | {s['best_static']['J']['median']:.3f} | "
                 f"{s['proposed_matched']['J']['median']:.3f} | {s['proposed_fixed']['J']['median']:.3f} | "
                 f"{s['wilcoxon_J_matched_vs_best_static']['p']:.4f} | "
                 f"{s['cost_calibrated']['J']['median']:.3f} | "
                 f"{s['wilcoxon_J_costcal_vs_best_static']['p']:.4f} |")
    if out["validation"]:
        L += ["", "## Real-copy validation", "", "| profile | arm | lives | busy % real | busy % model | loss % real | loss % model |",
              "|---|---|---|---|---|---|---|"]
        for v in out["validation"]:
            L.append(f"| {v['profile']} | {v['arm']} | {v['lives']} | {v['real']['sync_busy_pct']:.3f} | "
                     f"{v['model']['sync_busy_pct']:.3f} | {v['real']['median_loss_pct']:.3f} | "
                     f"{v['model']['median_loss_pct']:.3f} |")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
