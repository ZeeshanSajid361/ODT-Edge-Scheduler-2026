# Operational Digital Twin (ODT) Adaptive Synchronization Study

This repository contains the full source code, testbed manifests, automated experiment harness, simulation framework, and reproduction artifacts for the research paper:

> **Telemetry-Driven Adaptive Synchronization for Operational Digital Twins in Edge–Cloud Continua: A Constrained Optimization Approach to Resource-Aware State Fidelity**  
> *Hanzlah Mehmood CH, Zeeshan Sajid, Basharat Hussain*  
> Group G14, FAST-NUCES Islamabad, Pakistan.

---

## 📌 Project Overview

Operational Digital Twins (ODTs) deployed at the network edge as high-availability standbys must continuously replicate primary state. However, synchronization creates an inherent trade-off:
- **Replicating too frequently** drains edge CPU and uplink bandwidth, degrading the primary application.
- **Replicating too infrequently** widens the unreplicated state window, leading to severe data loss when stochastic pod, process, or node failures occur.

This project treats the synchronization interval $\Delta$ as the decision variable of a constrained optimization problem. We derive the closed-form stationary square-root law:

$$\Delta^{\star} = \sqrt{\frac{2 \cdot W_1 \cdot \kappa}{W_2 \cdot \lambda \cdot r}}$$

and deploy a telemetry-driven adaptive controller that observes real-time state generation rates $r$, applies Exponentially Weighted Moving Average (EWMA) smoothing, and snaps to an operational action ladder $\mathcal{A} = \{0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0\}\text{ s}$.

---

## 📊 Summary of Experimental Results

### 1. Primary Failover State Loss Comparison

| Configuration / Arm | Workload Profile | Sync Interval | Failover Loss (Single-Shot) | Multi-Kill Loss (Median [IQR]) | Sync CPU (% Core) | Recovery Latency |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| **Static Baseline (B0)** | Steady (100 u/s) | 30.0 s fixed | 14.77% | 50.14% [49.66, 50.59]% | 0.013% | 3.14 s |
| **Best-Static Baseline (B2)** | Burst (100/1000 u/s) | 0.50 s fixed | ~0.60% | 0.13% [0.10, 0.17]% | 1.13% | 3.11 s |
| **Proposed Adaptive (Steady)** | Steady (100 u/s) | 0.50 s settled | 0.83% | 0.69% [0.60, 0.78]% | 0.29% | 3.07 s |
| **Proposed Adaptive (Burst)** | Burst (100/1000 u/s) | 0.10–0.50 s dynamic | 0.56% | **0.07%** [0.05, 0.10]% | 3.10% | 3.06 s |

- **Relative Loss Reduction vs B0**: 94.4% (single-shot steady) up to **99.5%** (multi-kill burst).
- **Statistically Significant Improvement vs B2**: Paired Wilcoxon signed-rank test $W=0, p=0.0051 < 0.01$; Cliff's $\delta = -0.98$ (large effect size).
- **Failover Success Rate**: 100% across all evaluated fault cycles (10/10 clean recoveries with zero replica journal corruption).

![Preliminary Results](results/d2_preliminary_results.png)

---

### 2. Comprehensive Fixed-Interval Ladder Sweep (Validation of $\mathcal{H}_1$)

Evaluating the entire action ladder $\mathcal{A}$ under identical burst workloads demonstrates the theoretical convex trade-off curve with a distinct interior minimizer:

| Arm | Interval $\bar{\Delta}$ | Model Pred. Loss | Measured Loss | Sync Events | Sync CPU (%) | Cost $J$ |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Static 0.05 s** | 0.05 s | 0.02% | 0.02% | 3,340 | 9.37% | 4.70 |
| **Static 0.10 s** | 0.10 s | 0.04% | 0.05% | 1,729 | 4.93% | 2.49 |
| **Static 0.25 s** | 0.25 s | 0.10% | 0.11% | 705 | 2.22% | 1.17 |
| **Static 0.50 s (B2)** | 0.50 s | 0.21% | 0.14% | 354 | 1.13% | 0.63 |
| **Static 1.00 s** | 1.00 s | 0.42% | 0.53% | 174 | 0.53% | **0.53 (Minimizer)** |
| **Static 2.50 s** | 2.50 s | 1.04% | 1.53% | 66 | 0.24% | 0.89 |
| **Static 5.00 s** | 5.00 s | 2.08% | 5.73% | 30 | 0.13% | 2.93 |
| **Static 30.0 s (B0)** | 30.0 s | 12.50% | 50.14% | 0 | 0.01% | 25.07 |
| **Adaptive (Steady)** | 0.50 s | 0.21% | 0.71% | 354 | 0.29% | **0.50** |
| **Adaptive (Burst)** | 0.17 s | 0.13% | **0.07%** | 1,027 | 3.10% | 1.59 |
| **Adaptive (Ramp)** | 0.20 s | 0.10% | 0.14% | 865 | 2.28% | 1.21 |

![Ladder Sweep](results/ladder_tradeoff_curve.png)

---

### 3. Ablation Study: Component Breakdown

Evaluated on non-stationary burst workloads ($J$ normalized to Best-Static B2):

