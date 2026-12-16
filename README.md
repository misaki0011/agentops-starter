# AgentOps Starter (local first, Azure-ready)

A small agent plus the three core AgentOps pieces: **tracing**, **evaluation** and
**monitoring**. It runs entirely on your laptop. Moving to Azure means changing
`.env` only; the code stays the same.

```
            ┌───────────── your code (never changes) ─────────────┐
 question → │ agent loop → model call → tool call → model → answer │
            └──────────────┬───────────────────────────────────────┘
                           │ OpenTelemetry spans (GenAI semantic conventions)
          TRACE_BACKEND=   ▼
   console ── terminal     otlp ── Phoenix / Langfuse     azure ── Application Insights
                                                                    └─ Foundry "Tracing" view
```

## Why it's Azure-compatible

| Layer | Local | Azure | What makes the switch free |
|---|---|---|---|
| Model | `mock`, GitHub Models, OpenAI, Ollama | Azure OpenAI / Foundry deployment | OpenAI SDK + Azure's `/openai/v1/` endpoint |
| Traces | Phoenix (OTLP) | Application Insights → Foundry | OpenTelemetry + GenAI semantic conventions |
| Evals | `azure-ai-evaluation` locally | same SDK, results uploaded to Foundry | set `AZURE_AI_PROJECT_ENDPOINT` |

## Stage 1: Local

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # starts with MODEL_PROVIDER=mock (no key needed)

docker compose up -d              # Phoenix trace viewer → http://localhost:6006
python run_agent.py "What's the weather in Tokyo?"
python run_agent.py "What is 12 * (3 + 4)?"
```

Open http://localhost:6006 to see each run as a tree:

```
invoke_agent weather-math-agent
├── chat gpt-4o-mini
├── execute_tool get_weather
└── chat gpt-4o-mini
```

No Docker? Set `TRACE_BACKEND=console` to print the spans in the terminal.

Next, switch to a real model (`MODEL_PROVIDER=github`, `openai` or `ollama`) and run the evals.
`github` is free: it uses [GitHub Models](https://docs.github.com/en/github-models) with a
personal access token that has the **Models** permission, set as `GITHUB_TOKEN` in `.env`.

```bash
python -m evals.run_evals
```

This runs every question in `evals/dataset.jsonl` through the agent and scores it
with an LLM judge on **intent resolution**, **task adherence** and
**tool call accuracy**.

### Exercises (where the learning happens)
1. **Break a tool.** Make `get_weather` raise an error. Find the red span in Phoenix.
2. **Break the prompt.** Change `SYSTEM_PROMPT` so it never uses tools, then rerun
   the evals and watch `tool_call_accuracy` drop. That before/after comparison is
   the core loop of AgentOps.
3. **Add a tool** (e.g. currency conversion) and test cases for it in the dataset.
4. **Find the cost.** Use the token counts on the `chat` spans to work out cost per run.
5. **Add an infinite loop guard test.** Make the model keep calling tools and see
   the `MAX_STEPS` error recorded on the agent span.

## Stage 2: Azure

1. In the Foundry portal, create a project and **deploy a model** (e.g. `gpt-4o-mini`).
2. In the project go to **Tracing** and connect (or create) an **Application
   Insights** resource. Copy its connection string.
3. Update `.env`:

```ini
MODEL_PROVIDER=azure
MODEL_NAME=<your deployment name>
AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com
AZURE_OPENAI_API_KEY=<key>      # or leave empty and run `az login` (Entra ID)

TRACE_BACKEND=azure
APPLICATIONINSIGHTS_CONNECTION_STRING=InstrumentationKey=...

AZURE_AI_PROJECT_ENDPOINT=https://<resource>.services.ai.azure.com/api/projects/<project>
```

4. Run the same commands. Traces now appear in **Foundry → Tracing** and in
   **Application Insights**. Eval results appear under **Foundry → Evaluation**
   (the script prints the link).

To send traces to **both** Phoenix and Azure while you compare them, run an
OpenTelemetry Collector with two exporters and point `otlp` at it.

## Dashboard: watch the agent improve

Every eval run from GitHub Actions is added to a web dashboard on GitHub Pages:
`https://<owner>.github.io/<repo>/` (for this repo,
https://misaki0011.github.io/agentops-starter/). It shows:

- **Pass rate and average score** per evaluator over time, one point per run,
  labelled with what changed (the run's note or commit message) and the model.
- **Runs table** with scores, time and tokens per question, and a link to the Actions log.
- **Run details**: each test question with the agent's answer, its tool calls, every
  score with the judge's reasoning, and the trace as a timeline (model calls, tool
  calls, time and tokens per step).

**One-time setup:** after the first eval run has finished (it creates the `gh-pages`
branch), go to **Settings → Pages**, choose **Deploy from a branch**, branch
**gh-pages**, folder **/ (root)**, and save. The page appears a minute later.

**The loop:** change something (prompt, tool, model) → push → **Actions → AgentOps →
Run workflow**, optionally with a note such as "stricter prompt" → compare the new
point with the previous ones, then open the failing questions to see why.

