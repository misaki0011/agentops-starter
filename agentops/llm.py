"""Model client factory. Every provider is reached through the OpenAI SDK,
so the agent code is identical for GitHub Models, OpenAI, Ollama and Azure/Foundry."""
import json
import os
from types import SimpleNamespace

from openai import OpenAI


def get_client():
    provider = os.getenv("MODEL_PROVIDER", "mock").lower()

    if provider == "mock":
        return MockClient()

    if provider == "openai":
        return OpenAI()  # reads OPENAI_API_KEY

    if provider == "ollama":
        return OpenAI(base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
                      api_key="ollama")

    if provider == "github":
        # GitHub Models: free, rate-limited, OpenAI-compatible. In Actions the
        # built-in GITHUB_TOKEN works (job needs `permissions: models: read`);
        # locally use a personal access token with the "Models" permission.
        return OpenAI(base_url=github_models_endpoint(), api_key=os.environ["GITHUB_TOKEN"],
                      max_retries=5)  # free tier rate-limits; back off and retry

    if provider == "azure":
        # Azure OpenAI "v1" endpoint: plain OpenAI client, model=<deployment name>
        base_url = os.environ["AZURE_OPENAI_ENDPOINT"].rstrip("/") + "/openai/v1/"
        key = os.getenv("AZURE_OPENAI_API_KEY")
        if key:
            return OpenAI(base_url=base_url, api_key=key)
        # Keyless: Microsoft Entra ID (run `az login` first)
        from azure.identity import DefaultAzureCredential, get_bearer_token_provider

        token = get_bearer_token_provider(
            DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
        )
        return OpenAI(base_url=base_url, api_key=token)

    raise ValueError(f"Unknown MODEL_PROVIDER: {provider}")


def model_name() -> str:
    name = os.getenv("MODEL_NAME", "gpt-4o-mini")
    # GitHub Models IDs are "<publisher>/<model>", e.g. "openai/gpt-4o-mini".
    if os.getenv("MODEL_PROVIDER", "mock").lower() == "github" and "/" not in name:
        name = f"openai/{name}"
    return name


def github_models_endpoint() -> str:
    return os.getenv("GITHUB_MODELS_ENDPOINT", "https://models.github.ai/inference")


# ---------------------------------------------------------------------------
# Offline fake model so you can see traces without any API key.
# It calls a tool when the question looks like weather or math, then answers.
# ---------------------------------------------------------------------------
class MockClient:
    is_mock = True

    def __init__(self):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, model, messages, tools=None, **_):
        last = messages[-1]
        role = last["role"] if isinstance(last, dict) else last.role
        user_q = next(m["content"] for m in reversed(messages)
                      if isinstance(m, dict) and m["role"] == "user").lower()

        if role == "tool":
            msg = SimpleNamespace(role="assistant", content=f"Based on the tool result: {last['content']}",
                                  tool_calls=None)
        elif "weather" in user_q:
            city = user_q.split(" in ")[-1].strip(" ?.") if " in " in user_q else "tokyo"
            msg = _tool_msg("get_weather", {"city": city.title()})
        elif any(c.isdigit() for c in user_q):
            expr = "".join(c for c in user_q if c in "0123456789+-*/(). ").strip()
            msg = _tool_msg("calculate", {"expression": expr})
        else:
            msg = SimpleNamespace(role="assistant", content="I can help with weather and math.",
                                  tool_calls=None)

        usage = SimpleNamespace(prompt_tokens=sum(len(str(m)) // 4 for m in messages),
                                completion_tokens=20)
        return SimpleNamespace(model="mock-model", usage=usage,
                               choices=[SimpleNamespace(message=msg, finish_reason="stop")])


def _tool_msg(name, args):
    call = SimpleNamespace(id=f"call_{name}", type="function",
                           function=SimpleNamespace(name=name, arguments=json.dumps(args)))
    return SimpleNamespace(role="assistant", content=None, tool_calls=[call])
