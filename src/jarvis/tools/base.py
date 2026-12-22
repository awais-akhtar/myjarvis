"""Tool definition: schema, argument validation and approval policy."""
from collections.abc import Callable
from dataclasses import dataclass

JSON_TYPES = {"string": str, "integer": int, "boolean": bool}


@dataclass
class Tool:
    description: str
    function: Callable
    fields: dict
    required: tuple = ()
    approval: bool | Callable = False

    def schema(self, name):
        return {"name": name, "description": self.description, "parameters": {
            "type": "object", "properties": {k: {"type": v} for k, v in self.fields.items()},
            "required": list(self.required), "additionalProperties": False}}

    def validate(self, args):
        """Check ``args`` against the fields, tidying what models commonly get slightly wrong, in place.

        A number for a text field is written out ("250" for 250), and a null counts as not given. Anything else
        wrong is refused with a message that says what was expected."""
        for key in [k for k, v in args.items() if v is None and k in self.fields]:
            del args[key]
        unknown = sorted(set(args) - set(self.fields))
        missing = sorted(set(self.required) - set(args))
        if unknown or missing:
            raise ValueError(
                "Invalid tool argument names"
                + (f"; not accepted: {', '.join(unknown)}" if unknown else "")
                + (f"; needed: {', '.join(missing)}" if missing else "")
                + f". This tool takes: {', '.join(self.fields) or 'nothing'}")
        for key, value in args.items():
            kind = self.fields[key]
            if kind == "string" and type(value) in (int, float):
                args[key] = value = f"{value:g}" if isinstance(value, float) else str(value)
            if type(value) is not JSON_TYPES[kind]:
                raise ValueError(f"Invalid type for {key}: expected {'text' if kind == 'string' else kind}")
