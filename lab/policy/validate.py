"""Deterministic validator and resolver for the team-forecast policy (EPEX META, docs/DESIGN.md section 1b).

The policy file lab/policy/active.json says how the nightly run builds the issued team forecast A from the members it
has already computed. This module is the only way the live run may read it:

    resolve(day)  ->  (policy, provenance)

returns the policy in force for delivery day D: the newest valid policy whose first_delivery_day <= D, else the
previous valid policy from lab/policy/history/, else the built-in champion policy. Every tier-1 lever is typed and
bounded here; changing a bound, a constant or a rule in this file changes A itself (A_VERSION) and is a tier-2 change
that needs the owner's yes (section 1b).

Standard library only, so the live run can import it from any of the lab's environments.

CLI:
    python lab/policy/validate.py                       # validate lab/policy/active.json against the history
    python lab/policy/validate.py --file X.json         # validate a candidate (against history entries before it)
    python lab/policy/validate.py --resolve 2026-12-15  # print the policy in force for delivery day D and its provenance
    python lab/policy/validate.py --chain               # validate every history entry against its predecessors
Exit code 0 = valid (or resolved), 1 = invalid.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ACTIVE = os.path.join(HERE, "active.json")
HISTORY = os.path.join(HERE, "history")

# ---- constants of A (changing any of these is a tier-2 change and starts a new A record) -----------------------------
SCHEMA_VERSION = 1
A_VERSION = 2                      # charter + validator + meta-procedure version; section 1b "Identity of A"
# A1: D = 2026-12-10..12-14 (never departed from the champion). A2: from D = 2026-12-15 (charter amended 2026-12-13).
WINDOWS = ("00-06", "06-10", "10-16", "16-21", "21-24")   # local (Berlin) clock hours of D, section 5
WINDOW_HOURS = {"00-06": (0, 6), "06-10": (6, 10), "10-16": (10, 16), "16-21": (16, 21), "21-24": (21, 24)}
MEMBERS = ("trees", "timestral", "market", "blend")
# sources the team forecast may draw on. upstream and naive are frozen comparators and never part of A.
SOURCES = ("champion", "app", "matched", "matchedifs", "tuned")
SWITCHABLE = ("matched", "matchedifs", "tuned")           # registered shadows the policy may switch on or off
ALWAYS_ON = ("champion", "app")                           # plus the comparators upstream and naive, outside the policy
# First delivery day of each source's forward record at the 00:00 Berlin gate. A source can carry weight only after
# MIN_RECORD_DAYS of record at this gate. First D issued by the midnight run: 2026-12-10 (confirmed by the coordinator).
MIDNIGHT_GATE_FIRST_D = date(2026, 12, 10)
RECORD_START = {"champion": MIDNIGHT_GATE_FIRST_D, "app": MIDNIGHT_GATE_FIRST_D, "matched": MIDNIGHT_GATE_FIRST_D,
                "matchedifs": MIDNIGHT_GATE_FIRST_D, "tuned": None}   # tuned: from its params_since (see below)
MIN_RECORD_DAYS = 28
# rate limits on the window weights, as total variation distance TV(w, w') = 0.5 * sum |w_k - w'_k| per window
MAX_TV_PER_CHANGE = 0.05           # against the previous policy
MAX_TV_28D = 0.10                  # against the policy in force 28 days before first_delivery_day
RATE_WINDOW_DAYS = 28
MIN_DAYS_BETWEEN_POLICIES = 6      # one decision a week; a reversion to the champion policy is exempt
SUM_TOL = 1e-6
WEIGHT_GRID = 0.005                # weights are multiples of 0.005 (readable, and no hidden precision)
# the tuned shadow's bounded parameters (tier 1 lever, not yet implemented in the live run: see TUNED_IMPLEMENTED)
TUNED_IMPLEMENTED = False
TUNED_DEFAULT = {"rl_variant": "matched", "train_days": 540, "timestral_context": 8192}
TUNED_BOUNDS = {"rl_variant": ("base", "matched", "matchedifs"),        # enumerated
                "train_days": (360, 720, 30),                           # min, max, step (days of training history)
                "timestral_context": (4096, 6144, 8192)}                # enumerated (quarter hours)
# The scorer must score the issued team forecast itself before A may differ from the champion (section 1b). On since
# lab main 94fd727 (2026-12-08): score_live.py scores team_forecast_<D>.csv (team_blend, policy_id in scores.csv).
TEAM_SCORED = True
TOP_KEYS = {"schema_version", "a_version", "policy_id", "first_delivery_day", "team", "shadows", "tuned", "log_ref",
            "note"}
POLICY_ID = re.compile(r"^\d{4}-\d{2}-\d{2}(-[a-z0-9]+)?$")


def champion_policy() -> dict:
    """The built-in fallback and the initial policy: the team forecast is the frozen champion's blend."""
    return {"schema_version": SCHEMA_VERSION, "a_version": A_VERSION, "policy_id": "builtin-champion",
            "first_delivery_day": "2026-12-01",
            "team": {w: {"champion.blend": 1.0} for w in WINDOWS},
            "shadows": {"matched": True, "matchedifs": True, "tuned": False},
            "tuned": dict(TUNED_DEFAULT), "log_ref": "docs/DESIGN.md#1b", "note": "built-in champion policy"}


