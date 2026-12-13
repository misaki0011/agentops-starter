"""A deliberately small agent loop, written without a framework so you can see
exactly what AgentOps tools observe.

Span tree produced for one run (OpenTelemetry GenAI semantic conventions,
which Foundry / Azure Monitor, Phoenix and Langfuse all understand):

    invoke_agent weather-math-agent
    ├── chat gpt-4o-mini          (auto, from OpenAIInstrumentor)
    ├── execute_tool get_weather
    └── chat gpt-4o-mini
"""
import json
import time
import uuid

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from agentops.llm import get_client, model_name
from agentops.telemetry import capture_content
from agent.tools import OPENAI_TOOLS, TOOL_FUNCTIONS

AGENT_NAME = "weather-math-agent"
SYSTEM_PROMPT = ("You are a helpful assistant. Use get_weather for weather questions "
                 "and calculate for arithmetic. Answer briefly.")
MAX_STEPS = 5

tracer = trace.get_tracer("agentops-starter")


def run_agent(question: str, conversation_id: str | None = None) -> dict:
    client = get_client()
    model = model_name()
    conversation_id = conversation_id or str(uuid.uuid4())
    messages = [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": question}]
    eval_messages = []  # agent-format transcript used by evaluators

    with tracer.start_as_current_span(f"invoke_agent {AGENT_NAME}") as span:
        span.set_attribute("gen_ai.operation.name", "invoke_agent")
        span.set_attribute("gen_ai.agent.name", AGENT_NAME)
        span.set_attribute("gen_ai.agent.id", AGENT_NAME)
        span.set_attribute("gen_ai.conversation.id", conversation_id)
        span.set_attribute("gen_ai.request.model", model)
        if capture_content():
            span.set_attribute("gen_ai.input.messages", json.dumps(messages[-1:]))

        try:
            for step in range(MAX_STEPS):
                resp = _chat(client, model, messages)
                msg = resp.choices[0].message

                if not msg.tool_calls:
                    answer = msg.content or ""
                    eval_messages.append({"role": "assistant",
                                          "content": [{"type": "text", "text": answer}]})
                    span.set_attribute("agent.steps", step + 1)
                    if capture_content():
                        span.set_attribute("gen_ai.output.messages", json.dumps(
                            [{"role": "assistant", "content": answer}]))
                    return {"response": answer, "messages": eval_messages,
                            "conversation_id": conversation_id}

                messages.append({"role": "assistant", "content": msg.content,
                                 "tool_calls": [{"id": c.id, "type": "function",
                                                 "function": {"name": c.function.name,
                                                              "arguments": c.function.arguments}}
                                                for c in msg.tool_calls]})
                for call in msg.tool_calls:
                    args = json.loads(call.function.arguments or "{}")
                    result = _execute_tool(call.id, call.function.name, args)
                    messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
                    eval_messages.append({"role": "assistant", "content": [{
                        "type": "tool_call", "tool_call_id": call.id,
                        "name": call.function.name, "arguments": args}]})
                    eval_messages.append({"role": "tool", "tool_call_id": call.id, "content": [{
                        "type": "tool_result", "tool_result": result}]})

            raise RuntimeError(f"Agent exceeded {MAX_STEPS} steps")
        except Exception as e:
            span.record_exception(e)
            span.set_status(Status(StatusCode.ERROR, str(e)))
            span.set_attribute("error.type", type(e).__name__)
            raise


def _chat(client, model, messages):
    if not getattr(client, "is_mock", False):
        # Real SDK call: OpenAIInstrumentor creates the "chat" span for us.
        resp = client.chat.completions.create(model=model, messages=messages, tools=OPENAI_TOOLS)
        if isinstance(resp, str):
            # The SDK hands back raw text when the endpoint doesn't reply with JSON
            # (wrong URL, proxy or login page...). Fail with what it actually said.
            raise RuntimeError(f"Model endpoint {client.base_url} returned non-JSON "
                               f"for model {model!r}: {resp[:500]!r}")
        return resp

    # The mock isn't the real SDK, so emit the equivalent span by hand.
    with tracer.start_as_current_span(f"chat {model}") as span:
        span.set_attribute("gen_ai.operation.name", "chat")
        span.set_attribute("gen_ai.request.model", model)
        resp = client.chat.completions.create(model=model, messages=messages, tools=OPENAI_TOOLS)
        span.set_attribute("gen_ai.usage.input_tokens", resp.usage.prompt_tokens)
        span.set_attribute("gen_ai.usage.output_tokens", resp.usage.completion_tokens)
        return resp


def _execute_tool(call_id: str, name: str, args: dict) -> str:
    with tracer.start_as_current_span(f"execute_tool {name}") as span:
        span.set_attribute("gen_ai.operation.name", "execute_tool")
        span.set_attribute("gen_ai.tool.name", name)
        span.set_attribute("gen_ai.tool.type", "function")
        span.set_attribute("gen_ai.tool.call.id", call_id)
        if capture_content():
            span.set_attribute("gen_ai.tool.call.arguments", json.dumps(args))
        start = time.perf_counter()
        try:
            fn = TOOL_FUNCTIONS.get(name)
            if fn is None:
                raise KeyError(f"unknown tool {name}")
            result = fn(**args)
        except Exception as e:
            # Tool errors go back to the model as text, but are marked on the span.
            span.record_exception(e)
            span.set_status(Status(StatusCode.ERROR, str(e)))
            span.set_attribute("error.type", type(e).__name__)
            result = f"Tool error: {e}"
        span.set_attribute("tool.duration_ms", round((time.perf_counter() - start) * 1000, 2))
        if capture_content():
            span.set_attribute("gen_ai.tool.call.result", result)
        return result
