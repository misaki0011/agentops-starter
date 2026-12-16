"""Add a run record to the dashboard site and copy the page into it.

    python dashboard/publish.py --run evals/run.json --site _site

Site layout (what GitHub Pages serves from the gh-pages branch):
    index.html            the dashboard page (copied from dashboard/index.html)
    data/index.json       one summary per run, oldest first (drives chart + table)
    data/runs/<id>.json   full record per run (questions, scores, traces)

Publishing the same run id again replaces it, so re-runs are safe.
"""
import argparse
import json
import shutil
from pathlib import Path

HERE = Path(__file__).parent
SUMMARY_KEYS = ["id", "time", "commit", "commit_message", "note", "provider", "model", "judge_model",
                "run_url", "evaluators", "metrics", "totals"]


def publish(run_path: Path, site: Path) -> int:
    run = json.loads(run_path.read_text(encoding="utf-8"))
    runs_dir = site / "data" / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    (runs_dir / f"{run['id']}.json").write_text(json.dumps(run, ensure_ascii=False),
                                                encoding="utf-8")

    index_path = site / "data" / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else []
    index = [r for r in index if r["id"] != run["id"]]
    index.append({k: run.get(k) for k in SUMMARY_KEYS})
    index.sort(key=lambda r: r["time"])
    index_path.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")

    shutil.copy(HERE / "index.html", site / "index.html")
    (site / ".nojekyll").touch()  # serve files as-is
    return len(index)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", default="evals/run.json")
    ap.add_argument("--site", default="_site")
    args = ap.parse_args()
    n = publish(Path(args.run), Path(args.site))
    print(f"Published to {args.site}: {n} run(s) in history")


if __name__ == "__main__":
    main()