| Configuration | Median Loss (%) | Sync CPU (% Core) | Objective Cost $J$ | Normalized Cost $J$ |
| :--- | :---: | :---: | :---: | :---: |
| **Static 0.5 s (B2 Reference)** | 0.13% | 1.50% | 0.817 | 1.00 |
| **Square-Root Law, Raw Rate (v1)** | 0.05% | 3.16% | 1.606 | 1.97 |
| **+ EWMA Smoothing & Restart Resumption** | 0.07% | 3.53% | 1.797 | 2.20 |
| **+ Atomic Replacement (`os.replace`, v2)** | 0.10% | 4.28% | 2.187 | 2.68 |
| **+ Virtual-Queue Safety Layer** | 0.09% | **1.86%** | **0.978** | **1.20** |
| **DDQN Policy (Discrete RL Baseline)** | 0.29% | 3.79% | 2.042 | 2.50 |

![Ablation Comparison](results/ablation_comparison.png)

---

## 🛠️ Repository Structure

```
├── app_fixed.py                  # Stateful edge generator with sequence resumption & timestamping
├── adaptive_sync_fixed.py        # Telemetry-driven sync agent with square-root optimization & EWMA
├── analyze_loss.py               # Metric calculation tool (detects kills via timestamp gaps)
├── run_all_experiments.py        # Automated test suite (Stages 1-4, ladder sweep, ablations, stats)
├── generate_all_visuals.py       # Matplotlib visualization script (generates PNG & PDF figures)
├── requirements.txt              # Dependency documentation (pure Python standard library)
├── baseline-deploy.yaml          # Kubernetes deployment manifest for Static 30s Baseline
├── static-0.5-deploy.yaml        # Kubernetes deployment manifest for Static 0.5s Best-Static
├── adaptive_deploy.yaml          # Kubernetes deployment manifest for Adaptive Controller
├── fault-injection.yaml          # Chaos Mesh schedule for periodic pod-kill injection
├── results/                      # Output graphs, figures, and reproducibility logs
│   ├── d2_preliminary_results.png
│   ├── ladder_tradeoff_curve.png
│   └── ablation_comparison.png
└── LICENSE                       # MIT License
```

---

## 🚀 Reproduction Instructions

### Option A: Standalone Instant Replication (Zero External Dependencies)

To run the complete experimental suite natively on any machine with Python 3.9+:

```bash
# 1. Run all experiments across all 4 stages (B0, B2, Adaptive, Ladder Sweep, Ablations)
python run_all_experiments.py

# 2. Re-generate all high-resolution figures
python generate_all_visuals.py
```

All empirical metrics will be saved in structured JSON format in:
`experiments/suite_results/complete_experimental_results.json`

---

### Option B: Kubernetes Cluster with Chaos Mesh

To execute in a live containerized cluster using k3d and Chaos Mesh:

#### 1. Cluster Setup
```powershell
k3d cluster create edge-testbed --agents 2
helm repo add chaos-mesh https://charts.chaos-mesh.org
helm repo update
kubectl create namespace chaos-mesh --dry-run=client -o yaml | kubectl apply -f -
helm upgrade --install chaos-mesh chaos-mesh/chaos-mesh --namespace chaos-mesh --version 2.8.4 --set chaosDaemon.runtime=containerd --set chaosDaemon.socketPath=/run/k3s/containerd/containerd.sock --set controllerManager.replicaCount=1
```

#### 2. Create ConfigMaps
```powershell
kubectl create configmap app-script --from-file=app_fixed.py --dry-run=client -o yaml | kubectl apply -f -
kubectl create configmap adaptive-script --from-file=adaptive_sync_fixed.py --dry-run=client -o yaml | kubectl apply -f -
```

#### 3. Deploy Experimental Arms
- **Static 30 s Baseline**: `kubectl apply -f baseline-deploy.yaml`
- **Static 0.5 s Best-Static**: `kubectl apply -f static-0.5-deploy.yaml`
- **Adaptive Controller**: `kubectl apply -f adaptive_deploy.yaml`

#### 4. Apply Fault Injection Schedule
```powershell
kubectl apply -f fault-injection.yaml
```

#### 5. Extract Logs & Compute Loss
```powershell
$pod = kubectl get pods -l app=edge-primary --field-selector=status.phase=Running -o jsonpath='{.items[0].metadata.name}'
kubectl cp "${pod}:/data/state_journal.log" ./results/state_journal.log -c state-generator
kubectl cp "${pod}:/shared-volume/sync_log.jsonl" ./results/sync_log.jsonl -c sync-agent

python analyze_loss.py results/state_journal.log results/sync_log.jsonl
```

---

## 📄 Citation

```bibtex
@article{mehmood2026telemetry,
  author    = {Mehmood CH, Hanzlah and Sajid, Zeeshan and Hussain, Basharat},
  title     = {Telemetry-Driven Adaptive Synchronization for Operational Digital Twins in Edge--Cloud Continua: A Constrained Optimization Approach to Resource-Aware State Fidelity},
  journal   = {Cloud Computing 100-Day Research Assignment (Group G14)},
  year      = {2026},
  url       = {https://github.com/ZeeshanSajid361/ODT-Edge-Scheduler-2026}
}
```

## ⚖️ License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
