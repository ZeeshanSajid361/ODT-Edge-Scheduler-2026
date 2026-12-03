"""Generate the result figures from results/complete_experimental_results.json.

Every plotted number is read from the JSON produced by run_all_experiments.py;
nothing is hard-coded.

Usage: python generate_all_visuals.py [--results results] [--copy-to ../paper/images]
"""
import argparse
import json
import os
import shutil

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

PROFILES = ["steady", "burst", "ramp"]
LADDER = [0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 30.0]
PROP = "Proposed (v2 + safety layer)"
POST = "Cost-calibrated (post hoc)"


def med(s, key):
    return s[key]["median"]


def save(fig, out, name, copy_to):
    fig.tight_layout(rect=(0, 0, 1, 0.92) if fig.legends else None)
    for ext in ("png", "pdf"):
        p = os.path.join(out, f"{name}.{ext}")
        fig.savefig(p, dpi=300)
        if copy_to:
            shutil.copy(p, copy_to)
    plt.close(fig)
    print("wrote", name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results")
    ap.add_argument("--copy-to", default=None)
    a = ap.parse_args()
    d = json.load(open(os.path.join(a.results, "complete_experimental_results.json")))
    S, best = d["summary"], d["best_static"]
    if a.copy_to:
        os.makedirs(a.copy_to, exist_ok=True)

    # Figure 1: median loss and sync busy time per workload for the key arms
    arms = [("Static 30 s", "B0 static 30 s"), (None, "B2 best static"),
            (PROP, "Proposed"), (POST, "Cost-calibrated\n(post hoc)")]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    w = 0.2
    for k, (key, label) in enumerate(arms):
        loss, busy = [], []
        for p in PROFILES:
            name = key or f"Static {best[p]:g} s"
            loss.append(med(S[p][name], "median_loss_pct"))
            busy.append(med(S[p][name], "sync_busy_pct"))
        xs = [i + (k - 1.5) * w for i in range(3)]
        axes[0].bar(xs, loss, w, label=label.replace("\n", " "), edgecolor="black")
        axes[1].bar(xs, busy, w, label=label.replace("\n", " "), edgecolor="black")
    for ax, yl in zip(axes, ["Median state loss at failover (%)", "Sync busy time (% of one core)"]):
        ax.set_xticks(range(3))
        ax.set_xticklabels([f"{p}\n(B2 = {best[p]:g} s)" for p in PROFILES])
        ax.set_ylabel(yl)
        ax.set_yscale("log")
        ax.yaxis.grid(True, ls="--", alpha=0.5)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=4, fontsize=8, bbox_to_anchor=(0.5, 1.0))
    fig.subplots_adjust(top=0.85)
    save(fig, a.results, "loss_comparison", a.copy_to)

    # Figure 2: empirical J versus static interval (ladder sweep)
    fig, ax = plt.subplots(figsize=(7, 4.2))
    for p, m in zip(PROFILES, ["o", "s", "^"]):
        js = [med(S[p][f"Static {x:g} s"], "J") for x in LADDER]
        line, = ax.plot(LADDER, js, marker=m, label=f"static, {p}")
        ax.axhline(med(S[p][PROP], "J"), ls="--", color=line.get_color(), alpha=0.7,
                   label=f"proposed, {p}")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Synchronization interval (s)")
    ax.set_ylabel("Empirical cost J (median of 10 seeds)")
    ax.grid(True, which="both", ls="--", alpha=0.4)
    ax.legend(fontsize=7, ncol=2)
    save(fig, a.results, "ladder_tradeoff_curve", a.copy_to)

    # Figure 3: ablation on the burst workload
    keys = ["v1 (original agent)", "v2 raw rate (no EWMA)", "v2 square-root law", PROP, POST,
            f"Static {best['burst']:g} s"]
    labels = ["v1", "v2 raw", "v2 EWMA", "+ safety\n(proposed)", "cost-cal.\n(post hoc)",
              f"B2 static\n{best['burst']:g} s"]
    fig, ax1 = plt.subplots(figsize=(8, 4))
    xs = range(len(keys))
    ax1.bar([x - 0.2 for x in xs], [med(S["burst"][k], "sync_busy_pct") for k in keys], 0.4,
            label="Sync busy (% core)", edgecolor="black")
    ax1.bar([x + 0.2 for x in xs], [100 * med(S["burst"][k], "cpu_violation_frac") for k in keys],
            0.4, label="CPU-budget violations (% of periods)", edgecolor="black")
    ax2 = ax1.twinx()
    ax2.plot(list(xs), [med(S["burst"][k], "median_loss_pct") for k in keys], "kD-",
             label="Median loss (%)")
    ax1.set_xticks(list(xs))
    ax1.set_xticklabels(labels, fontsize=8)
    ax1.set_ylabel("%")
    ax2.set_ylabel("Median loss (%)")
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, fontsize=8, loc="lower center", ncol=3,
               bbox_to_anchor=(0.5, 1.01))
    ax1.yaxis.grid(True, ls="--", alpha=0.5)
    save(fig, a.results, "ablation_comparison", a.copy_to)


if __name__ == "__main__":
    main()
