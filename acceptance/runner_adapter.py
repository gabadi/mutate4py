#!/usr/bin/env python3
"""Persistent runner adapter for gherkin-mutator."""

import json
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor


def _default_timeout_s() -> float:
    return float(os.environ.get("RUNNER_TIMEOUT", "300"))


def _parse_timeout_ns(s: str) -> float:
    m = re.match(r"^(\d+(?:\.\d+)?)(s|ms|m)$", s or "")
    if not m:
        return _default_timeout_s()
    val = float(m.group(1))
    unit = m.group(2)
    if unit == "ms":
        return val / 1000
    if unit == "m":
        return val * 60
    return val


def _run_job(job: dict) -> dict:
    job_id = job.get("id", "?")
    feature_json = job.get("feature_json", "")
    generated_dir = job.get("generated_dir", "")
    timeout_s = _parse_timeout_ns(job.get("timeout", ""))

    feature_stem = _stem_from_feature_json(feature_json, generated_dir)
    entrypoint = os.path.join(generated_dir, f"{feature_stem}_acceptance.py")

    if not os.path.isfile(entrypoint):
        return {
            "id": job_id,
            "outcome": "infrastructure_error",
            "output": "",
            "error": f"entrypoint not found: {entrypoint}",
            "duration": 0,
        }

    env = os.environ.copy()
    env["APS_FEATURE_JSON"] = feature_json

    start = time.monotonic()
    try:
        result = subprocess.run(
            [sys.executable, entrypoint],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            env=env,
        )
        elapsed_ns = int((time.monotonic() - start) * 1_000_000_000)
        combined = result.stdout + result.stderr
        if result.returncode == 0:
            outcome = "test_success"
        else:
            outcome = "test_failure"
        return {
            "id": job_id,
            "outcome": outcome,
            "output": combined,
            "error": "",
            "duration": elapsed_ns,
        }
    except subprocess.TimeoutExpired:
        elapsed_ns = int((time.monotonic() - start) * 1_000_000_000)
        return {
            "id": job_id,
            "outcome": "infrastructure_error",
            "output": "",
            "error": f"timed out after {timeout_s}s",
            "duration": elapsed_ns,
        }
    except Exception as exc:
        elapsed_ns = int((time.monotonic() - start) * 1_000_000_000)
        return {
            "id": job_id,
            "outcome": "infrastructure_error",
            "output": "",
            "error": str(exc),
            "duration": elapsed_ns,
        }


def _stem_from_feature_json(feature_json: str, generated_dir: str = "") -> str:
    """Derive acceptance entrypoint stem from the mutated feature JSON path."""
    feature_name = None
    try:
        with open(feature_json) as f:
            ir = json.load(f)
        feature_path = ir.get("feature_path", "")
        stem = os.path.basename(feature_path).replace(".feature", "")
        if stem:
            return stem
        feature_name = ir.get("name", "")
    except Exception:
        pass

    if generated_dir:
        metadata_dir = os.path.join(generated_dir, "metadata")
        if os.path.isdir(metadata_dir):
            for meta_file in sorted(os.listdir(metadata_dir)):
                if not meta_file.endswith(".json"):
                    continue
                try:
                    with open(os.path.join(metadata_dir, meta_file)) as f:
                        meta = json.load(f)
                    fp = meta.get("feature_path", "")
                    stem = os.path.basename(fp).replace(".feature", "")
                    if not stem:
                        continue
                    ir_path = meta.get("ir_path", "")
                    if feature_name and ir_path and os.path.isfile(ir_path):
                        with open(ir_path) as f:
                            parsed = json.load(f)
                        if parsed.get("name", "") == feature_name:
                            return stem
                    elif stem and not feature_name:
                        return stem
                except Exception:
                    pass

    return "site-discovery"


def main():
    workers = int(os.environ.get("RUNNER_WORKERS", "4"))
    lock = threading.Lock()

    def _write(result: dict) -> None:
        with lock:
            sys.stdout.write(json.dumps(result) + "\n")
            sys.stdout.flush()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                job = json.loads(line)
            except json.JSONDecodeError as e:
                _write(
                    {
                        "id": "?",
                        "outcome": "infrastructure_error",
                        "output": "",
                        "error": f"bad JSON: {e}",
                        "duration": 0,
                    }
                )
                continue
            pool.submit(lambda j=job: _write(_run_job(j)))


if __name__ == "__main__":
    main()
