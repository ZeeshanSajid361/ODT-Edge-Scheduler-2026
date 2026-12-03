"""Generate the paper's architecture / workflow diagrams.

    python generate_diagrams.py [--results results] [--copy-to ../paper/images]

fig_workflow       base paper -> reproduction -> gap -> formulation -> controller -> evaluation
fig_architecture   (a) two-tier controller architecture, (b) worked example of one pod life
                   on the burst workload, computed with the SAME controller code and the
                   calibrated sync cost used by run_all_experiments.py
fig_setup          testbed (k3d + Chaos Mesh) and the calibrated emulation pipeline

Numbers printed inside the diagrams are read from results/complete_experimental_results.json.
"""
import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

import run_all_experiments as rx  # noqa: E402

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 6.5,
                     "mathtext.fontset": "dejavusans"})

NAVY, BLUE, LBLUE = "#1f4e79", "#2e75b6", "#deebf7"
TEAL, LTEAL = "#2f8f74", "#e2f3ee"
ORANGE, LORANGE = "#c55a11", "#fbe5d6"
RED, LRED = "#c00000", "#fde3e0"
GREY, LGREY = "#595959", "#f2f2f2"
PURPLE, LPURPLE = "#5b4a9b", "#ece8f6"


# ---------------------------------------------------------------------------
def canvas(w_in, h_in):
    fig = plt.figure(figsize=(w_in, h_in))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, w_in * 10)
    ax.set_ylim(0, h_in * 10)
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, body="", title=None, fc=LBLUE, ec=BLUE, tc="black",
        fs=6.3, lw=0.9, ls="-", r=0.8, title_fs=None, num=None):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
                                fc=fc, ec=ec, lw=lw, ls=ls, zorder=2))
    top = y + h - 0.9
    if title:
        ax.text(x + w / 2, top, title, ha="center", va="top", weight="bold",
                fontsize=title_fs or fs + 0.6, color=tc, zorder=3)
        body_c = y + (h - 2.4) / 2
    else:
        body_c = y + h / 2
    if body:
        ax.text(x + w / 2, body_c, body, ha="center", va="center", fontsize=fs,
                color=tc, zorder=3, linespacing=1.35)
    if num is not None:
        ax.add_patch(plt.Circle((x + 0.2, y + h - 0.2), 1.05, fc=NAVY, ec="white",
                                lw=0.8, zorder=4))
        ax.text(x + 0.2, y + h - 0.2, str(num), ha="center", va="center",
                color="white", weight="bold", fontsize=6, zorder=5)


def arrow(ax, p, q, color=NAVY, ls="-", lw=1.0, rad=0.0, text=None, toff=(0, 0.9),
          fs=5.8, tc=None, style="-|>"):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=7, color=color,
                                 lw=lw, ls=ls, connectionstyle=f"arc3,rad={rad}",
                                 shrinkA=0, shrinkB=0, zorder=1))
    if text:
        ax.text((p[0] + q[0]) / 2 + toff[0], (p[1] + q[1]) / 2 + toff[1], text,
                ha="center", va="bottom", fontsize=fs, color=tc or color,
                style="italic", zorder=3)


def poly(ax, pts, color=NAVY, ls="-", lw=1.0):
    """Orthogonal connector through pts, arrow head on the last segment."""
    for a, b in zip(pts[:-2], pts[1:-1]):
        ax.plot([a[0], b[0]], [a[1], b[1]], color=color, ls=ls, lw=lw, zorder=1)
    arrow(ax, pts[-2], pts[-1], color=color, ls=ls, lw=lw)


def save(fig, out, name, copy_to):
    for ext in ("pdf", "png"):
        p = os.path.join(out, f"{name}.{ext}")
        fig.savefig(p, dpi=300)
        if copy_to:
            shutil.copy(p, copy_to)
    plt.close(fig)
    print("wrote", name)


