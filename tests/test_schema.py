from promptreg import schema

VARS = {
    "name": {"type": "str", "max_length": 5},
    "count": {"type": "int"},
    "tone": {"type": "str", "enum": ["formal", "friendly"], "default": "formal"},
    "tags": {"type": "list", "required": False},
}


def test_valid_values_get_defaults():
    resolved, errors = schema.validate(VARS, {"name": "Asha", "count": 2})
    assert errors == []
    assert resolved == {"name": "Asha", "count": 2, "tone": "formal"}


def test_every_kind_of_bad_input_is_reported():
    _, errors = schema.validate(VARS, {"name": "Alexander", "tone": "rude", "extra": 1})
    assert "unknown variable 'extra'" in errors
    assert "missing required variable 'count'" in errors
    assert any("max_length 5" in e for e in errors)
    assert any("'tone'" in e and "not one of" in e for e in errors)


def test_bool_is_not_accepted_as_int():
    _, errors = schema.validate(VARS, {"name": "A", "count": True})
    assert errors == ["'count': expected int, got bool"]


def test_bad_spec_is_caught():
    errs = schema.check_spec({"a": {"type": "string"}, "b": {"type": "int", "default": "x"},
                              "c": {"type": "str", "requird": True}})
    assert len(errs) == 3