def canonical(p: dict) -> str:
    return json.dumps(p, sort_keys=True, separators=(",", ":"))


def policy_hash(p: dict) -> str:
    return hashlib.sha256(canonical(p).encode()).hexdigest()


def _d(s) -> date:
    return date.fromisoformat(str(s))


def is_champion_weights(p: dict) -> bool:
    return all(p["team"][w] == {"champion.blend": 1.0} for w in WINDOWS)


def tv(a: dict, b: dict) -> float:
    keys = set(a) | set(b)
    return 0.5 * sum(abs(a.get(k, 0.0) - b.get(k, 0.0)) for k in keys)


def effective_weights(window: dict) -> dict:
    """Expand x.blend into thirds of x's members, so that champion.blend and the thirds of champion are the same
    forecast for the rate limit."""
    out: dict[str, float] = {}
    for k, v in window.items():
        src, mem = k.split(".")
        if mem == "blend":
            for m in ("trees", "timestral", "market"):
                out[f"{src}.{m}"] = out.get(f"{src}.{m}", 0.0) + v / 3
        else:
            out[k] = out.get(k, 0.0) + v
    return out


# ---- history -------------------------------------------------------------------------------------------------------
def load_history(hdir: str = HISTORY) -> list[dict]:
    """All history entries, sorted by first_delivery_day then policy_id. Unreadable files are skipped (and reported
    by --chain)."""
    out = []
    if not os.path.isdir(hdir):
        return out
    for fn in sorted(os.listdir(hdir)):
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(hdir, fn)) as f:
                p = json.load(f)
            p["_file"] = fn
            out.append(p)
        except (OSError, ValueError):
            continue
    out.sort(key=lambda p: (str(p.get("first_delivery_day")), str(p.get("policy_id"))))
    return out


def _strip(p: dict) -> dict:
    return {k: v for k, v in p.items() if not k.startswith("_")}


def in_force(history: list[dict], d: date) -> dict | None:
    """The newest entry with first_delivery_day <= d (history assumed valid), else None."""
    best = None
    for p in history:
        try:
            if _d(p["first_delivery_day"]) <= d:
                best = p
        except (KeyError, ValueError):
            continue
    return best


