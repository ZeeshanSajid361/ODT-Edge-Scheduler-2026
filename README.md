# When to Sync? Adaptive Replication for Operational Digital Twins under CPU Constraints

![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![Dependencies](https://img.shields.io/badge/core%20dependencies-stdlib%20only-brightgreen)
![Kubernetes](https://img.shields.io/badge/testbed-k3d%20%2B%20Chaos%20Mesh-326ce5)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

Code, testbed manifests, experiment harness and results for the paper

> **When to Sync? Adaptive Replication for Operational Digital Twins under CPU Constraints**
>
> **Authors:** Hanzlah Mehmood, Zeeshan Sajid, Basharat Hussain, Muhammad Arshad Islam, and Farhan Aadil
> **Supervisor:** Basharat Hussain
> **Corresponding author:** Farhan Aadil
> Department of Computer Science, FAST-NUCES Islamabad, Pakistan

---

## Contents

1. [Overview](#overview)
2. [Base paper, gap and contribution](#base-paper-gap-and-contribution)
3. [Architecture](#architecture)
4. [Experimental setup](#experimental-setup)
5. [Results](#results)
6. [Revision experiments](#revision-experiments)
7. [Repository structure](#repository-structure)
8. [Reproducing the results](#reproducing-the-results)
9. [Citation](#citation)

---

## Overview

An Operational Digital Twin (ODT) is a live standby that replicates the state of an edge node and takes over when that node fails. The **synchronization interval** couples two costs. Replicating often costs CPU on the shared edge node. Replicating rarely leaves state unreplicated, and that state is lost at failover.

This project treats the interval as the decision variable of a constrained optimization problem. It implements a **two-tier controller**: a square-root-law policy (Young/Daly) plus a virtual-queue CPU safety layer. The controller is evaluated against the fixed-schedule configuration of the base paper and against stronger static baselines.

<p align="center">
  <img src="results/fig_workflow.png" width="100%" alt="Research workflow: base paper, reproduction, formulation, controller, evaluation, findings">
</p>

## Base paper, gap and contribution

| | |
|---|---|
| **Base paper** | M. Neagu, C. M. Serban, A. Hangan, G. Sebestyen, *Digital Twins at the Edge: A High-Availability Framework for Resilient Data Processing in IoT Sensor Networks*, Future Internet 18(3):137, 2026, [doi:10.3390/fi18030137](https://doi.org/10.3390/fi18030137). No code or data was released; its fixed-schedule replication (30 s window) is re-implemented here. |
| **Theoretical base** | Young (1974) and Daly (2006), optimal checkpoint interval. |
| **Gap** | The replication interval is a static operator setting, although its cost depends on update rate, copy cost and failure hazard. |
| **Contribution** | A deployable two-tier controller (`adaptive_sync_fixed.py`), a calibrated and reproducible evaluation harness, and a transparent statistical comparison. |

## Architecture

<p align="center">
  <img src="results/fig_architecture.png" width="100%" alt="Two-tier controller architecture and a worked example of one pod life">
</p>

**(a)** The primary node copies its state to the ODT standby every Δ<sub>t</sub>. The base paper fixes Δ at 30 s; here, a scheduler picks Δ<sub>t</sub> at every step from telemetry (EWMA update rate, measured copy time and a virtual queue), the square-root policy and the CPU safety layer.
**(b)** One pod life on the burst workload, killed at 52.3 s, using the same controller code and the calibrated copy cost. The base paper's 30 s schedule loses 88 % of that life's state, the best static interval 9 %, and the proposed controller 0.45 %.

## Experimental setup

<p align="center">
  <img src="results/fig_setup.png" width="100%" alt="k3d and Chaos Mesh testbed, and the calibrated emulation pipeline">
</p>

- **(a) Testbed:** a k3d cluster with Chaos Mesh pod-kill every 120 s. A single kill under the static 30 s baseline (B0) lost **14.77 %** of state (1,511 of 10,231 updates).
- **(b) Calibrated trace-driven emulation:** the full factorial study, which replays the exact control logic of the deployed agent.
  - Calibration: the cost of every sync is **measured** on the host by a microbenchmark of the real copy: c(S) = 1.608 ms + 1.169 ms/MB, R² = 0.993.
  - Design: kill times are drawn from U[90, 150] s, with 5 kills per episode, 10 paired seeds and 50 kills per arm.
  - Validation: a subset is re-run with real file copies.

The original Chaos Mesh evaluation measured loss. The revision adds a separate Kubernetes pod-replacement experiment, described below.

## Results

Emulation results; each value is the median over 10 paired seeds. J = 0.5 · sync CPU (% of one core) + 0.5 · median loss at failover (%). Full tables are in [`results/summary.md`](results/summary.md).

| Arm | Steady loss / CPU / J | Burst loss / CPU / J | Ramp loss / CPU / J |
|---|---|---|---|
| B0 static 30 s (base paper) | 12.12 / 0.04 / 6.08 | 7.69 / 0.17 / 3.93 | 9.43 / 0.13 / 4.78 |
| B2 oracle best static (1 / 5 / 2.5 s) | 0.385 / 0.99 / **0.695** | 0.643 / 0.93 / **0.746** | 0.951 / 1.39 / **1.205** |
| B3 closed-form static | 0.216 / 1.96 / 1.097 | 0.045 / 14.84 / 7.441 | 0.197 / 11.53 / 5.880 |
| B4 threshold heuristic | 0.476 / 1.00 / 0.732 | 0.125 / 16.52 / 8.328 | 0.155 / 19.12 / 9.637 |
| Rate law without safety layer | 0.216 / 1.96 / 1.097 | 0.073 / 18.81 / 9.433 | 0.139 / 16.07 / 8.125 |
| **Proposed** (rate law + safety layer) | 0.216 / 1.96 / 1.097 | 0.100 / 6.32 / 3.245 | 0.243 / 5.76 / 3.021 |
| Cost-calibrated, Young form (post hoc) | 0.651 / 0.70 / 0.675 | 0.639 / 1.40 / 1.050 | 1.258 / 1.19 / 1.219 |

<p align="center">
  <img src="results/loss_comparison.png" width="100%" alt="Median state loss and sync CPU per workload">
</p>

<table>
  <tr>
    <td width="50%"><img src="results/ladder_tradeoff_curve.png" alt="Empirical cost J versus static interval"></td>
    <td width="50%"><img src="results/ablation_comparison.png" alt="Ablation on the burst workload"></td>
  </tr>
  <tr>
    <td align="center"><sub>Empirical cost J of the static sweep (solid) and the proposed controller (dashed)</sub></td>
    <td align="center"><sub>Ablation (burst): sync CPU, CPU-budget violations and median loss</sub></td>
  </tr>
</table>

**Key findings**

- **H1, supported.** J is convex in the interval, with interior minima at 1 s, 5 s and 2.5 s.
- **H2, not supported** for the pre-declared controller. Its J is significantly higher than that of the oracle best static interval (Holm-adjusted p = 0.047, Cliff's δ = 1.0). It still lowers failover loss by 44 / 84 / 74 %.
- **Safety layer.** It cuts sync CPU by 66 % and CPU-budget violations from 75.9 % to 0.3 % of control periods (burst).
- **Post-hoc variant.** When loss is measured as a fraction of generated state, the rate cancels and the optimum is Young's √(2·w₁·c / (w₂·λ)). The variant built on it (`POLICY=cost`) narrowed the cost gap without offline tuning. The exploratory comparison did not test equivalence.
- **Atomic writes.** The original v1 agent's non-atomic copy left a truncated replica in 13 of 50 kills (burst), for a pooled loss of 20.1 %.

## Revision experiments

The [revision evidence](evidence/) includes per-episode records, bootstrap intervals, a public sensor arrival trace with attribution, and reproducible scripts. These analyses carry the 1-second steady setting into burst and ramp workloads, sweep the synchronization budget from 10% to 0.5%, and replay 4,554 sensor arrivals.

| Kubernetes recovery policy | Successful trials | Median write gap | Median time to observe recovery |
| --- | ---: | ---: | ---: |
| Static, 30 s | 5/5 | 683 ms | 2,591 ms |
| Adaptive | 5/5 | 608 ms | 2,893 ms |

The follow-up used Kubernetes API pod deletion with a one-second grace period on k3d. A replacement writer had to resume from the saved replica within 60 seconds. The write gap measures the interval between the last update before deletion and the first update after recovery. The host observation includes polling and log retrieval. Client routing and cross-node storage failover were outside the experiment.

- [Reproduce the Kubernetes experiment](evidence/kubernetes/README.txt)
- [Per-trial measurements](evidence/kubernetes/recovery.csv)
- [Raw trial records](evidence/kubernetes/pod_trials_api-delete.jsonl)
- [Confidence intervals and effect sizes](evidence/intervals.csv)

## Repository structure

```
app_fixed.py               state generator (sequence resumption, timestamps, steady | burst | ramp)
adaptive_sync_fixed.py     sync agent: POLICY=rate|cost, SAFETY=1 virtual-queue layer, atomic copy
app.py, adaptive_sync.py   original v1 generator and agent (kept for the ablation)
analyze_loss.py            per-kill loss from state_journal.log + sync_log.jsonl (testbed runs)
run_all_experiments.py     calibration, emulation and statistics -> results/
generate_all_visuals.py    result figures from results/complete_experimental_results.json
generate_diagrams.py       workflow, architecture and setup diagrams
baseline-deploy.yaml       B0: static 30 s, steady workload
static-0.5-deploy.yaml     static 0.5 s arm
adaptive_deploy.yaml       proposed controller (POLICY=rate, SAFETY=1)
fault-injection.yaml       Chaos Mesh pod-kill @every 120s
results/                   JSON results, summary tables, figures and a short testbed log sample
```

## Reproducing the results

### Option A: emulation (Python 3.9+, standard library only)

```bash
python run_all_experiments.py     # ~30 s; writes results/complete_experimental_results.json and results/summary.md
python generate_all_visuals.py    # result figures (needs matplotlib)
python generate_diagrams.py       # diagrams (needs matplotlib)
```

The calibration stage measures copy cost on your own machine, so absolute CPU numbers differ slightly between hosts. The real-copy validation writes about 3.5 GB of temporary files (deleted afterwards); add `--no-validate` to skip it.

### Option B: Kubernetes testbed with Chaos Mesh

```powershell
k3d cluster create edge-testbed --agents 2
helm repo add chaos-mesh https://charts.chaos-mesh.org; helm repo update
kubectl create namespace chaos-mesh --dry-run=client -o yaml | kubectl apply -f -
helm upgrade --install chaos-mesh chaos-mesh/chaos-mesh --namespace chaos-mesh --version 2.8.4 --set chaosDaemon.runtime=containerd --set chaosDaemon.socketPath=/run/k3s/containerd/containerd.sock --set controllerManager.replicaCount=1

kubectl create configmap app-script --from-file=app_fixed.py --dry-run=client -o yaml | kubectl apply -f -
kubectl create configmap adaptive-script --from-file=adaptive_sync_fixed.py --dry-run=client -o yaml | kubectl apply -f -

kubectl apply -f baseline-deploy.yaml      # or static-0.5-deploy.yaml / adaptive_deploy.yaml
kubectl apply -f fault-injection.yaml

$pod = kubectl get pods -l app=edge-primary --field-selector=status.phase=Running -o jsonpath='{.items[0].metadata.name}'
kubectl cp "${pod}:/data/state_journal.log" ./results/state_journal.log -c state-generator
kubectl cp "${pod}:/shared-volume/sync_log.jsonl" ./results/sync_log.jsonl -c sync-agent
python analyze_loss.py results/state_journal.log results/sync_log.jsonl
```

## Citation

```bibtex
@misc{mehmood2026whentosync,
  author       = {Hanzlah Mehmood and Zeeshan Sajid and Basharat Hussain and Muhammad Arshad Islam and Farhan Aadil},
  title        = {When to Sync? Adaptive Replication for Operational Digital Twins under CPU Constraints},
  howpublished = {\url{https://github.com/ZeeshanSajid361/ODT-Edge-Scheduler-2026}},
  note         = {FAST-NUCES Islamabad; supervised by Basharat Hussain},
  year         = {2026}
}
```

## License

MIT, see [LICENSE](LICENSE).
