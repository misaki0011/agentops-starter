# Project context for Claude Code

This is a learning project for AgentOps (tracing, evaluation, monitoring of AI agents).
Plan: develop locally first, then move to Microsoft Foundry / Azure without code changes.

## Design rules
- The agent loop in `agent/agent.py` is framework-free on purpose, so every step is visible.
- All tracing uses OpenTelemetry with GenAI semantic conventions
  (`invoke_agent`, `chat`, `execute_tool` spans). Keep new spans consistent with them.
- Backends are chosen only by env vars: `MODEL_PROVIDER` (mock/github/openai/ollama/azure) and
  `TRACE_BACKEND` (console/otlp/azure). Don't hard-code a provider or backend in agent code.
- Evals use `azure-ai-evaluation` (agent evaluators are experimental; APIs may change).
- Never commit keys; `.env` is git-ignored. CI reads keys from GitHub Actions secrets.

## Commands
- Install: `pip install -r requirements.txt`
- Run: `MODEL_PROVIDER=mock TRACE_BACKEND=console python run_agent.py "What's the weather in Tokyo?"`
- Evals (needs a real judge model): `python -m evals.run_evals`
- Local trace UI: `docker compose up -d` then http://localhost:6006

## Status / next steps
- Done: agent + tools, tracing switch, evals, GitHub Actions (smoke-test + real-model jobs).
- CI's real-model job uses GitHub Models (free) via the built-in GITHUB_TOKEN
  (`MODEL_PROVIDER=github`); bare model names get an `openai/` prefix there.
- Next ideas: deploy to Azure Container Apps from Actions, alerts in Azure Monitor,
  continuous evaluation of production traces, nightly eval schedule.