# ---- validation ------------------------------------------------------------------------------------------------------
def check_syntax(p, historic: bool = False) -> list[str]:
    """historic=True: a history entry, which may carry an earlier a_version (1..A_VERSION)."""
    e: list[str] = []
    if not isinstance(p, dict):
        return ["policy is not a JSON object"]
    keys = {k for k in p if not k.startswith("_")}
    if keys - TOP_KEYS:
        e.append(f"unknown keys: {sorted(keys - TOP_KEYS)}")
    for k in ("schema_version", "a_version", "policy_id", "first_delivery_day", "team", "shadows", "tuned", "log_ref"):
        if k not in p:
            e.append(f"missing key: {k}")
    if e:
        return e
    if p["schema_version"] != SCHEMA_VERSION:
        e.append(f"schema_version {p['schema_version']!r} != {SCHEMA_VERSION}")
    ok_versions = range(1, A_VERSION + 1) if historic else (A_VERSION,)
    if isinstance(p["a_version"], bool) or p["a_version"] not in ok_versions:
        e.append(f"a_version {p['a_version']!r} != {A_VERSION} (a new A needs a tier-2 change of this validator)")
    if not (isinstance(p["policy_id"], str) and POLICY_ID.match(p["policy_id"])):
        e.append("policy_id must be YYYY-MM-DD or YYYY-MM-DD-suffix")
    try:
        _d(p["first_delivery_day"])
    except ValueError:
        e.append("first_delivery_day is not an ISO date")
    if not isinstance(p["log_ref"], str) or not (p["log_ref"].startswith("docs/META_LOG.md")
                                                 or p["policy_id"] == "builtin-champion"):
        e.append("log_ref must point into docs/META_LOG.md")
    if "note" in p and not isinstance(p["note"], str):
        e.append("note must be a string")
    # team weights
    t = p["team"]
    if not isinstance(t, dict) or set(t) != set(WINDOWS):
        e.append(f"team must have exactly the windows {list(WINDOWS)}")
    else:
        for w in WINDOWS:
            ww = t[w]
            if not isinstance(ww, dict) or not ww:
                e.append(f"team[{w}] must be a non-empty object")
                continue
            for k, v in ww.items():
                parts = k.split(".")
                if len(parts) != 2 or parts[0] not in SOURCES or parts[1] not in MEMBERS:
                    e.append(f"team[{w}]: unknown component {k!r} (allowed: <{'|'.join(SOURCES)}>.<{'|'.join(MEMBERS)}>)")
                    continue
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                    e.append(f"team[{w}][{k}] is not a finite number")
                    continue
                if v <= 0 or v > 1:
                    e.append(f"team[{w}][{k}] = {v} outside (0, 1] (omit zero weights)")
                if abs(v / WEIGHT_GRID - round(v / WEIGHT_GRID)) > 1e-6:
                    e.append(f"team[{w}][{k}] = {v} is not a multiple of {WEIGHT_GRID}")
            s = sum(v for v in ww.values() if isinstance(v, (int, float)) and not isinstance(v, bool))
            if abs(s - 1.0) > SUM_TOL:
                e.append(f"team[{w}] weights sum to {s}, not 1")
    # shadows
    sh = p["shadows"]
    if not isinstance(sh, dict) or set(sh) != set(SWITCHABLE) or not all(isinstance(v, bool) for v in sh.values()):
        e.append(f"shadows must give a boolean for exactly {list(SWITCHABLE)}")
    # tuned parameters
    tu = p["tuned"]
    if not isinstance(tu, dict) or set(tu) != set(TUNED_DEFAULT):
        e.append(f"tuned must give exactly {sorted(TUNED_DEFAULT)}")
    else:
        if tu["rl_variant"] not in TUNED_BOUNDS["rl_variant"]:
            e.append(f"tuned.rl_variant {tu['rl_variant']!r} not in {TUNED_BOUNDS['rl_variant']}")
        lo, hi, st = TUNED_BOUNDS["train_days"]
        td = tu["train_days"]
        if isinstance(td, bool) or not isinstance(td, int) or not lo <= td <= hi or (td - lo) % st:
            e.append(f"tuned.train_days {td!r} not an integer in [{lo}, {hi}] on a {st}-day grid")
        if tu["timestral_context"] not in TUNED_BOUNDS["timestral_context"] or isinstance(tu["timestral_context"], bool):
            e.append(f"tuned.timestral_context {tu['timestral_context']!r} not in {TUNED_BOUNDS['timestral_context']}")
    return e


