Kubernetes replica-backed recovery

The JSONL stores raw per-trial client observations and before/after journal records. The CSV contains the corresponding flat measurements. The JSON summary gives median, minimum and maximum in that order. Each arm has its own namespace and local-path PVC.

Run from the repository root against a dedicated, unused k3d context:
python evidence/kubernetes/run_trials.py --context k3d-odt-paper-recovery --repo . --method api-delete

This creates two namespaces, each with one Deployment and PVC. The API method terminates only a pod from the matching trial namespace. Use a fresh cluster or fresh namespaces and a new output directory for independent runs.
