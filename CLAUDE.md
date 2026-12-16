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
- Dashboard locally: `python dashboard/build_run.py && python dashboard/publish.py --site _site`,
  then `python -m http.server -d _site 8000`

## Status / next steps
- Done: agent + tools, tracing switch, evals, GitHub Actions (smoke-test + real-model jobs).
- CI's real-model job runs free with `MODEL_PROVIDER=ollama`: it installs Ollama on the
  runner and pulls `qwen2.5:3b` (default when MODEL_NAME is empty or `gpt-*`), cached.
  The evals' judge is `JUDGE_MODEL_NAME` (default `qwen2.5:7b` in CI): a 3B judge gave
  noisy scores (intent resolution 80% → 40% with no agent change).
- `MODEL_PROVIDER=github` (GitHub Models) is wired up, but in testing the endpoint
  replied with a plain-text `OK` placeholder to every request, so it isn't usable now.
- Dashboard (GitHub Pages, `gh-pages` branch): every manual/scheduled eval run on main is
  published by the `publish-dashboard` job. `TRACE_FILE` saves spans during evals;
  `dashboard/build_run.py` joins them with results. Push runs only the smoke test.
  The page is public: insert model/judge text with textContent only, never innerHTML.
- Next ideas: deploy to Azure Container Apps from Actions, alerts in Azure Monitor,
  continuous evaluation of production traces, nightly eval schedule, eval quality gate.
