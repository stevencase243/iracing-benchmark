"""Run a benchmark or sweep from the command line as a job of its own, so it keeps going (and puts the settings
back, and saves its results) when the window or remote session that started it goes away.

    python -m irbench.jobs start --sweep research --screen mine --scene daytona-night-rain-v1
    python -m irbench.jobs list
    python -m irbench.jobs show <id>        (status and the end of its log)

Each job has %LOCALAPPDATA%\\irbench\\jobs\\<id>.json (what it runs, pid, start, end, exit code) and <id>.log.
The job is started outside the starter's Windows job object (breakaway, or through WMI where breakaway isn't
allowed), so closing the starter doesn't close it."""
import ctypes
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from .engine import APPDATA

JOBS = APPDATA / "jobs"
NO_WINDOW = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
SOURCE = Path(__file__).resolve().parent.parent      # the folder holding the irbench package


def _write(job):
    JOBS.mkdir(parents=True, exist_ok=True)
    tmp = JOBS / f"{job['id']}.json.tmp"
    tmp.write_text(json.dumps(job, indent=1))
    tmp.replace(JOBS / f"{job['id']}.json")


def load(job_id):
    return json.loads((JOBS / f"{job_id}.json").read_text())


def alive(pid):
    if not pid:
        return False
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(h)
    return code.value == 259


def state(job):
    if job.get("ended"):
        return "done" if job.get("exit_code") == 0 else f"ended with code {job.get('exit_code')}"
    return "running" if alive(job.get("pid")) else "stopped without finishing"


def _spawn(cmd):
    """Start cmd outside this process's job object; returns its pid."""
    try:
        return subprocess.Popen(cmd, cwd=str(SOURCE), creationflags=NO_WINDOW | subprocess.CREATE_BREAKAWAY_FROM_JOB,
                                stdin=subprocess.DEVNULL, close_fds=True).pid
    except OSError:
        pass            # this job doesn't allow breakaway: ask WMI to start it (its parent is then WMI's host)
    line = subprocess.list2cmdline(cmd).replace("'", "''")
    ps = (f"$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments "
          f"@{{CommandLine = '{line}'; CurrentDirectory = '{str(SOURCE).replace(chr(39), chr(39) * 2)}'}}; "
          "if ($r.ReturnValue -ne 0) { exit 1 }; $r.ProcessId")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                         creationflags=subprocess.CREATE_NO_WINDOW, timeout=60)
    if out.returncode != 0 or not out.stdout.strip().isdigit():
        raise OSError(f"Couldn't start the job: {out.stderr.strip() or out.stdout.strip()}")
    return int(out.stdout.strip())


def start(args, module="irbench"):
    """Start `python -m irbench <args>` as a job; returns {id, log, runner_pid}. The job writes its own record
    (a sandboxed starter's files may not be visible to it, so nothing is handed over in files)."""
    job_id = f"{datetime.now():%Y-%m-%d_%H%M%S}"
    pid = _spawn([sys.executable, "-u", "-m", "irbench.jobs", "_run", job_id, module, *args])
    return {"id": job_id, "log": str(JOBS / f"{job_id}.log"), "runner_pid": pid}


def _run(job_id, module, args):
    """Inside the job: run the benchmark, logging everything, and note how it ended."""
    job = {"id": job_id, "module": module, "args": list(args), "started": datetime.now().isoformat(timespec="seconds"),
           "log": str(JOBS / f"{job_id}.log"), "runner_pid": os.getpid()}
    _write(job)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "IRBENCH_JOB": job_id}
    with open(job["log"], "a", encoding="utf-8") as log:
        p = subprocess.Popen([sys.executable, "-u", "-m", module, *job["args"]], cwd=str(SOURCE), env=env,
                             stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        job["pid"] = p.pid
        _write(job)
        code = p.wait()
    job.update(ended=datetime.now().isoformat(timespec="seconds"), exit_code=code)
    _write(job)
    return code


def all_jobs():
    if not JOBS.exists():
        return []
    out = []
    for f in sorted(JOBS.glob("*.json"), reverse=True):
        try:
            out.append(json.loads(f.read_text()))
        except (OSError, ValueError):
            continue
    return out


def tail(job, lines=15):
    try:
        return Path(job["log"]).read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]
    except OSError:
        return []


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd == "start":
        job = start(rest)
        print(f"Started job {job['id']}: python -m irbench {' '.join(rest)}\nLog: {job['log']}\n"
              f"Check it with: python -m irbench.jobs show {job['id']}")
        return 0
    if cmd == "start-module":
        job = start(rest[1:], module=rest[0])
        print(f"Started job {job['id']}: python -m {rest[0]} ...\nCheck it with: python -m irbench.jobs show {job['id']}")
        return 0
    if cmd == "_run":
        return _run(rest[0], rest[1], rest[2:])
    if cmd == "list":
        for j in all_jobs():
            print(f"{j['id']}  {state(j):26}  {' '.join(j['args'])}")
        return 0
    if cmd == "show":
        j = load(rest[0]) if rest else (all_jobs() or [None])[0]
        if not j:
            print("No jobs yet.")
            return 1
        print(f"{j['id']}: {state(j)} (started {j['started']}{', ended ' + j['ended'] if j.get('ended') else ''})")
        print("\n".join(tail(j)))
        return 0
    print(f"Unknown command {cmd!r}. Use start, list or show.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
