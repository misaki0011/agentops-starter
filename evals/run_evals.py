"""Run the agent over a test set and score it with Azure AI Evaluation SDK.

Works locally with any judge model (GitHub Models, OpenAI, Ollama, Azure). If
AZURE_AI_PROJECT_ENDPOINT is set, results are also uploaded to your
Foundry project so you can browse them in the portal.

    python -m evals.run_evals

Note: the agent evaluators need a real judge model (not MODEL_PROVIDER=mock).
"""
import json
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from agentops.telemetry import setup_tracing, shutdown_tracing  # noqa: E402

setup_tracing()  # eval runs are traced too, so you can open any bad score's trace

from azure.ai.evaluation import (  # noqa: E402
    IntentResolutionEvaluator,
    TaskAdherenceEvaluator,
    ToolCallAccuracyEvaluator,
    evaluate,
)

from agent.agent import run_agent  # noqa: E402
from agentops.llm import github_models_endpoint  # noqa: E402
from agent.tools import TOOL_DEFINITIONS  # noqa: E402

HERE = Path(__file__).parent


def judge_model_config() -> dict:
    """The LLM-as-judge. Same provider switch as the agent."""
    provider = os.getenv("MODEL_PROVIDER", "mock").lower()
    model = os.getenv("JUDGE_MODEL_NAME", os.getenv("MODEL_NAME", "gpt-4o-mini"))
    if provider == "github":
        if "/" not in model:
            model = f"openai/{model}"  # GitHub Models IDs are "<publisher>/<model>"
        return {"type": "openai", "model": model, "api_key": os.environ["GITHUB_TOKEN"],
                "base_url": github_models_endpoint()}
    if provider == "azure":
        return {"type": "azure_openai",
                "azure_endpoint": os.environ["AZURE_OPENAI_ENDPOINT"],
                "azure_deployment": model,
                "api_key": os.getenv("AZURE_OPENAI_API_KEY"),
                "api_version": os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21")}
    if provider == "ollama":
        return {"type": "openai", "model": model, "api_key": "ollama",
                "base_url": os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")}
    if provider == "openai":
        return {"type": "openai", "model": model, "api_key": os.environ["OPENAI_API_KEY"]}
    raise SystemExit("Set MODEL_PROVIDER to github, openai, ollama or azure to run evals "
                     "(the judge must be a real model).")


def target(query: str) -> dict:
    """Called once per dataset row. Returned keys become ${target.<key>}."""
    out = run_agent(query)
    # conversation_id links each result row to its trace (used by the dashboard).
    return {"response": out["messages"], "final_answer": out["response"],
            "conversation_id": out["conversation_id"]}


def main():
    cfg = judge_model_config()
    mapping = {"query": "${data.query}", "response": "${target.response}",
               "tool_definitions": "${data.tool_definitions}"}

    # Attach tool definitions to every row (evaluators need them).
    rows = [json.loads(l) for l in (HERE / "dataset.jsonl").read_text().splitlines() if l.strip()]
    data_path = HERE / "_dataset_with_tools.jsonl"
    data_path.write_text("\n".join(json.dumps({**r, "tool_definitions": TOOL_DEFINITIONS})
                                   for r in rows))

    kwargs = {}
    if os.getenv("AZURE_AI_PROJECT_ENDPOINT"):
        kwargs["azure_ai_project"] = os.environ["AZURE_AI_PROJECT_ENDPOINT"]

    result = evaluate(
        data=str(data_path),
        target=target,
        evaluators={
            "intent_resolution": IntentResolutionEvaluator(model_config=cfg),
            "task_adherence": TaskAdherenceEvaluator(model_config=cfg),
            "tool_call_accuracy": ToolCallAccuracyEvaluator(model_config=cfg),
        },
        evaluator_config={name: {"column_mapping": mapping}
                          for name in ["intent_resolution", "task_adherence",
                                       "tool_call_accuracy"]},
        evaluation_name="weather-math-agent-eval",
        output_path=str(HERE / "results.json"),
        **kwargs,
    )

    print("\n=== Summary metrics ===")
    for k, v in sorted(result["metrics"].items()):
        print(f"{k:55s} {v}")
    if result.get("studio_url"):
        print(f"\nView in Foundry: {result['studio_url']}")
    print(f"Row-level results: {HERE / 'results.json'}")


if __name__ == "__main__":
    try:
        main()
    finally:
        shutdown_tracing()
