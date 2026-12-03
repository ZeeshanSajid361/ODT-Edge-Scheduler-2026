"""Sync agent (fixed). Drop-in replacement for adaptive_sync.py.

SYNC_MODE=adaptive (default) -> two-tier controller (policy + safety layer)
SYNC_MODE=static             -> fixed STATIC_INTERVAL seconds (use for the 30 s baseline
                                and the static arms, so every arm uses the SAME
                                copy mechanism)

POLICY=rate (default)  -> square-root law driven by the measured state-generation rate
                          (the pre-declared controller of the paper):
                          delta* = sqrt(2 W1 KAPPA / (W2 LAMBDA r))
POLICY=cost            -> post-hoc cost-calibrated variant (Young form): uses the
                          measured duration c of the agent's own last copies,
                          delta* = sqrt(2 W1 c / (W2 LAMBDA))
SAFETY=1 (default)     -> Tier-1 safety layer: project delta onto the CPU-feasible set
                          c / (c + delta) <= RHO_MAX and back off one more rung while the
                          virtual queue Q = max(0, Q + c/period - RHO_MAX) is positive.

Fixes vs original:
  * rate no longer computed from last_seq=0 at start-up (the 4e8 updates/s artefact)
  * a restart (sequence going backwards) is handled instead of producing a bogus rate
  * rate is smoothed (EWMA); journal tail is read from the end, not readlines()
  * copy is atomic (temp file + os.replace) so a kill cannot leave a truncated copy
  * ladder matches the paper: {50,100,250,500,1000,2500,5000} ms
  * each sync is logged to sync_log.jsonl (with its copy duration) so loss at every
    kill can be computed by analyze_loss.py
"""
import json
import math
import os
import shutil
import time

W1 = float(os.getenv("W1", "0.5"))
W2 = float(os.getenv("W2", "0.5"))
KAPPA = float(os.getenv("KAPPA", "0.1"))          # configured, not calibrated
LAMBDA = float(os.getenv("LAMBDA", str(1 / 120)))  # matches the chaos schedule
RHO_MAX = float(os.getenv("RHO_MAX", "0.10"))      # CPU budget, fraction of a core
LADDER = [0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0]
ALPHA = 0.5                                        # EWMA smoothing

MODE = os.getenv("SYNC_MODE", "adaptive")          # adaptive | static
POLICY = os.getenv("POLICY", "rate")               # rate | cost
SAFETY = os.getenv("SAFETY", "1") == "1"
STATIC_INTERVAL = float(os.getenv("STATIC_INTERVAL", "0.5"))

STATE_FILE = os.getenv("STATE_FILE", "/data/state_journal.log")
SYNC_FILE = os.getenv("SYNC_FILE", "/shared-volume/synced_state.log")
SYNC_LOG = os.getenv("SYNC_LOG", os.path.join(os.path.dirname(SYNC_FILE), "sync_log.jsonl"))
TMP_FILE = SYNC_FILE + ".tmp"


def last_seq():
    try:
        with open(STATE_FILE, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 4096))
            for line in reversed(f.read().splitlines()):
                try:
                    return json.loads(line)["seq"]
                except Exception:
                    continue
    except Exception:
        pass
    return 0


def snap(x):
    return min(LADDER, key=lambda a: abs(a - x))


def policy(rate, c_hat):
    if POLICY == "cost":
        return snap(math.sqrt(2 * W1 * c_hat / (W2 * LAMBDA)))
    if rate <= 0:
        return LADDER[-1]
    return snap(math.sqrt((2 * W1 * KAPPA) / (W2 * LAMBDA * rate)))


def safety(delta, c, q):
    i = LADDER.index(delta)
    while i < len(LADDER) - 1 and c / (c + LADDER[i]) > RHO_MAX:
        i += 1
    if q > 0 and i < len(LADDER) - 1:
        i += 1
    return LADDER[i]


def sync_once():
    """Copy the journal to the replica atomically; return the copy duration (s)."""
    seq = last_seq()
    t0 = time.perf_counter()
    try:
        shutil.copyfile(STATE_FILE, TMP_FILE)
        os.replace(TMP_FILE, SYNC_FILE)
        dur = time.perf_counter() - t0
        with open(SYNC_LOG, "a") as f:
            f.write(json.dumps({"ts": time.time(), "seq": seq, "copy_s": round(dur, 6)}) + "\n")
        return dur
    except Exception as e:
        print(f"sync error: {e}", flush=True)
        return time.perf_counter() - t0


def main():
    print(f"Sync agent starting: mode={MODE} policy={POLICY} safety={SAFETY}", flush=True)
    delta = STATIC_INTERVAL if MODE == "static" else 0.5
    prev_seq, prev_t, rate, c_hat, q = last_seq(), time.time(), None, None, 0.0
    while True:
        t_start = time.time()
        c = sync_once()
        c_hat = c if c_hat is None else ALPHA * c + (1 - ALPHA) * c_hat
        time.sleep(delta)
        now, seq = time.time(), last_seq()
        if seq >= prev_seq and now > prev_t:       # seq < prev_seq means the app restarted
            inst = (seq - prev_seq) / (now - prev_t)
            rate = inst if rate is None else ALPHA * inst + (1 - ALPHA) * rate
        prev_seq, prev_t = seq, now
        q = max(0.0, q + c / (now - t_start) - RHO_MAX)   # virtual queue (Tier 1)
        if MODE == "adaptive" and rate is not None:
            delta = policy(rate, c_hat)
            if SAFETY:
                delta = safety(delta, c, q)
        print(f"rate={rate if rate is not None else 0:.1f}/s copy={c*1e3:.1f}ms "
              f"Q={q:.3f} interval={delta}s", flush=True)


if __name__ == "__main__":
    main()
