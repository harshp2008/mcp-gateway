"""What the test scripts share: the PASS/FAIL line and removing a sandbox."""
import shutil
import subprocess
import time


def remove_sandbox(path):
    """Delete a test's throwaway folder, never one that is a mount point."""
    if subprocess.run(["findmnt", path], capture_output=True).returncode != 0:
        shutil.rmtree(path, ignore_errors=True)


def checker(results, cut=None, since=None):
    """A check(name, ok, detail) that records the result in `results` and prints one line.
    `cut` trims a failure's detail (a positive number keeps its start, a negative one its end);
    `since` (a time.time() value) puts the seconds since then on every line."""
    def check(name, ok, detail=""):
        results.append(bool(ok))
        if cut:
            detail = str(detail)[:cut] if cut > 0 else str(detail)[cut:]
        clock = f" [{time.time() - since:5.0f}s]" if since else ""
        print(("PASS" if ok else "FAIL") + clock + " " + name + ("" if ok else f"   [{detail}]"), flush=True)
    return check
