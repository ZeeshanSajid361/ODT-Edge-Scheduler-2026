"""Restore the last atomic replica on pod replacement and report its boundaries."""
import json
import os
from pathlib import Path
import shutil

primary = Path("/data/state_journal.log")
replica = Path("/data/synced_state.log")

def last_record(path):
    with path.open("rb") as stream:
        stream.seek(0, os.SEEK_END)
        stream.seek(max(0, stream.tell() - 4096))
        return json.loads(stream.read().splitlines()[-1])

if primary.exists():
    old, saved = last_record(primary), last_record(replica)
    temp = primary.with_suffix(".restore")
    shutil.copyfile(replica, temp)
    os.replace(temp, primary)
    print(json.dumps({"old": old, "saved": saved}), flush=True)
else:
    print("Initial deployment", flush=True)