def tuned_params_since(p: dict, history: list[dict]) -> date:
    """First delivery day from which the tuned shadow has run, switched on, with p's parameters without a break."""
    since = _d(p["first_delivery_day"])
    for h in sorted(history, key=lambda x: str(x["first_delivery_day"]), reverse=True):
        if _d(h["first_delivery_day"]) >= _d(p["first_delivery_day"]):
            continue
        if h.get("tuned") == p["tuned"] and h.get("shadows", {}).get("tuned"):
            since = _d(h["first_delivery_day"])
        else:
            break
    return since


def shadow_on_since(src: str, p: dict, history: list[dict]) -> date:
    """First delivery day from which shadow src has been on without a break, up to p."""
    since = _d(p["first_delivery_day"])
    for h in sorted(history, key=lambda x: str(x["first_delivery_day"]), reverse=True):
        if _d(h["first_delivery_day"]) >= _d(p["first_delivery_day"]):
            continue
        if h.get("shadows", {}).get(src, False):
            since = _d(h["first_delivery_day"])
        else:
            return since
    return RECORD_START.get(src) or since   # on in every earlier entry: on since its record started


def check_against_history(p: dict, history: list[dict]) -> list[str]:
    """Bounds that depend on earlier policies: rate limits, record length, cadence. history = valid earlier entries
    (entries with first_delivery_day >= p's, or with p's policy_id, are ignored)."""
    e: list[str] = []
    D = _d(p["first_delivery_day"])
    hist = [h for h in history if h.get("policy_id") != p["policy_id"] and _d(h["first_delivery_day"]) < D]
    prev = in_force(hist, D - timedelta(days=1)) or champion_policy()
    back = in_force(hist, D - timedelta(days=RATE_WINDOW_DAYS)) or (hist[0] if hist else champion_policy())
    revert = is_champion_weights(p)
    # cadence
    if hist and not revert and (D - _d(prev["first_delivery_day"])).days < MIN_DAYS_BETWEEN_POLICIES:
        e.append(f"first_delivery_day {D} is less than {MIN_DAYS_BETWEEN_POLICIES} days after the previous policy "
                 f"({prev['first_delivery_day']})")
    # shadows and the tuned lever
    if p["shadows"]["tuned"] and not TUNED_IMPLEMENTED:
        e.append("the tuned shadow is not implemented in the live run yet (TUNED_IMPLEMENTED = False)")
    if not TUNED_IMPLEMENTED and p["tuned"] != TUNED_DEFAULT:
        e.append(f"tuned parameters must stay at their defaults {TUNED_DEFAULT} until the tuned shadow is implemented")
    if not TEAM_SCORED and not revert:
        e.append("the scorer does not score the issued team forecast yet (TEAM_SCORED = False): only the champion "
                 "policy is accepted")
    # weights: sources must be on and have a long enough record
    used = {k.split(".")[0] for w in WINDOWS for k in p["team"][w]}
    for src in sorted(used):
        if src in SWITCHABLE and not p["shadows"][src]:
            e.append(f"{src} carries weight but is switched off")
            continue
        if src == "champion":
            continue
        start = RECORD_START.get(src)
        if src in SWITCHABLE:
            on = tuned_params_since(p, hist) if src == "tuned" else shadow_on_since(src, p, hist)
            start = max(start, on) if start else on
        if (D - start).days < MIN_RECORD_DAYS:
            e.append(f"{src} carries weight with {(D - start).days} days of record at the midnight gate "
                     f"(record from {start}); at least {MIN_RECORD_DAYS} are needed")
    # rate limits (a reversion to the champion policy is always allowed)
    if not revert:
        for w in WINDOWS:
            new = effective_weights(p["team"][w])
            d1 = tv(new, effective_weights(prev["team"][w]))
            d28 = tv(new, effective_weights(back["team"][w]))
            if d1 > MAX_TV_PER_CHANGE + 1e-9:
                e.append(f"team[{w}] moves {d1:.3f} (total variation) from the previous policy {prev['policy_id']}; "
                         f"limit {MAX_TV_PER_CHANGE}")
            if d28 > MAX_TV_28D + 1e-9:
                e.append(f"team[{w}] moves {d28:.3f} from the policy in force {RATE_WINDOW_DAYS} days earlier "
                         f"({back['policy_id']}); limit {MAX_TV_28D}")
    return e