How it works: during the evals `TRACE_FILE` saves every span to `evals/spans.jsonl`;
`dashboard/build_run.py` joins those traces with `evals/results.json` into one run
record; the `publish-dashboard` job adds it to the history on the `gh-pages` branch
with `dashboard/publish.py`. The page (`dashboard/index.html`) is a single static file.

To try it locally after `TRACE_FILE=evals/spans.jsonl python -m evals.run_evals`:

```bash
python dashboard/build_run.py && python dashboard/publish.py --site _site
python -m http.server -d _site 8000     # open http://localhost:8000
```

The dashboard is public with the repository: it contains the test questions, answers,
scores and traces, so keep secrets and private data out of the dataset.

## Running in the cloud with GitHub Actions

`.github/workflows/agentops.yml` runs automatically on every push, and you can
start it by hand from the **Actions** tab (**AgentOps → Run workflow**, with your
own question).

- **smoke-test** always runs. It uses the fake model and prints the traces in
  the job log, so it needs no keys.
- **real-model** runs when you start the workflow by hand (or on the schedule), and
  only after you configure a model. It runs the agent and the evals, sends traces to
  Azure if you've set a connection string, and saves `results.json`, the dashboard
  record and the traces as a downloadable artifact on the run page.
- **publish-dashboard** adds that run to the dashboard (see above).

### Free: Ollama on the runner

Costs nothing and needs no key or account: the job installs [Ollama](https://ollama.com)
on the GitHub runner and runs a small open model there. In **Settings → Secrets and
variables → Actions → Variables**, set:

| Name | Value |
|---|---|
| `MODEL_PROVIDER` | `ollama` |
| `MODEL_NAME` | optional; an Ollama model with tool calling, e.g. `qwen2.5:3b` (the default when empty or a `gpt-*` name) |
| `JUDGE_MODEL_NAME` | optional; the model that grades the answers in the evals (default `qwen2.5:7b`) |

Trade-offs: the runner has no GPU, so a run takes several minutes (the model download
is cached after the first run), and a 3B model is weaker at tool calls than gpt-4o-mini.
The judge is a bigger model than the agent on purpose: with `qwen2.5:3b` judging itself,
intent resolution swung from 80% to 40% between two runs with no agent change, failing
correct answers. Check how stable scores are (run twice without changes) before trusting
a difference. Comparing models is a good exercise.

`MODEL_PROVIDER=github` (GitHub Models with the built-in token) is also wired up, but
when tested from Actions the service answered every request with a placeholder `OK`
instead of a model reply, so it isn't usable right now.

### Paid: OpenAI or Azure

Go to **Settings → Secrets and variables → Actions**:

| Kind | Name | Value |
|---|---|---|
| Variable | `MODEL_PROVIDER` | `openai` or `azure` (or `ollama`, above) |
| Variable | `MODEL_NAME` | model name, or your Azure deployment name |
| Secret | `OPENAI_API_KEY` | if using OpenAI |
| Secret | `AZURE_OPENAI_ENDPOINT` | if using Azure |
| Secret | `AZURE_OPENAI_API_KEY` | if using Azure |
| Secret | `APPLICATIONINSIGHTS_CONNECTION_STRING` | optional; traces go to Azure / Foundry |

Never put keys in `.env` files that you commit. `.env` is in `.gitignore`.

To run the evals every night, uncomment the `schedule:` lines in the workflow.

## Stage 3: Production ideas
- **Continuous evaluation**: score a sample of real traffic, not just the test set
  (Foundry offers this for agents it knows about).
- **Alerts**: in Azure Monitor, alert on error rate, p95 latency, tokens per run.
- **Feedback loop**: copy bad production runs into `dataset.jsonl` as new test cases.
- **CI gate**: run `evals/run_evals.py` in your pipeline and fail if scores drop.
- **Host the agent**: Foundry Agent Service or Azure Container Apps. The tracing
  code moves with it.

## Files

```
agent/agent.py        agent loop + manual spans (invoke_agent, execute_tool)
agent/tools.py        mock tools + their JSON schemas
agentops/llm.py       model client factory (mock / github / openai / ollama / azure)
agentops/telemetry.py tracing backend switch (console / otlp / azure)
evals/run_evals.py    batch evaluation with azure-ai-evaluation
evals/dataset.jsonl   test questions
dashboard/index.html  dashboard page (GitHub Pages, gh-pages branch)
dashboard/build_run.py  joins eval results + traces into one run record
dashboard/publish.py  adds a run record to the dashboard site
run_agent.py          CLI entry point
docker-compose.yml    Phoenix for local traces
```

## Notes
- `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true` records prompts and
  answers in traces. Turn it off for sensitive data.
- The agent evaluators in `azure-ai-evaluation` are marked *experimental*. Their
  names and input formats may change between SDK versions.
- The evals need a real judge model; they won't run with `MODEL_PROVIDER=mock`.