# ---------------------------------------------------------------------------
def fig_workflow(d, out, copy_to):
    S, best = d["summary"], d["best_static"]
    P = "Proposed (v2 + safety layer)"
    red = {p: 100 * (1 - S[p][P]["median_loss_pct"]["median"] /
                     S[p][f"Static {best[p]:g} s"]["median_loss_pct"]["median"])
           for p in ("burst", "ramp")}
    viol_off = 100 * S["burst"]["v2 square-root law"]["cpu_violation_frac"]["median"]
    viol_on = 100 * S["burst"][P]["cpu_violation_frac"]["median"]

    fig, ax = canvas(7.16, 2.55)
    cols = ["Base paper", "Reproduction", "Formulation", "Proposed controller",
            "Evaluation", "Findings"]
    x0, w, gap = 1.0, 10.5, 1.25
    xs = [x0 + i * (w + gap) for i in range(6)]
    for x, c in zip(xs, cols):
        ax.text(x + w / 2, 24.3, c, ha="center", va="center", weight="bold",
                fontsize=7, color=GREY)
    y, h = 8.6, 13.6
    cal = d["calibration"]
    specs = [
        ("Base: Neagu 2026", "Future Internet 18(3)\n\nOperational Digital\nTwin (ODT) standby\n"
         "fixed 30 s replication\nno code or data", LGREY, GREY, "black"),
        ("B0 on testbed", "k3d + Chaos Mesh\npod-kill every 120 s\n\nstatic 30 s interval\n"
         "1,511 of 10,231 lost\n= 14.77 % at failover", LBLUE, BLUE, "black"),
        ("Problem P1", r"min  $w_1\,$CPU$ + w_2\,$loss" "\n" r"s.t.  CPU $\leq \rho_{\max}$" "\n\n"
         r"$\Delta^\star=\sqrt{2w_1\kappa/(w_2\lambda r)}$" "\n"
         r"$\Delta^\star_f=\sqrt{2w_1c/(w_2\lambda)}$" "\n(Young / Daly)", LPURPLE, PURPLE, "black"),
        ("Two-tier control", "telemetry: EWMA rate,\nmeasured copy cost\n\npolicy: square-root law\n"
         "safety: virtual queue\n(CPU budget 10 %)", NAVY, NAVY, "white"),
        ("Emulation", f"copy cost measured:\n{cal['c0_s']*1e3:.2f} ms + "
         f"{cal['s_per_mb']*1e3:.2f} ms/MB\n\n3 workloads, 15 arms\n10 paired seeds\n"
         "exact Wilcoxon + Holm", LTEAL, TEAL, "black"),
        ("Hypotheses", "H1 convex J: supported\nH2 lower J: rejected\n\n"
         f"loss vs best static:\nburst -{red['burst']:.0f} %, ramp -{red['ramp']:.0f} %\n"
         f"CPU-budget violations:\n{viol_off:.0f} % -> {viol_on:.1f} %", LORANGE, ORANGE, "black"),
    ]
    for i, (x, (t, b, fc, ec, tc)) in enumerate(zip(xs, specs)):
        box(ax, x, y, w, h, b, title=t, fc=fc, ec=ec, tc=tc, num=i + 1, title_fs=6.2, fs=6.0)
    for i in range(5):
        arrow(ax, (xs[i] + w, y + h / 2), (xs[i + 1], y + h / 2), color=NAVY, lw=1.1)

    # gap banner under columns 1-2, feeding the formulation
    gx, gw = xs[0], xs[1] + w - xs[0]
    box(ax, gx, 0.6, gw, 6.4, "the replication interval is a fixed operator setting,\nalthough its cost depends on update rate,\ncopy cost and failure hazard",
        title="Research gap", fc=LRED, ec=RED, ls="--", fs=5.6)
    arrow(ax, (xs[1] + w / 2, y), (xs[1] + w / 2, 6.5), color=RED, ls="--")
    poly(ax, [(gx + gw, 3.9), (xs[2] + w / 2, 3.9), (xs[2] + w / 2, y)], color=RED, ls="--")
    ax.text(xs[4] + w / 2, 3.2, "code + data: github.com/ZeeshanSajid361/ODT-Edge-Scheduler-2026",
            ha="center", fontsize=5.6, color=GREY, style="italic")
    save(fig, out, "fig_workflow", copy_to)


# ---------------------------------------------------------------------------
def worked_example(d):
    cal = d["calibration"]
    model = rx.ModelCost(cal["c0_s"], cal["s_per_byte"])
    life = [52.3]
    arms = [("B0: static 30 s (base paper)", rx.arm("b0", "static", static=30.0), RED),
            (f"B2: best static {d['best_static']['burst']:g} s",
             rx.arm("b2", "static", static=d["best_static"]["burst"]), ORANGE),
            ("Proposed: two-tier", rx.arm("p", "sqrt", safety=True), TEAL)]
    rows = []
    for label, a, col in arms:
        tr = []
        res = rx.run_episode(a, "burst", life, model, trace=tr)
        k = res["kills"][0]
        rows.append((label, col, [t for t, _ in tr], k["lost"], k["generated"], k["loss_pct"]))
    return life[0], rows


