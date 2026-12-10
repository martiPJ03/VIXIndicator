"""The contract fixtures and OpenAPI examples must match the schemas."""

import json
from pathlib import Path

import pytest

from app.schemas import ErrorEnvelope, HealthResponse, HistoryResponse, LatestResponse

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "api"

# Fixture files are named "<prefix>_<case>.json".
MODELS = {
    "latest": LatestResponse,
    "history": HistoryResponse,
    "health": HealthResponse,
    "error": ErrorEnvelope,
}


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "path", sorted(FIXTURES.glob("*.json")), ids=lambda path: path.stem
)
def test_fixture_matches_its_schema(path):
    payload = load(path)
    model = MODELS[path.stem.split("_")[0]]

    # An exact round trip also catches missing or unexpected fields.
    assert model.model_validate(payload).model_dump(mode="json") == payload


@pytest.mark.parametrize(
    "path", sorted(FIXTURES.glob("history_*.json")), ids=lambda path: path.stem
)
def test_history_fixture_candles_are_consistent(path):
    data = load(path)["data"]

    times = [point.get("timestamp") or point.get("date") for point in data]
    assert times == sorted(set(times))
    for point in data:
        assert point["low"] <= min(point["open"], point["close"])
        assert point["high"] >= max(point["open"], point["close"])


@pytest.mark.parametrize(
    "path", sorted(FIXTURES.glob("error_*.json")), ids=lambda path: path.stem
)
def test_error_fixture_is_named_after_its_code(path):
    assert path.stem == f"error_{load(path)['error']['code']}"


@pytest.mark.parametrize("model", MODELS.values(), ids=lambda model: model.__name__)
def test_openapi_examples_match_their_schema(model):
    examples = model.model_json_schema()["examples"]

    assert examples
    for example in examples:
        assert model.model_validate(example).model_dump(mode="json") == example
