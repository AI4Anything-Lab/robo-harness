from __future__ import annotations

from pydantic import BaseModel, ValidationError, field_validator
import pytest

from vibe.core.config.diagnostics import format_config_error


def test_validation_formatter_does_not_echo_custom_validator_messages():
    class Settings(BaseModel):
        name: str

        @field_validator("name")
        @classmethod
        def reject_name(cls, value: str) -> str:
            raise ValueError(f"Invalid private input: {value}")

    with pytest.raises(ValidationError) as exc:
        Settings(name="SYNTHETIC_PRIVATE_FIELD")
    formatted = format_config_error(exc.value)
    assert "name:" in formatted
    assert "SYNTHETIC_PRIVATE_FIELD" not in formatted
    assert "Invalid private input" not in formatted