def fig_architecture(d, out, copy_to):
    fig = plt.figure(figsize=(7.16, 4.75))
    ax = fig.add_axes([0, 0.40, 1, 0.60])
    W, H = 71.6, 28.5
    ax.set_xlim(0, W)
    ax.set_ylim(0, H)
    ax.axis("off")
    ax.text(0.8, H - 1.0, "(a)", weight="bold", fontsize=8, va="top")

    # data plane
    ax.text(W / 2, H - 1.0, "Data plane: one edge site", ha="center", va="top",
            weight="bold", color=GREY, fontsize=7)
    box(ax, 4.5, 17.8, 17.5, 8.0, "stateful application\nrate r(t), journal of\nsequence-numbered records",
        title="Primary edge node P", fc=LBLUE, ec=BLUE)
    box(ax, 49.5, 17.8, 17.5, 8.0, "replica of P's state;\npromoted to primary\nat failover",
        title="ODT standby S", fc=LTEAL, ec=TEAL)
    arrow(ax, (22.0, 21.8), (49.5, 21.8), color=BLUE, lw=1.4,
          text="atomic state copy every $\\Delta_t$", toff=(0, 0.5), fs=6.2)
    ax.text(34.0, 20.2, "base paper: $\\Delta$ fixed at 30 s   |   ours: $\\Delta_t$ re-chosen each step",
            ha="center", va="top", fontsize=5.6, color=GREY)
    box(ax, 4.5, 10.2, 17.5, 5.0, "Chaos Mesh pod-kill\nseeded lifetimes, mean 120 s",
        title="Fault injector", fc=LRED, ec=RED, fs=5.8)
    arrow(ax, (13.25, 15.2), (13.25, 17.8), color=RED, lw=1.1)

    # control plane
    ax.add_patch(FancyBboxPatch((24.5, 1.0), 45.0, 14.6, boxstyle="round,pad=0,rounding_size=0.8",
                                fc="#fafafa", ec=NAVY, ls="--", lw=0.8, zorder=0))
    ax.text(47.0, 14.9, "Control plane: two-tier scheduler (adaptive_sync_fixed.py)",
            ha="center", va="top", weight="bold", color=NAVY, fontsize=6.2)
    bw, by, bh = 9.6, 2.0, 10.2
    bx = [25.6, 36.7, 47.8, 58.9]
    specs = [
        ("Telemetry", "EWMA rate $\\hat r_t$\n($\\alpha$ = 0.5)\n\ncopy time $c_t$\n\nvirtual queue $Q_t$", LBLUE, BLUE, "black"),
        ("Tier 2: policy", "$\\Delta^\\star=\\sqrt{2w_1\\kappa/(w_2\\lambda\\hat r)}$\n\nsnap to ladder $\\mathcal{A}$\n\n"
         "post hoc (Young):\n$\\sqrt{2w_1\\hat c/(w_2\\lambda)}$", LPURPLE, PURPLE, "black"),
        ("Tier 1: safety", "project onto\n$c/(c+\\Delta)\\leq\\rho_{\\max}$\n\none rung longer\nwhile $Q_t>0$", NAVY, NAVY, "white"),
        ("Sync executor", "copy journal to tmp,\nos.replace onto replica\n\nlog (time, seq, $c_t$)\nfor loss analysis", LTEAL, TEAL, "black"),
    ]
    for i, (x, (t, b, fc, ec, tc)) in enumerate(zip(bx, specs)):
        box(ax, x, by, bw, bh, b, title=t, fc=fc, ec=ec, tc=tc, num=i + 1, fs=5.9)
    for i in range(3):
        arrow(ax, (bx[i] + bw, by + bh / 2), (bx[i + 1], by + bh / 2), color=NAVY, ls="--")
    # P -> telemetry, executor -> copy arrow, Q feedback
    poly(ax, [(22.0, 19.0), (23.4, 19.0), (23.4, 9.0), (bx[0], 9.0)], color=BLUE)
    ax.text(24.0, 16.9, "journal tail, copy timings", ha="left", va="center", fontsize=5.4,
            color=BLUE, style="italic")
    poly(ax, [(bx[3] + bw / 2, by + bh), (bx[3] + bw / 2, 16.4), (47.0, 16.4), (47.0, 21.6)],
         color=NAVY, ls="--")
    ax.text(47.6, 17.2, "$\\Delta_{t+1}$", fontsize=6.5, color=NAVY)

    # legend
    lx = 1.2
    for i, (col, ls, lab) in enumerate([(BLUE, "-", "data / telemetry"),
                                        (NAVY, "--", "control"),
                                        (RED, "-", "fault")]):
        yy = 7.6 - i * 1.8
        arrow(ax, (lx, yy), (lx + 3.2, yy), color=col, ls=ls)
        ax.text(lx + 3.8, yy, lab, va="center", fontsize=5.6)

    # (b) worked example --------------------------------------------------
    kill, rows = worked_example(d)
    bx_ = fig.add_axes([0.20, 0.07, 0.65, 0.30])
    fig.text(0.011, 0.385, "(b)", weight="bold", fontsize=8, va="top")
    n = len(rows)
    t = [i * 0.05 for i in range(int(kill / 0.05) + 1)]
    rate = [1000 if int(x // rx.BURST_PHASE) % 2 else 100 for x in t]
    top = n + 0.15
    bx_.fill_between(t, top, [top + 0.9 * r / 1000 for r in rate], step="post",
                     color=LBLUE, ec=BLUE, lw=0.7)
    bx_.text(-0.8, top + 0.45, "update rate\n(100 / 1000 /s)", ha="right", va="center", fontsize=5.8)
    for i, (label, col, syncs, lost, gen, pct) in enumerate(rows):
        yy = n - 1 - i + 0.5
        last = max(s for s in syncs if s <= kill)
        bx_.axhspan(yy - 0.38, yy + 0.38, xmin=0, xmax=1, color=LGREY, zorder=0)
        bx_.vlines(syncs, yy - 0.3, yy + 0.3, color=col, lw=0.45 if len(syncs) > 60 else 1.2)
        bx_.fill_between([last, kill], yy - 0.38, yy + 0.38, color=LRED, ec=RED, lw=0.6,
                         zorder=1)
        bx_.text(-0.8, yy, label, ha="right", va="center", fontsize=5.9, color=col, weight="bold")
        bx_.text(kill + 0.8, yy, f"lost {lost:,} of {gen:,}\n= {pct:.2f} %", va="center",
                 fontsize=5.7, color=RED if pct > 5 else "black")
    bx_.axvline(kill, color=RED, lw=1.0, ls="--")
    bx_.text(kill, top + 1.15, f"pod kill at {kill:.1f} s ", color=RED, ha="right", fontsize=5.8)
    bx_.set_xlim(0, kill + 0.3)
    bx_.set_ylim(0, top + 1.4)
    bx_.set_yticks([])
    for s in ("left", "right", "top"):
        bx_.spines[s].set_visible(False)
    bx_.set_xlabel("time since pod start (s); ticks = completed syncs; shaded = unreplicated window at the kill",
                   fontsize=5.8)
    bx_.tick_params(labelsize=5.8)
    save(fig, out, "fig_architecture", copy_to)


# ---------------------------------------------------------------------------
def fig_setup(d, out, copy_to):
    cal = d["calibration"]
    fig, ax = canvas(7.16, 2.75)
    # testbed (left)
    ax.text(17.5, 26.6, "(a) Testbed: k3d + Chaos Mesh", ha="center", va="center",
            weight="bold", fontsize=7, color=GREY)
    ax.add_patch(FancyBboxPatch((1.0, 9.6), 33.0, 13.6, boxstyle="round,pad=0,rounding_size=0.8",
                                fc="white", ec=BLUE, ls="--", lw=0.8))
    ax.text(17.5, 22.5, "Pod primary-node (k3d agent)", ha="center", va="top", fontsize=6, color=BLUE)
    box(ax, 2.5, 15.6, 13.6, 5.2, "app_fixed.py\nsteady | burst | ramp", title="state-generator",
        fc=LBLUE, ec=BLUE, fs=5.8)
    box(ax, 18.9, 15.6, 13.6, 5.2, "adaptive_sync_fixed.py\nPOLICY, SAFETY", title="sync-agent",
        fc=NAVY, ec=NAVY, tc="white", fs=5.8)
    box(ax, 2.5, 10.6, 13.6, 3.6, "state_journal.log", fc=LGREY, ec=GREY, fs=5.8)
    box(ax, 18.9, 10.6, 13.6, 3.6, "synced_state.log\n+ sync_log.jsonl", fc=LTEAL, ec=TEAL, fs=5.8)
    arrow(ax, (9.3, 15.6), (9.3, 14.2), color=BLUE)
    arrow(ax, (16.1, 12.4), (18.9, 12.4), color=BLUE)
    arrow(ax, (25.7, 15.6), (25.7, 14.2), color=NAVY, ls="--")
    ax.text(23.5, 8.6, "PVC shared-data, 1 Gi, local-path", ha="center", fontsize=5.8, color=GREY)
    box(ax, 3.0, 1.6, 16.0, 4.8, "PodChaos pod-kill @every 120 s", title="Chaos Mesh 2.8.4",
        fc=LRED, ec=RED, fs=5.8)
    arrow(ax, (11.0, 6.4), (11.0, 9.6), color=RED)
    ax.text(33.0, 3.9, "analyze_loss.py:\nloss per kill", ha="right", va="center", fontsize=5.6,
            color=GREY, style="italic")

    # emulation pipeline (right)
    ax.text(53.3, 26.6, "(b) Calibrated trace-driven emulation (run_all_experiments.py)",
            ha="center", va="center", weight="bold", fontsize=7, color=GREY)
    stages = [
        ("Stage 0", "measure real copy cost\n" f"{cal['c0_s']*1e3:.2f} ms + {cal['s_per_mb']*1e3:.2f} ms/MB",
         LPURPLE, PURPLE),
        ("Stage 1", "static sweep B0/B1\n8 intervals x 3 workloads", LBLUE, BLUE),
        ("Stage 2", "B3, B4, v1, v2,\nproposed, post hoc", NAVY, NAVY),
        ("Stage 3", "paired stats, 10 seeds\nexact Wilcoxon, Holm", LTEAL, TEAL),
        ("Stage 4", "real-copy validation\nagainst the model", LORANGE, ORANGE),
    ]
    sw, sh = 11.4, 7.4
    pos = [(37.0, 15.8), (48.4, 15.8), (59.8, 15.8), (48.4, 4.2), (59.8, 4.2)]
    for i, ((t, b, fc, ec), (x, y)) in enumerate(zip(stages, pos)):
        box(ax, x, y, sw - 0.8, sh, b, title=t, fc=fc, ec=ec, tc="white" if fc == NAVY else "black",
            fs=5.4)
    arrow(ax, (47.6, 19.5), (48.4, 19.5))
    arrow(ax, (59.0, 19.5), (59.8, 19.5))
    poly(ax, [(65.1, 15.8), (65.1, 13.9), (53.7, 13.9), (53.7, 11.6)])
    arrow(ax, (59.0, 7.9), (59.8, 7.9))
    box(ax, 37.0, 4.2, 10.6, 7.4, "complete_experimental\n_results.json\nsummary.md\nfigures",
        title="Outputs", fc=LGREY, ec=GREY, fs=5.6)
    arrow(ax, (48.4, 7.9), (47.6, 7.9), color=GREY)
    # link
    arrow(ax, (34.0, 18.2), (37.0, 18.2), color=GREY, ls=":")
    ax.text(35.5, 19.0, "same\nlogic", ha="center", va="bottom", fontsize=5.3, color=GREY)
    ax.text(53.3, 1.4, "seeded pod lifetimes U[90, 150] s, 5 kills per episode, 50 kills per arm",
            ha="center", fontsize=5.6, color=GREY, style="italic")
    save(fig, out, "fig_setup", copy_to)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results")
    ap.add_argument("--copy-to", default=None)
    a = ap.parse_args()
    d = json.load(open(os.path.join(a.results, "complete_experimental_results.json")))
    fig_workflow(d, a.results, a.copy_to)
    fig_architecture(d, a.results, a.copy_to)
    fig_setup(d, a.results, a.copy_to)


if __name__ == "__main__":
    main()
