"""Small helpers shared by the live scripts: atomic writes, error text that is safe to log, paths relative to $LAB_SP,
and process-group handling for child processes.

Nothing here changes a forecast: the helpers only decide how logs and state files are written and how children are
stopped.
"""
import os
import re
import signal
import subprocess

# credentials that may sit in a URL or a header inside an exception text
SECRET_RE = re.compile(r"(securityToken|access_token|token|api[_-]?key|apikey|Authorization)(\s*[=:]\s*(Bearer\s+)?)"
                       r"[^&\s\"',;)>]+", re.IGNORECASE)
SAFE_RE = re.compile(r"[^A-Za-z0-9 .:_/=*-]")   # what survives into a log line


def _key_strings(sp):
    """the ENTSO-E key (never printed), so that it can be removed from any text; empty if there is none"""
    try:
        return [ln.strip() for ln in open(f"{sp}/entsoe/key") if len(ln.strip()) >= 8]
    except OSError:
        return []


def redact(text: str, sp: str = None) -> str:
    text = SECRET_RE.sub(lambda m: f"{m.group(1)}=***", str(text))
    for k in _key_strings(sp) if sp else []:
        text = text.replace(k, "***")
    return text


def clean_err(x, n: int = 300, sp: str = None) -> str:
    """exception (or text) -> one log-safe line: class name, redacted message, whitelisted characters, length cap"""
    s = f"{type(x).__name__}: {x}" if isinstance(x, BaseException) else str(x)
    s = SAFE_RE.sub(" ", redact(s, sp))
    return re.sub(r"\s+", " ", s).strip()[:n]


def rel(path, sp: str) -> str:
    """a path under the scratch directory as $LAB_SP/..., so that logs and notes carry no machine-specific path"""
    p = str(path)
    root = os.path.realpath(sp)
    if p == root:
        return "$LAB_SP"
    if p.startswith(root + os.sep):
        return "$LAB_SP/" + p[len(root) + 1:]
    return p


def atomic_write(path: str, data, mode: str = "w"):
    """write to a temporary file in the same directory, then os.replace: readers see the old or the new file, never half"""
    tmp = f"{path}.{os.getpid()}.tmp"   # *.tmp: skipped by the store snapshot (live_fetch.py)
    try:
        with open(tmp, mode) as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def kill_group(p: subprocess.Popen, grace: float = 2.0):
    """stop a child started with start_new_session=True and everything it started: SIGTERM to its process group, then
    SIGKILL after `grace` seconds"""
    try:
        os.killpg(p.pid, signal.SIGTERM)
        try:
            p.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            pass
        os.killpg(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
