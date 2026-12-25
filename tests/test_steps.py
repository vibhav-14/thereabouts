"""The shared format. Change these tests in the same commit as any change to the format."""

import json

import pytest

from thereabouts.steps import SCHEMA, Directions, End, Landmark, Move

# Copied from section 5 of the build plan.
EXAMPLE = json.loads("""{
  "start": { "kind": "metro_station", "name": null },
  "moves": [
    { "turn": "left", "after": { "kind": "pharmacy", "name": null }, "nth": null, "metres": null }
  ],
  "end": { "near": { "kind": "temple", "name": null }, "side": "opposite", "metres": null }
}""")


def test_example_from_the_build_plan():
    assert Directions.from_dict(EXAMPLE) == Directions(
        start=Landmark("metro_station"),
        moves=(Move("left", after=Landmark("pharmacy")),),
        end=End(near=Landmark("temple"), side="opposite"),
    )


def test_a_single_phrase_can_leave_the_rest_empty():
    only_start = {"start": {"kind": None, "name": "Indiranagar Metro"}, "moves": [], "end": None}
    assert Directions.from_dict(only_start) == Directions(start=Landmark(name="Indiranagar Metro"))


def test_landmark_with_no_kind_or_name_counts_as_missing():
    empty = {"start": {"kind": None, "name": None}, "moves": [], "end": None}
    assert Directions.from_dict(empty).start is None


def test_unknown_turn_is_refused():
    bad = {**EXAMPLE, "moves": [{**EXAMPLE["moves"][0], "turn": "sideways"}]}
    with pytest.raises(ValueError, match="sideways"):
        Directions.from_dict(bad)


def test_schema_and_example_have_the_same_fields():
    def check(schema, value):
        if isinstance(value, dict):
            assert schema["additionalProperties"] is False
            assert set(schema["required"]) == set(schema["properties"]) == set(value)
            for key, inner in value.items():
                check(schema["properties"][key], inner)
        elif isinstance(value, list):
            for inner in value:
                check(schema["items"], inner)

    check(SCHEMA, EXAMPLE)
