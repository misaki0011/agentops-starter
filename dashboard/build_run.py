"""Turn one eval run into a dashboard record (run.json).

Reads the eval results written by `python -m evals.run_evals` and the spans
written to TRACE_FILE during that run, and joins them: each test question gets
its answer, tool calls, scores (with the judge's reasons) and its trace.

    python dashboard/build_run.py --results evals/results.json \
        --traces evals/spans.jsonl --out evals/run.json

Run metadata comes from env vars when present (set by GitHub Actions):
GITHUB_SHA, COMMIT_MESSAGE, RUN_NOTE, MODEL_PROVIDER, MODEL_NAME, JUDGE_MODEL_NAME,
GITHUB_RUN_ID, GITHUB_SERVER_URL, GITHUB_REPOSITORY.
"""
import argparse
import json
import os
import subprocess
from collections import defaultdict
from datetime import datetime, timezone

MAX_TEXT = 2000  # keep the published data small


def _clip(value, limit=MAX_TEXT):
    if value is None:
        return None
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + "…"


def _ts(iso: str) -> float:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000


def _git(*args) -> str:
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def load_traces(path: str) -> dict:
    """conversation id -> compact span list for that agent run."""
    if not path or not os.path.exists(path):
        return {}
    by_trace = defaultdict(list)
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                span = json.loads(line)
                by_trace[span["context"]["trace_id"]].append(span)

    traces = {}
    for spans in by_trace.values():
        root = next((s for s in spans if s["name"].startswith("invoke_agent")), None)
        if root is None:
            continue  # e.g. the judge model's own calls during evaluation
        conv_id = root["attributes"].get("gen_ai.conversation.id")
        traces[conv_id] = compact_trace(root, spans)
    return traces


def compact_trace(root: dict, spans: list) -> dict:
    t0 = _ts(root["start_time"])
    by_id = {s["context"]["span_id"]: s for s in spans}

    def depth(span):
        d, parent = 0, span.get("parent_id")
        while parent in by_id:
            d, parent = d + 1, by_id[parent].get("parent_id")
        return d

    out, tokens_in, tokens_out = [], 0, 0
    for s in sorted(spans, key=lambda s: s["start_time"]):
        a = s["attributes"]
        op = a.get("gen_ai.operation.name", "")
        t_in, t_out = a.get("gen_ai.usage.input_tokens"), a.get("gen_ai.usage.output_tokens")
        if op == "chat":
            tokens_in += t_in or 0
            tokens_out += t_out or 0
        out.append({
            "name": s["name"],
            "op": op,
            "depth": depth(s),
            "start_ms": round(_ts(s["start_time"]) - t0, 1),
            "dur_ms": round(_ts(s["end_time"]) - _ts(s["start_time"]), 1),
            "error": s["status"].get("description") if s["status"].get("status_code") == "ERROR" else None,
            "model": a.get("gen_ai.response.model") or a.get("gen_ai.request.model"),
            "tool": a.get("gen_ai.tool.name"),
            "args": _clip(a.get("gen_ai.tool.call.arguments"), 300),
            "result": _clip(a.get("gen_ai.tool.call.result"), 300),
            "tokens_in": t_in,
            "tokens_out": t_out,
        })
    return {"dur_ms": round(_ts(root["end_time"]) - t0, 1), "tokens_in": tokens_in,
            "tokens_out": tokens_out, "spans": out}


def tool_calls(messages) -> list:
    """Tool calls and results from the agent-format transcript in outputs.response."""
    if isinstance(messages, str):
        try:
            messages = json.loads(messages)
        except ValueError:
            return []
    calls, results = [], {}
    for m in messages or []:
        for c in m.get("content") or []:
            if c.get("type") == "tool_call":
                calls.append({"id": c.get("tool_call_id"), "name": c.get("name"),
                              "args": c.get("arguments")})
            elif c.get("type") == "tool_result":
                results[m.get("tool_call_id")] = c.get("tool_result")
    for c in calls:
        c["result"] = _clip(results.pop(c["id"], None), 300)
        c.pop("id")
    return calls


