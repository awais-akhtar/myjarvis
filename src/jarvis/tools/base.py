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
        if set(args) - set(self.fields) or set(self.required) - set(args):
            raise ValueError("Invalid tool argument names")
        for key, value in args.items():
            if type(value) is not JSON_TYPES[self.fields[key]]:
                raise ValueError(f"Invalid type for {key}")
