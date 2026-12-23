"""Validator for the CF spec registry (docs/research/cf/specs/), modelled on lab/policy/validate.py. Standard library
only. A spec is one JSON file docs/research/cf/specs/<spec_id>.json; docs/research/cf/specs/schema.json documents the
fields. Rules:

  structure   every required key, the right types, enumerations of form / estimator / evidence kinds;
  features    each feature names its source, the publication-time evidence (probe | documented | conservative_lag),
              a reference for that evidence, and `available_by`: the latest local Berlin time, relative to the gate of D
              (D-1 00:00), at which it is published; it must be <= 0 h (strictly before the gate) after its stated
              safety margin;
  protocol    protocol_version equals score.PROTOCOL_VERSION at the code commit; known_lag >= 1;
  freeze      (--freeze-check, needs git) the spec file and code_commit are on origin/main, and the first commit that
              put the spec on origin/main is strictly before the gate of forward.start_day (D-1 00:00 Berlin);
              the spec file is unchanged on origin/main since that commit (amendments need a new spec_id).

CLI:
    python lab/research/cf/decomp/spec_validate.py docs/research/cf/specs/CF-X-001.json [--freeze-check]
    python lab/research/cf/decomp/spec_validate.py --all [--freeze-check]
Exit 0 = valid.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
SPECS = os.path.join(ROOT, "docs", "research", "cf", "specs")
BERLIN = ZoneInfo("Europe/Berlin")
PROTOCOL_VERSION = 1
SPEC_ID = re.compile(r"^CF-(MARKETS|FUEL|REVISIONS|DECOMP|PANEL)-\d{3}$")
FORMS = ("level", "window")
ESTIMATORS = ("lad",)
EVIDENCE = ("probe", "documented", "conservative_lag")
REQUIRED = {"spec_id": str, "title": str, "owner_session": str, "created": str, "protocol_version": int,
            "blend": str, "features": list, "model": dict, "code": dict, "forward": dict, "backtest": dict}
FEATURE_REQ = {"name": str, "source": str, "series": str, "transform": str, "publication": dict}
PUB_REQ = {"evidence": str, "evidence_ref": str, "available_by_h": (int, float), "margin_h": (int, float)}
MODEL_REQ = {"form": str, "estimator": str, "lam": (int, float), "standardise": bool, "window": (int, type(None)),
             "min_train": int, "known_lag": int, "refit": int}
CODE_REQ = {"commit": str, "entrypoint": str}
FORWARD_REQ = {"start_day": str, "n_days": int, "criterion": str}


def _types(obj, req, where, errs):
    for k, t in req.items():
        if k not in obj:
            errs.append(f"{where}: missing '{k}'")
        elif not isinstance(obj[k], t) or (t is int and isinstance(obj[k], bool)):
            errs.append(f"{where}: '{k}' has type {type(obj[k]).__name__}")


def gate_of(d: date) -> datetime:
    """The midnight gate of delivery day D: D-1 00:00 Europe/Berlin."""
    return datetime(d.year, d.month, d.day, tzinfo=BERLIN) - timedelta(days=1)


def validate(spec: dict) -> list[str]:
    errs: list[str] = []
    _types(spec, REQUIRED, "spec", errs)
    if errs:
        return errs
    if not SPEC_ID.match(spec["spec_id"]):
        errs.append(f"spec_id '{spec['spec_id']}' does not match CF-<AREA>-nnn")
    if spec["protocol_version"] != PROTOCOL_VERSION:
        errs.append(f"protocol_version {spec['protocol_version']} != {PROTOCOL_VERSION}")
    names = set()
    if not spec["features"]:
        errs.append("features: empty (an intercept-only model is M0, not a candidate)")
    for i, f in enumerate(spec["features"]):
        w = f"features[{i}]"
        if not isinstance(f, dict):
            errs.append(f"{w}: not an object")
            continue
        _types(f, FEATURE_REQ, w, errs)
        if f.get("name") in names:
            errs.append(f"{w}: duplicate name {f.get('name')}")
        names.add(f.get("name"))
        p = f.get("publication")
        if isinstance(p, dict):
            _types(p, PUB_REQ, f"{w}.publication", errs)
            if p.get("evidence") not in EVIDENCE:
                errs.append(f"{w}.publication.evidence must be one of {EVIDENCE}")
            if isinstance(p.get("available_by_h"), (int, float)) and isinstance(p.get("margin_h"), (int, float)):
                if p["margin_h"] < 0:
                    errs.append(f"{w}.publication.margin_h < 0")
                if p["available_by_h"] + p["margin_h"] >= 0:
                    errs.append(f"{w}: available_by_h + margin_h = {p['available_by_h'] + p['margin_h']} h, "
                                "not strictly before the gate")
            if not str(p.get("evidence_ref", "")).strip():
                errs.append(f"{w}.publication.evidence_ref empty")
    m = spec["model"]
    _types(m, MODEL_REQ, "model", errs)
    if m.get("form") not in FORMS:
        errs.append(f"model.form must be one of {FORMS}")
    if m.get("estimator") not in ESTIMATORS:
        errs.append(f"model.estimator must be one of {ESTIMATORS} (MAE-consistent)")
    if isinstance(m.get("known_lag"), int) and m["known_lag"] < 1:
        errs.append("model.known_lag must be >= 1")
    if isinstance(m.get("lam"), (int, float)) and m["lam"] < 0:
        errs.append("model.lam < 0")
    _types(spec["code"], CODE_REQ, "code", errs)
    if not re.fullmatch(r"[0-9a-f]{40}", str(spec["code"].get("commit", ""))):
        errs.append("code.commit must be a full 40-hex commit id")
    _types(spec["forward"], FORWARD_REQ, "forward", errs)
    try:
        date.fromisoformat(spec["forward"]["start_day"])
        date.fromisoformat(spec["created"])
    except (KeyError, ValueError):
        errs.append("forward.start_day / created must be ISO dates")
    if isinstance(spec["forward"].get("n_days"), int) and spec["forward"]["n_days"] < 28:
        errs.append("forward.n_days < 28 (four 7-day blocks minimum)")
    b = spec["backtest"]
    if "label" not in b or "backtest" not in str(b["label"]).lower():
        errs.append("backtest.label must say 'backtest' (in-sample results are labelled as such)")
    return errs


def _git(*a) -> str:
    return subprocess.run(["git", "-C", ROOT, *a], capture_output=True, text=True, check=True).stdout.strip()


def freeze_check(path: str, spec: dict, ref: str = "origin/main") -> list[str]:
    errs = []
    rel = os.path.relpath(os.path.abspath(path), ROOT)
    try:
        _git("cat-file", "-e", f"{ref}:{rel}")
    except subprocess.CalledProcessError:
        return [f"{rel} is not on {ref}: not frozen"]
    try:
        _git("merge-base", "--is-ancestor", spec["code"]["commit"], ref)
    except subprocess.CalledProcessError:
        errs.append(f"code.commit {spec['code']['commit'][:10]} is not an ancestor of {ref}")
    first = _git("log", ref, "--diff-filter=A", "--format=%H %cI", "--", rel).splitlines()
    if not first:
        return errs + [f"cannot find the commit that added {rel} on {ref}"]
    h, t = first[-1].split()
    frozen = datetime.fromisoformat(t)
    start = date.fromisoformat(spec["forward"]["start_day"])
    if not frozen < gate_of(start):
        errs.append(f"frozen {frozen.isoformat()} is not before the gate of {start} ({gate_of(start).isoformat()})")
    if _git("diff", h, ref, "--", rel):
        errs.append(f"{rel} changed on {ref} after its freeze commit {h[:10]}: amendments need a new spec_id")
    with open(path) as f:
        if json.load(f) != json.loads(_git("show", f"{ref}:{rel}")):
            errs.append(f"{rel} in the working tree differs from {ref}")
    return errs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--freeze-check", action="store_true")
    a = ap.parse_args(argv)
    files = a.files
    if a.all:
        files = sorted(os.path.join(SPECS, f) for f in os.listdir(SPECS)
                       if f.endswith(".json") and f != "schema.json" and not f.startswith("EXAMPLE"))
    bad = 0
    for fn in files:
        with open(fn) as f:
            spec = json.load(f)
        errs = validate(spec)
        if a.freeze_check and not errs:
            errs = freeze_check(fn, spec)
        print(f"{'OK ' if not errs else 'BAD'} {os.path.relpath(fn, ROOT)}")
        for e in errs:
            print(f"    {e}")
        bad += bool(errs)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
