"""Ask the agent a question and send the trace to the configured backend.

    python run_agent.py "What's the weather in Tokyo?"
"""
import sys

from dotenv import load_dotenv

load_dotenv()

from agentops.telemetry import setup_tracing, shutdown_tracing  # noqa: E402

setup_tracing()  # must run before the agent makes model calls

from agent.agent import run_agent  # noqa: E402

if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "What's the weather in Tokyo?"
    try:
        result = run_agent(question)
        print(f"\nQ: {question}\nA: {result['response']}")
    finally:
        shutdown_tracing()
