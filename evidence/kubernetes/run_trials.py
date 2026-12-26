"""Measure replica-backed recovery on a dedicated Kubernetes test cluster."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--context", required=True)
parser.add_argument("--repo", type=Path, required=True)
parser.add_argument("--trials", type=int, default=5)
parser.add_argument("--method", choices=("chaos-mesh", "api-delete"), default="chaos-mesh")
parser.add_argument("--docker-container", help="Use kubectl inside a dedicated k3s server container")
args = parser.parse_args()
here = Path(__file__).resolve().parent
kubectl = (["docker", "exec", "-i", args.docker_container, "k3s", "kubectl"]
           if args.docker_container else ["kubectl", "--context", args.context])

def run(*argv, body=None, timeout=30):
    return subprocess.run(kubectl + list(argv), input=body, text=True,
                          capture_output=True, check=True, timeout=timeout).stdout

def resource(api, kind, name, **fields):
    return {"apiVersion": api, "kind": kind, "metadata": {"name": name}, **fields}

def apply(ns, obj):
    run("-n", ns, "apply", "-f", "-", body=json.dumps(obj))

def current_pod(ns, old_uid=None):
    pods = json.loads(run("-n", ns, "get", "pods", "-l", "app=edge-primary", "-o", "json"))
    for pod in pods["items"]:
        meta = pod["metadata"]
        statuses = pod["status"].get("containerStatuses", [])
        if (meta["uid"] != old_uid and not meta.get("deletionTimestamp")
                and len(statuses) == 2 and all(c["ready"] for c in statuses)):
            return pod

def get_record(ns, pod, container, deadline):
    while time.monotonic() < deadline:
        try:
            log = run("-n", ns, "logs", pod, "-c", container, timeout=10)
            if log.strip():
                return json.loads(log.splitlines()[0])
        except (subprocess.SubprocessError, ValueError):
            pass
        time.sleep(.25)
    raise TimeoutError(f"No {container} record from {pod}")

def configure(ns, interval):
    run("create", "namespace", ns)
    source = (args.repo / "app_fixed.py").read_text(encoding="utf-8")
    source = source.replace("while True:", "first = True\n        while True:", 1)
    anchor = "            time.sleep(1.0 / target_rate(now))"
    assert anchor in source
    source = source.replace(anchor, "            if first:\n"
                            "                print(json.dumps({'seq': seq, 'ts': now}), flush=True)\n"
                            "                first = False\n" + anchor)
    scripts = {"app_fixed.py": source,
               "adaptive_sync_fixed.py": (args.repo / "adaptive_sync_fixed.py").read_text(encoding="utf-8"),
               "restore.py": (here / "restore.py").read_text(encoding="utf-8")}
    apply(ns, resource("v1", "ConfigMap", "trial-scripts", data=scripts))
    apply(ns, resource("v1", "PersistentVolumeClaim", "shared-data", spec={
        "accessModes": ["ReadWriteOnce"], "resources": {"requests": {"storage": "1Gi"}}}))
    mounts = [{"name": "shared-storage", "mountPath": "/data"},
              {"name": "scripts", "mountPath": "/scripts", "readOnly": True}]
    def container(name, script, env):
        return {"name": name, "image": "python:3.9-slim",
                "command": ["python", "-Bu", "/scripts/" + script], "volumeMounts": mounts,
                "env": [{"name": key, "value": value} for key, value in env.items()]}
    labels = {"app": "edge-primary"}
    sync_env = {"SYNC_FILE": "/data/synced_state.log", "SYNC_MODE": "static" if interval else "adaptive"}
    if interval:
        sync_env["STATIC_INTERVAL"] = str(interval)
    apply(ns, resource("apps/v1", "Deployment", "primary-node", spec={
        "replicas": 1, "strategy": {"type": "Recreate"}, "selector": {"matchLabels": labels},
        "template": {"metadata": {"labels": labels}, "spec": {
            "volumes": [{"name": "shared-storage", "persistentVolumeClaim": {"claimName": "shared-data"}},
                        {"name": "scripts", "configMap": {"name": "trial-scripts"}}],
            "initContainers": [container("restore", "restore.py", {})],
            "containers": [container("state-generator", "app_fixed.py", {"PROFILE": "steady"}),
                           container("sync-agent", "adaptive_sync_fixed.py", sync_env)]}}}))
    run("-n", ns, "rollout", "status", "deploy/primary-node", "--timeout=180s", timeout=185)

def trial(ns, number):
    old = current_pod(ns)["metadata"]
    name = f"kill-{number}"
    start = time.monotonic()
    submitted_at = datetime.now(timezone.utc).isoformat()
    if args.method == "chaos-mesh":
        apply(ns, resource("chaos-mesh.org/v1alpha1", "PodChaos", name, spec={
            "action": "pod-kill", "mode": "one",
            "selector": {"pods": {ns: [old["name"]]}}}))
    else:
        run("-n", ns, "delete", "pod", old["name"], "--grace-period=1", "--wait=false")
    result = {"arm": ns, "trial": number, "submitted_at": submitted_at, "old_pod": old["name"],
              "old_uid": old["uid"], "method": args.method, "timeout_s": 60, "success": False}
    deadline = start + result["timeout_s"]
    try:
        while time.monotonic() < deadline:
            pod = current_pod(ns, old["uid"])
            if pod:
                meta = pod["metadata"]
                first = get_record(ns, meta["name"], "state-generator", deadline)
                restore = get_record(ns, meta["name"], "restore", deadline)
                saved, before = restore["saved"], restore["old"]
                result.update(new_pod=meta["name"], new_uid=meta["uid"], first=first,
                              restored=saved, last_primary=before,
                              write_gap_ms=(first["ts"] - before["ts"]) * 1000,
                              observed_ms=(time.monotonic() - start) * 1000,
                              lost_updates=before["seq"] - saved["seq"])
                if args.method == "chaos-mesh":
                    status = json.loads(run("-n", ns, "get", "podchaos", name, "-o", "json"))["status"]
                    result["chaos_status"] = status
                result["success"] = (result["observed_ms"] <= 60000
                                     and first["seq"] == saved["seq"] + 1
                                     and result["write_gap_ms"] > 0
                                     and result["lost_updates"] >= 0)
                break
            time.sleep(.3)
    except (TimeoutError, subprocess.SubprocessError) as error:
        result["error"] = str(error)
    return result

if args.method == "chaos-mesh":
    run("get", "crd", "podchaos.chaos-mesh.org")
# Each namespace has a distinct persistent volume.
for namespace, interval in [("odt-b0-recovery", 30), ("odt-adaptive-recovery", None)]:
    if args.method == "api-delete":
        namespace += "-api"
    configure(namespace, interval)
    for index in range(1, args.trials + 1):
        time.sleep(33 + 3 * index if interval else 8 + index)
        result = trial(namespace, index)
        with (here / f"pod_trials_{args.method}.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(result) + "\n")
        print(json.dumps({k: v for k,v in result.items() if k != "chaos_status"}), flush=True)
        if not result["success"]:
            run("-n", namespace, "rollout", "status", "deploy/primary-node",
                "--timeout=90s", timeout=95)
