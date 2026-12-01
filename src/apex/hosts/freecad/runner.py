"""Host side of the detached FreeCAD worker: find freecadcmd, run a job, return its JSON result."""
import glob
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import List, Optional

WORKER = Path(__file__).with_name("worker.py")
PLUGIN_PATH = Path(__file__).resolve().parents[4] / "plugins" / "freecad" / "Cangi"


class FreeCADUnavailable(RuntimeError):
    pass


def find_freecadcmd() -> Optional[List[str]]:
    """Command prefix for freecadcmd.

    APEX_FREECAD may name freecadcmd or a FreeCAD AppImage. Otherwise PATH is searched, then
    AppImages under ~/Applications.
    """
    configured = os.environ.get("APEX_FREECAD")
    candidates = [configured] if configured else []
    for name in ("freecadcmd", "FreeCADCmd"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    candidates += sorted(glob.glob(os.path.expanduser("~/Applications/**/FreeCAD*.AppImage"),
                                   recursive=True), reverse=True)
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            if c.endswith(".AppImage"):
                return [c, "--appimage-extract-and-run", "freecadcmd"]
            return [c]
    return None


def run_job(job: dict, timeout_s: float = 120.0, command: Optional[List[str]] = None) -> dict:
    command = command or find_freecadcmd()
    if not command:
        raise FreeCADUnavailable("freecadcmd not found; set APEX_FREECAD to freecadcmd or a FreeCAD AppImage")
    with tempfile.TemporaryDirectory(prefix="apex-fc-") as tmp:
        job_path, result_path = os.path.join(tmp, "job.json"), os.path.join(tmp, "result.json")
        with open(job_path, "w") as f:
            json.dump(job, f)
        env = dict(os.environ, APEX_JOB=job_path, APEX_RESULT=result_path,
                   APEX_PLUGIN_PATH=str(PLUGIN_PATH))
        t0 = time.perf_counter()
        try:
            proc = subprocess.run(command + [str(WORKER)], env=env, cwd=tmp, capture_output=True,
                                  text=True, timeout=timeout_s)
        except subprocess.TimeoutExpired as exc:
            raise FreeCADUnavailable("freecadcmd timed out after %.0f s" % timeout_s) from exc
        if not os.path.exists(result_path):
            tail = (proc.stdout + proc.stderr)[-800:]
            raise FreeCADUnavailable("worker produced no result (exit %s): %s" % (proc.returncode, tail))
        with open(result_path) as f:
            result = json.load(f)
        result["process_elapsed_s"] = time.perf_counter() - t0
        return result
