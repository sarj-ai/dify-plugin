import pytest

from sarj.inputs import READ_TOOLS, SarjError, api_key, validate_inputs

CALL = "11111111-1111-4111-8111-111111111111"


def test_valid_filters_and_defaults():
    assert validate_inputs("listCalls", {}) == {"limit": 20}
    assert validate_inputs(
        "listCalls",
        {
            "scenario_id": CALL,
            "organization_id": "",
            "cursor": "next-page",
            "status": "completed",
            "limit": 5,
            "created_from": "2026-11-01T00:00:00Z",
            "created_to": "2026-11-02T00:00:00+00:00",
        },
    ) == {
        "scenario_id": CALL,
        "cursor": "next-page",
        "status": "completed",
        "limit": 5,
        "created_from": "2026-11-01T00:00:00Z",
        "created_to": "2026-11-02T00:00:00+00:00",
    }


@pytest.mark.parametrize("tool", sorted(READ_TOOLS - {"listCalls"}))
def test_detail_ids(tool):
    assert validate_inputs(tool, {"call_id": CALL}) == {"call_id": CALL}


@pytest.mark.parametrize(
    "params",
    [
        {"limit": True},
        {"limit": 1.0},
        {"limit": "20"},
        {"limit": 0},
        {"limit": 101},
        {"status": "unknown"},
        {"status": []},
        {"cursor": "x" * 129},
        {"cursor": "x\n"},
        {"scenario_id": "invalid"},
        {"organization_id": "invalid"},
        {"url": "https://example.test"},
        {"created_from": "2026-11-01"},
        {"created_from": "2026-11-01T00:00:00"},
        {"created_from": "2026-11-02T00:00:00Z", "created_to": "2026-11-01T00:00:00Z"},
    ],
)
def test_invalid_filters(params):
    with pytest.raises(SarjError):
        validate_inputs("listCalls", params)


@pytest.mark.parametrize("value", [None, "", "Bearer example", "example\nkey", "has spaces"])
def test_invalid_keys(value):
    with pytest.raises(SarjError):
        api_key(value)


def test_write_names_and_extra_fields_rejected():
    with pytest.raises(SarjError):
        validate_inputs("createCall", {})
    with pytest.raises(SarjError):
        validate_inputs("getCall", {"call_id": CALL, "organization_id": CALL})
    with pytest.raises(SarjError):
        validate_inputs("getCall", {"call_id": "malformed"})
