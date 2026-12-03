import json
from importlib.resources import files

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

SCHEMA_URI = "https://digital-life.invalid/schemas/openapi.v1.json"
PROJECT_ROOT = files("digital_life").joinpath("specifications")


def load_contract(name: str) -> dict:
    packaged = PROJECT_ROOT.joinpath(name)
    if packaged.is_file():
        return json.loads(packaged.read_text(encoding="utf-8"))
    # Editable checkout uses the same versioned files as the distributable wheel.
    return json.loads(
        files("digital_life").joinpath("../../schemas", name).read_text(encoding="utf-8")
    )


OPENAPI = load_contract("openapi.v1.json")
BASELINE = load_contract("project-baseline.v1.json")
PROFILE = OPENAPI["x-w1-profile"]
REGISTRY = Registry().with_resource(
    SCHEMA_URI, Resource.from_contents(OPENAPI, default_specification=DRAFT202012)
)


def accepts_schema(name: str, value: object) -> bool:
    rule = {"$ref": f"{SCHEMA_URI}#/components/schemas/{name}"}
    return Draft202012Validator(rule, registry=REGISTRY, format_checker=FormatChecker()).is_valid(
        value
    )
