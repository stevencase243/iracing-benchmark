"""Run several benchmark jobs one after another, as one job, waiting first for any job already running:

    python -m irbench.jobs start-module irbench.queue '[["irbench", "--sweep", "full", ...], ["irbench.batch", "{...}"]]'

Each entry is [module, args...]. A step that fails doesn't stop the next one (each run puts the settings back on
its own), but a step that leaves the settings unrestored does."""
import json
import os
import subprocess
import sys
import time

from . import engine, jobs


def main(argv):
    steps = json.loads(argv[0])
    me = os.environ.get("IRBENCH_JOB", "~")
    while True:                       # one at a time on the sim: wait for jobs started before this queue
        busy = [j for j in jobs.all_jobs() if j["id"] < me and not j.get("ended") and jobs.alive(j.get("pid"))]
        if not busy:
            break
        print(f"waiting for job {busy[0]['id']} to finish...", flush=True)
        time.sleep(30)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    for i, (module, *args) in enumerate(steps, 1):
        print(f"##### step {i}/{len(steps)}: python -m {module} {' '.join(args)[:120]}  {time.strftime('%H:%M:%S')}",
              flush=True)
        code = subprocess.call([sys.executable, "-u", "-m", module, *args], env=env, stdin=subprocess.DEVNULL)
        print(f"##### step {i} ended with code {code}  {time.strftime('%H:%M:%S')}", flush=True)
        if engine.MARKER.exists() or engine.unrestored():
            print("##### settings weren't put back: stopping the queue", flush=True)
            return 1
    print("##### queue done", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
