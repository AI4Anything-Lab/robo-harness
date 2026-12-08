from __future__ import annotations

from functools import cache

from pydantic import ValidationError

from vibe.core.config.layer import ConfigDataError, ConfigParseError, ConfigStorageError

CONFIG_ERRORS = (ValidationError, ConfigDataError, ConfigParseError, ConfigStorageError)

_VALIDATION_GUIDANCE = {
    "missing": "Required field is missing.",
    "float_parsing": "Expected a number.",
    "float_type": "Expected a number.",
    "int_parsing": "Expected an integer.",
    "int_type": "Expected an integer.",
    "string_type": "Expected text.",
    "bool_parsing": "Expected true or false.",
    "bool_type": "Expected true or false.",
    "list_type": "Expected a list.",
    "dict_type": "Expected a table.",
}

# Only these exact, input-independent validator messages are safe to display.
_SAFE_VALIDATOR_MESSAGES = frozenset({
    "Value error, MCP server name must contain letters or numbers",
    "Value error, api_key_format must contain the `{token}` placeholder",
    "Value error, api_key_env must be a valid environment variable name",
})


@cache
def _config_field_names() -> frozenset[str]:
    # Only on error: schema field names are trusted; dictionary keys are input.
    from vibe.core.config import VibeConfigSchema

    schema = VibeConfigSchema.model_json_schema()
    names = set(schema.get("properties", {}))
    for definition in schema.get("$defs", {}).values():
        names.update(definition.get("properties", {}))
    return frozenset(names)


def format_config_error(
    exc: ValidationError | ConfigDataError | ConfigParseError | ConfigStorageError,
) -> str:
    """Render known configuration errors without raw inputs or exception chains."""
    if isinstance(exc, ValidationError):
        lines = [f"Invalid configuration ({exc.error_count()} error(s)):"]
        for error in exc.errors(
            include_url=False, include_input=False, include_context=False
        ):
            location = (
                ".".join(
                    str(part)
                    if isinstance(part, int) or part in _config_field_names()
                    else "<entry>"
                    for part in error["loc"]
                )
                or "<root>"
            )
            # Validator messages and tagged-union diagnostics can embed input
            # values even when include_input=False. Use the error code instead.
            guidance = _VALIDATION_GUIDANCE.get(
                error["type"],
                "Invalid value; check this field's allowed values and constraints.",
            )
            if error["msg"] in _SAFE_VALIDATOR_MESSAGES:
                guidance = error["msg"].removeprefix("Value error, ")
            lines.append(f"  - {location}: {guidance}")
        lines.append("Check these fields in your configuration and retry.")
        return "\n".join(lines)
    if isinstance(exc, ConfigStorageError):
        return (
            f"Cannot {exc.operation} the Robo config file at {exc.path}.\n"
            "Check read/write permissions; if the profile is read-only, "
            "make it writable or set VIBE_HOME to a writable directory."
        )
    return str(exc)
