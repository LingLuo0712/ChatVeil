"""Synthetic prefill only. Run from repository root on Linux."""
import argparse
import json
import resource
import subprocess
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "docs/evidence"))
from guard import guard

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model")
    args = parser.parse_args()
    for length in (4096, 8192):
        result = subprocess.run(
            ["llama-bench", "--offline", "-m", args.model, "-t", "2",
             "-ngl", "0", "-p", str(length), "-n", "0", "-r", "1",
             "--no-warmup", "-o", "json"],
            capture_output=True, check=True, preexec_fn=guard)
        record, = json.loads(result.stdout)
        assert record["n_prompt"] == length
        print(json.dumps(dict(tokens=length, seconds=record["avg_ns"]/1e9,
                              peak_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)), flush=True)
