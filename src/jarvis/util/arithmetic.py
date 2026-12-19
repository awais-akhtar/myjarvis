"""Safe arithmetic for spoken questions such as "15 percent of 240" or "12 times 5"."""
import ast
import operator
import re

MAX_EXPONENT = 100
_WORDS = [(r"(\d+(?:\.\d+)?)\s*(?:%|percent) of (\d+(?:\.\d+)?)", r"(\1/100*\2)"),
          (r"to the power of|\^", "**"), (r"multiplied by|times|×|\bx\b", "*"),
          (r"divided by|÷|\bover\b", "/"), (r"\bplus\b", "+"), (r"\bminus\b", "-")]
_ALLOWED = re.compile(r"[\d\s.+\-*/()]+")
_OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
              ast.Pow: operator.pow}


def _evaluate(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        value = _evaluate(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Pow) and not -MAX_EXPONENT <= right <= MAX_EXPONENT:
            raise ValueError("exponent too large")
        return _OPERATORS[type(node.op)](left, right)
    raise ValueError("unsupported expression")


def calculate(text: str) -> str | None:
    """The spoken answer to an arithmetic phrase, or None when the text is not arithmetic."""
    expression = text.lower().strip(" ?.")
    for pattern, replacement in _WORDS:
        expression = re.sub(pattern, replacement, expression)
    if not _ALLOWED.fullmatch(expression) or not re.search(r"\d", expression):
        return None
    try:
        value = _evaluate(ast.parse(expression.strip(), mode="eval").body)
    except ZeroDivisionError:
        return "That cannot be divided by zero."
    except (ValueError, SyntaxError, OverflowError):
        return None
    shown = f"{value:.10g}" if isinstance(value, float) else str(value)
    return f"{text.strip(' ?.')} = {shown}"