def validate(p, history: list[dict] | None = None) -> list[str]:
    """All errors of policy p against the (valid) history; [] means valid."""
    e = check_syntax(p)
    if e:
        return e
    return check_against_history(p, history if history is not None else valid_history())


def valid_history(hdir: str = HISTORY) -> list[dict]:
    """History entries that each validate against the valid entries before them (the chain), in order."""
    ok: list[dict] = []
    for h in load_history(hdir):
        if not check_syntax(_strip(h), historic=True) and not check_against_history(_strip(h), ok):
            ok.append(h)
    return ok


def resolve(day: date, active: str = ACTIVE, hdir: str = HISTORY) -> tuple[dict, dict]:
    """The policy in force for delivery day `day`, with provenance. Never raises on bad policy files."""
    hist = valid_history(hdir)
    prov = {"day": str(day), "validator_a_version": A_VERSION, "errors": []}
    try:
        with open(active) as f:
            p = json.load(f)
        errs = validate(p, hist)
    except (OSError, ValueError) as ex:
        p, errs = None, [f"active.json unreadable: {ex}"]
    if p is not None and not errs and _d(p["first_delivery_day"]) <= day:
        if not any(h.get("policy_id") == p["policy_id"] and _strip(h) == p for h in hist):
            prov["warning"] = "active.json has no identical history entry"
        prov |= {"source": "active", "policy_id": p["policy_id"]}
        return p, prov | {"sha256": policy_hash(p)}
    if errs:
        prov["errors"] = errs
    elif p is not None:
        prov["note"] = f"active.json starts on {p['first_delivery_day']}, after {day}"
    h = in_force(hist, day)
    if h is not None:
        q = _strip(h)
        prov |= {"source": "history" if not errs else "fallback:previous", "policy_id": q["policy_id"],
                 "file": h["_file"]}
        return q, prov | {"sha256": policy_hash(q)}
    q = champion_policy()
    prov |= {"source": "fallback:champion", "policy_id": q["policy_id"]}
    return q, prov | {"sha256": policy_hash(q)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", default=ACTIVE)
    ap.add_argument("--history", default=HISTORY)
    ap.add_argument("--resolve", metavar="D", help="delivery day D: print the policy in force and its provenance")
    ap.add_argument("--chain", action="store_true", help="validate every history entry against its predecessors")
    a = ap.parse_args()
    if a.resolve:
        p, prov = resolve(_d(a.resolve), a.file, a.history)
        print(json.dumps({"policy": p, "provenance": prov}, indent=1, sort_keys=True))
        return 0
    if a.chain:
        ok: list[dict] = []
        bad = 0
        for h in load_history(a.history):
            e = check_syntax(_strip(h), historic=True) or check_against_history(_strip(h), ok)
            print(f"{h['_file']}: {'valid' if not e else 'INVALID: ' + '; '.join(e)}")
            if e:
                bad += 1
            else:
                ok.append(h)
        return 1 if bad else 0
    with open(a.file) as f:
        p = json.load(f)
    e = validate(p, valid_history(a.history))
    if e:
        print("INVALID:\n- " + "\n- ".join(e))
        return 1
    print(f"valid: policy {p['policy_id']} from D = {p['first_delivery_day']}, sha256 {policy_hash(p)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