def evaluator_names(rows: list) -> list:
    names = set()
    for row in rows:
        for key in row:
            parts = key.split(".")
            if len(parts) == 3 and parts[0] == "outputs" and parts[2] == f"{parts[1]}_result":
                names.add(parts[1])
    return sorted(names)


def build(results_path: str, traces_path: str) -> dict:
    with open(results_path, encoding="utf-8") as f:
        results = json.load(f)
    rows_in, metrics = results.get("rows", []), results.get("metrics", {})
    evaluators = evaluator_names(rows_in)
    traces = load_traces(traces_path)

    rows = []
    for r in rows_in:
        conv_id = r.get("outputs.conversation_id")
        scores = {}
        for ev in evaluators:
            p = f"outputs.{ev}.{ev}"
            scores[ev] = {"score": r.get(p), "result": r.get(f"{p}_result"),
                          "reason": _clip(r.get(f"{p}_reason"), 1500),
                          "threshold": r.get(f"{p}_threshold")}
        rows.append({"query": r.get("inputs.query"), "answer": _clip(r.get("outputs.final_answer")),
                     "tools": tool_calls(r.get("outputs.response")), "scores": scores,
                     "trace": traces.get(conv_id)})

    summary = {}
    for ev in evaluators:
        vals = [row["scores"][ev]["score"] for row in rows
                if isinstance(row["scores"][ev]["score"], (int, float))]
        passed = [row["scores"][ev]["result"] == "pass" for row in rows
                  if row["scores"][ev]["result"] in ("pass", "fail")]
        summary[ev] = {
            "mean": metrics.get(f"{ev}.{ev}", round(sum(vals) / len(vals), 3) if vals else None),
            "pass_rate": metrics.get(f"{ev}.binary_aggregate",
                                     round(sum(passed) / len(passed), 3) if passed else None),
        }

    traced = [row["trace"] for row in rows if row["trace"]]
    server, repo, run_id = (os.getenv("GITHUB_SERVER_URL"), os.getenv("GITHUB_REPOSITORY"),
                            os.getenv("GITHUB_RUN_ID"))
    now = datetime.now(timezone.utc)
    sha = os.getenv("GITHUB_SHA") or _git("rev-parse", "HEAD")
    return {
        "id": run_id or now.strftime("local-%Y%m%d-%H%M%S"),
        "time": now.isoformat(timespec="seconds"),
        "commit": sha[:7],
        "commit_message": os.getenv("COMMIT_MESSAGE") or _git("log", "-1", "--format=%s"),
        "note": os.getenv("RUN_NOTE") or "",
        "provider": os.getenv("MODEL_PROVIDER", ""),
        "model": os.getenv("MODEL_NAME", ""),
        "judge_model": os.getenv("JUDGE_MODEL_NAME") or os.getenv("MODEL_NAME", ""),
        "run_url": f"{server}/{repo}/actions/runs/{run_id}" if server and repo and run_id else "",
        "evaluators": evaluators,
        "metrics": summary,
        "totals": {
            "questions": len(rows),
            "tool_calls": sum(len(row["tools"]) for row in rows),
            "errors": sum(1 for t in traced for s in t["spans"] if s["error"]),
            "avg_dur_ms": round(sum(t["dur_ms"] for t in traced) / len(traced)) if traced else None,
            "avg_tokens": round(sum(t["tokens_in"] + t["tokens_out"] for t in traced) / len(traced))
            if traced else None,
        },
        "rows": rows,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", default="evals/results.json")
    ap.add_argument("--traces", default="evals/spans.jsonl")
    ap.add_argument("--out", default="evals/run.json")
    args = ap.parse_args()
    run = build(args.results, args.traces)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(run, f, ensure_ascii=False, indent=1)
    print(f"Wrote {args.out}: run {run['id']}, {run['totals']['questions']} questions, "
          f"{sum(1 for r in run['rows'] if r['trace'])} with traces, metrics {run['metrics']}")


if __name__ == "__main__":
    main()
