"""Safe arithmetic for spoken questions such as "15 percent of 240" or "12 times 5"."""
import ast
import math
import operator
import re

MAX_EXPRESSION = 200
LIMIT = 1e100

_UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
          "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_SCALES = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9}
_WORD = "|".join(sorted([*_UNITS, *_TENS, *_SCALES], key=len, reverse=True))
_NUMBER_WORDS = re.compile(rf"\b(?:a (?=(?:hundred|thousand|million|billion)\b))?"
                           rf"(?:{_WORD})(?:(?:[ -]|[ ]and )(?:{_WORD}))*\b")


def _words_to_digits(found) -> str:
    total = current = 0
    for word in re.findall(r"[a-z]+", found[0]):
        if word in _UNITS:
            current += _UNITS.index(word)
        elif word in _TENS:
            current += (_TENS.index(word) + 2) * 10
        elif word == "hundred":
            current = (current or 1) * 100
        elif word in _SCALES:
            total += (current or 1) * _SCALES[word]
            current = 0
    return str(total + current)


_NUM = r"(\d+(?:\.\d+)?)"
_SPOKEN_MATHS = (
    (r"(?<=\d),(?=\d{3}\b)", ""),
    (rf"{_NUM} (plus|minus) {_NUM} ?(?:%|percent)$", lambda m: f"{m[1]}*(1{'+' if m[2] == 'plus' else '-'}{m[3]}/100)"),
    (rf"{_NUM} ?(?:%|percent) of ", r"(\1/100)*"),
    (rf"(?:the )?square root of {_NUM}", r"sqrt(\1)"),
    (rf"(?:the )?cube root of {_NUM}", r"cbrt(\1)"),
    (rf"half of {_NUM}", r"(\1/2)"),
    (r"\bsquared\b", "**2"),
    (r"\bcubed\b", "**3"),
    (r"\b(?:to the power(?: of)?|raised to)\b|\^", "**"),
    (r"\b(?:multiplied by|times)\b|×|(?<=\d) ?x ?(?=\d)", "*"),
    (r"\b(?:divided by|over)\b|÷", "/"),
    (r"\bplus\b", "+"),
    (r"\bminus\b|\btake away\b", "-"),
    (r"\bmod(?:ulo)?\b", "%"),
    (r"\bpoint\b", "."),
)


def spoken_to_expression(text: str) -> str | None:
    """Turn "15 percent of 240" into an arithmetic expression, or None when the words are not a sum."""
    text = text.strip().lower()
    if len(text) > MAX_EXPRESSION:
        return None
    text = _NUMBER_WORDS.sub(_words_to_digits, text)
    text = re.sub(rf"^multiply {_NUM} by {_NUM}$", r"\1*\2", text)
    text = re.sub(rf"^divide {_NUM} by {_NUM}$", r"\1/\2", text)
    text = re.sub(rf"^subtract {_NUM} from {_NUM}$", r"\2-\1", text)
    text = re.sub(r"(\d) point (\d)", r"\1.\2", text)
    for pattern, replacement in _SPOKEN_MATHS:
        text = re.sub(pattern, replacement, text)
    if not re.fullmatch(r"(?:sqrt|cbrt|[\d\s.+\-*/%()])+", text) or not re.search(r"\d", text):
        return None
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    # A lone number is not a sum.
    return None if isinstance(tree.body, ast.Constant) else text.strip()


_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
           ast.Mod: operator.mod, ast.Pow: operator.pow}
_FUNCTIONS = {"sqrt": math.sqrt, "cbrt": math.cbrt}


def _evaluate(node):
    """Walk the syntax tree, allowing only numbers, arithmetic and two roots. Nothing is ever executed."""
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        value = node.value
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
        value = _evaluate(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
    elif isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 1000 or (left and right * math.log10(abs(left)) > 100)):
            raise OverflowError
        value = _BINARY[type(node.op)](left, right)
    elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS
          and len(node.args) == 1 and not node.keywords):
        value = _FUNCTIONS[node.func.id](_evaluate(node.args[0]))
    else:
        raise ValueError("Not a sum")
    if isinstance(value, complex):
        raise ValueError("Not a real number")
    if abs(value) > LIMIT:
        raise OverflowError
    return value


def evaluate(expression: str):
    """Evaluate an arithmetic syntax tree without running arbitrary Python expressions."""
    if len(expression) > MAX_EXPRESSION:
        raise ValueError("Expression too long")
    return _evaluate(ast.parse(expression, mode="eval").body)


def calculate(text: str) -> str | None:
    """The spoken answer to an arithmetic phrase, or None when the text is not arithmetic."""
    expression = spoken_to_expression(text.strip(" ?."))
    if not expression:
        return None
    try:
        value = evaluate(expression)
    except ZeroDivisionError:
        return "That cannot be divided by zero."
    except (ValueError, SyntaxError, OverflowError):
        return None
    shown = f"{value:.10g}" if isinstance(value, float) else str(value)
    return f"{text.strip(' ?.')} = {shown}"
