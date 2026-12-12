"""Tools the agent can call. Mocked so the project runs anywhere."""
import ast
import operator

_FAKE_WEATHER = {"tokyo": "Sunny, 12°C", "osaka": "Cloudy, 10°C", "seattle": "Rain, 7°C"}


def get_weather(city: str) -> str:
    return _FAKE_WEATHER.get(city.lower(), f"No data for {city}")


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.USub: operator.neg}


def calculate(expression: str) -> str:
    """Safe arithmetic (no eval)."""
    def ev(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        raise ValueError("unsupported expression")
    return str(ev(ast.parse(expression, mode="eval").body))


TOOL_FUNCTIONS = {"get_weather": get_weather, "calculate": calculate}

# OpenAI function-calling schema. Also passed to the evaluators as tool_definitions.
TOOL_DEFINITIONS = [
    {
        "name": "get_weather",
        "description": "Get the current weather for a city.",
        "parameters": {"type": "object",
                       "properties": {"city": {"type": "string"}},
                       "required": ["city"]},
    },
    {
        "name": "calculate",
        "description": "Evaluate an arithmetic expression like '12 * (3 + 4)'.",
        "parameters": {"type": "object",
                       "properties": {"expression": {"type": "string"}},
                       "required": ["expression"]},
    },
]

OPENAI_TOOLS = [{"type": "function", "function": d} for d in TOOL_DEFINITIONS]
