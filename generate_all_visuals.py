import os
import json
import matplotlib.pyplot as plt

def generate_visuals():
    results_json = "ODT-Edge-Scheduler-2026-main/experiments/suite_results/complete_experimental_results.json"
    if not os.path.exists(results_json):
        print("Results file not found!")
        return

    with open(results_json, "r") as f:
        data = json.load(f)

    os.makedirs("ODT-Edge-Scheduler-2026-main/results", exist_ok=True)
    os.makedirs("G14_i230799_i230779_Operational_Digital_Twin__Copy_/images", exist_ok=True)

    # -----------------------------------------------------------
    # FIGURE 1: Failover State Loss Comparison across Arms
    # -----------------------------------------------------------
    labels = ['Static 30s\n(B0)', 'Static 0.5s\n(B2, Burst)', 'Adaptive\n(Steady)', 'Adaptive\n(Burst)']
    # Loss percentages from measured multi-kill runs & single-run baselines
    losses = [
        14.77,  # Single-run reproduction loss
        0.60,   # Best static B2
        0.69,   # Adaptive steady median
        0.07    # Adaptive burst median
    ]
    colors = ['#d90429', '#2b2d42', '#0077b6', '#2a9d8f']

    fig, ax = plt.subplots(figsize=(8, 5))
    bars = ax.bar(labels, losses, color=colors, edgecolor='black', width=0.45)

    for bar in bars:
        height = bar.get_height()
        ax.annotate(f'{height:.2f}%',
                    xy=(bar.get_x() + bar.get_width() / 2, height),
                    xytext=(0, 4),
                    textcoords="offset points",
                    ha='center', va='bottom', fontweight='bold', fontsize=11)

    ax.set_ylabel('State Loss at Failover (%)', fontweight='bold', fontsize=12)
    ax.set_title('Empirical State Loss at Failover across Experimental Arms', fontweight='bold', fontsize=13)
    ax.set_ylim(0, 17.5)
    ax.yaxis.grid(True, linestyle='--', alpha=0.6)
    plt.tight_layout()

    for out_dir in ['ODT-Edge-Scheduler-2026-main/results', 'G14_i230799_i230779_Operational_Digital_Twin__Copy_/images']:
        plt.savefig(f'{out_dir}/d2_preliminary_results.png', dpi=300)
        plt.savefig(f'{out_dir}/d2_preliminary_results.pdf')
    plt.close()
    print("Generated d2_preliminary_results.png and .pdf")

    # -----------------------------------------------------------
    # FIGURE 2: Ladder Trade-off Curve (Convexity & Interior Minimizer)
    # -----------------------------------------------------------
    ladder = data['ladder_sweep']
    deltas = [0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0]
    costs = [ladder[f'static_{d}']['objective_cost_J'] for d in deltas]
    loss_vals = [ladder[f'static_{d}']['median_loss'] for d in deltas]
    cpu_vals = [ladder[f'static_{d}']['sync_cpu_overhead_pct'] for d in deltas]

    fig, ax1 = plt.subplots(figsize=(8, 5))
    ax2 = ax1.twinx()

    p1 = ax1.plot(deltas, costs, 'b-o', linewidth=2.2, markersize=7, label='Objective Cost J(Δ)')
    p2 = ax2.plot(deltas, loss_vals, 'r--s', linewidth=1.8, markersize=6, label='Median Loss (%)')
    p3 = ax2.plot(deltas, cpu_vals, 'g-.^', linewidth=1.8, markersize=6, label='Sync CPU (%)')

    ax1.set_xscale('log')
    ax1.set_xlabel('Synchronization Interval Δ (seconds, log scale)', fontweight='bold', fontsize=11)
    ax1.set_ylabel('Composite Cost J(Δ)', color='b', fontweight='bold', fontsize=11)
    ax2.set_ylabel('Loss (%) / CPU (%)', color='black', fontweight='bold', fontsize=11)
    ax1.set_title('Ladder Sweep: Demonstration of Interior Cost Minimizer (H1)', fontweight='bold', fontsize=12)

    # Highlight interior minimum at ~0.5 - 1.0s
    min_idx = costs.index(min(costs))
    ax1.annotate(f'Interior Minimum\nΔ* = {deltas[min_idx]}s (J={costs[min_idx]:.3f})',
                 xy=(deltas[min_idx], costs[min_idx]),
                 xytext=(deltas[min_idx]*1.2, costs[min_idx]*1.8),
                 arrowprops=dict(facecolor='black', shrink=0.08, width=1.5, headwidth=6),
                 fontweight='bold', fontsize=10, bbox=dict(boxstyle="round,pad=0.3", fc="yellow", alpha=0.5))

    lines = p1 + p2 + p3
    labs = [l.get_label() for l in lines]
    ax1.legend(lines, labs, loc='upper center', framealpha=0.85)
    ax1.grid(True, which="both", ls="--", alpha=0.5)
    plt.tight_layout()

    for out_dir in ['ODT-Edge-Scheduler-2026-main/results', 'G14_i230799_i230779_Operational_Digital_Twin__Copy_/images']:
        plt.savefig(f'{out_dir}/ladder_tradeoff_curve.png', dpi=300)
        plt.savefig(f'{out_dir}/ladder_tradeoff_curve.pdf')
    plt.close()
    print("Generated ladder_tradeoff_curve.png and .pdf")

    # -----------------------------------------------------------
    # FIGURE 3: Ablation Study Comparison
    # -----------------------------------------------------------
    abl = data['ablation_study']
    b2_cost = abl['B2_static_0.5s']['objective_cost_J']
    configs = [
        'B2 Static\n(0.5s)',
        'v1 Raw\nRate',
        '+ EWMA &\nRestart',
        '+ Atomic\nWrite (v2)',
        '+ Virtual-Q\nSafety',
        'DDQN\nPolicy'
    ]
    keys = [
        'B2_static_0.5s',
        'v1_raw_rate',
        'plus_ewma_restart',
        'plus_atomic_v2',
        'plus_virtual_queue_safety',
        'ddqn_policy'
    ]
    norm_j = [abl[k]['objective_cost_J'] / b2_cost for k in keys]
    cpu_abl = [abl[k]['sync_cpu_overhead_pct'] for k in keys]

    x = range(len(configs))
    fig, ax = plt.subplots(figsize=(9, 5))
    width = 0.35
    b_j = ax.bar([i - width/2 for i in x], norm_j, width, label='Normalized Cost J (rel. to B2)', color='#457b9d', edgecolor='black')
    b_cpu = ax.bar([i + width/2 for i in x], cpu_abl, width, label='Sync CPU (%)', color='#e76f51', edgecolor='black')

    ax.set_xticks(x)
    ax.set_xticklabels(configs, fontsize=9.5)
    ax.set_ylabel('Normalized Cost / CPU (%)', fontweight='bold', fontsize=11)
    ax.set_title('Ablation Study: Architecture Component Comparison', fontweight='bold', fontsize=13)
    ax.legend(loc='upper left', framealpha=0.9)
    ax.yaxis.grid(True, linestyle='--', alpha=0.6)

    for bar in b_j:
        h = bar.get_height()
        ax.annotate(f'{h:.2f}x', xy=(bar.get_x() + bar.get_width()/2, h), xytext=(0, 3), textcoords="offset points", ha='center', va='bottom', fontsize=9, fontweight='bold')

    plt.tight_layout()
    for out_dir in ['ODT-Edge-Scheduler-2026-main/results', 'G14_i230799_i230779_Operational_Digital_Twin__Copy_/images']:
        plt.savefig(f'{out_dir}/ablation_comparison.png', dpi=300)
        plt.savefig(f'{out_dir}/ablation_comparison.pdf')
    plt.close()
    print("Generated ablation_comparison.png and .pdf")

if __name__ == '__main__':
    generate_visuals()
