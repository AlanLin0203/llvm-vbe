"""Recompute paired statistics from the public VBE measurements."""
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import median, quantiles
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "measurements"


def require(value, message):
    if not value:
        raise ValueError(message)


def summary(samples, recorded, label):
    require(len(samples) == 12 and all(math.isfinite(x) and x > 0 for x in samples), label)
    q1, mid, q3 = quantiles(samples, n=4, method="inclusive")
    for key, value in (("median", mid), ("q1", q1), ("q3", q3)):
        require(math.isclose(recorded[key], value, rel_tol=1e-12), label + " " + key)
    return f"{mid:.4f} [{q1:.4f}, {q3:.4f}]"


def verify():
    env = (DATA / "environment.txt").read_text()
    digest = re.search(r"VBE.so SHA-256: ([a-f0-9]{64})", env).group(1)
    if len(sys.argv) == 2:
        require(hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest() == digest,
                "supplied plugin differs from the measured binary")
    datasets = set()
    for variant, other in (("manual", "manual"), ("native", "plain"),
                           ("build", "plain"), ("qemu", "qemu")):
        log = json.loads((DATA / f"telemetry-{variant}-O3.json").read_text())
        require(log["plugin_sha256"] == digest and log["optimization"] == "-O3", variant)
        if variant != "build":
            datasets.add((log["request_sha256"], log["expected_sha256"]))
            require(log["requests_per_run"] == 550000, variant)
        if variant in ("native", "manual"):
            hashes = log["output_sha256"]
            require(hashes["vbe"] == log["expected_sha256"] and
                    (hashes[other] == hashes["vbe"]) == (variant == "manual"), variant)
        a, b = ("qemu", "vbe") if other == "qemu" else ("vbe", other)
        ratio = a + "_over_" + b
        for unit in ("wall_seconds", "cpu_seconds", "peak_rss_kib"):
            if unit == "peak_rss_kib" and variant in ("build", "qemu"):
                continue
            stats = log[unit]
            values = {}
            for key in (a, b):
                values[key] = [pair[key][unit] for pair in log["pairs"]]
                summary(values[key], stats[key], variant + " " + key)
            ratios = [x / y for x, y in zip(values[a], values[b])]
            scale = 1000 if unit.endswith("seconds") else 1
            print(variant, unit.replace("seconds", "ms"),
                  *(f"{key}={median(values[key]) * scale:.2f}" for key in (other, "vbe")),
                  ratio, summary(ratios, stats[ratio], variant + " " + unit))
    require(len(datasets) == 1, "different telemetry workloads")
    for opt in ("O2", "O3"):
        log = json.loads((DATA / f"packed-record-{opt}.json").read_text())
        require(log["vbe_plugin_sha256"] == digest and "-" + opt in log["build_flags"], opt)
        require(log["kernel_text"]["vbe"] == log["kernel_text"]["manual"], opt)
        pairs = log["paired_cpu_seconds"]
        for key in ("vbe", "manual"):
            summary([p[key] for p in pairs], log[key + "_cpu_seconds"], key)
        print(opt, "packed VBE/manual",
              summary([p["vbe"] / p["manual"] for p in pairs],
                      log["paired_vbe_to_manual_ratio"], opt))


if __name__ == "__main__":
    verify()
