import asyncio
from copy import deepcopy

import pytest

from agentflow.config import Settings
from agentflow.contracts import Graph
from agentflow.fixtures import CLASSIFICATION_SCHEMA, fixture
from agentflow.graph import bounded_json, check_schema, predicate, render, validate_graph
from agentflow.integrations import NodeError, connector_url, resolve_public


@pytest.mark.parametrize("template", ["support_demo", "support_ai"])
def test_valid_reference_graphs(template):
    assert not validate_graph(Graph.model_validate(fixture(template, "qwen3.5:9b")))


@pytest.mark.parametrize("change,expected", [
    ("cycle", "ciclo"), ("orphan", "huérfano"), ("branch", "ramas"),
    ("dangling", "inexistente"), ("duplicates", "duplicadas"), ("http", "aprobación"),
    ("scalar", "propiedades"), ("invalid_schema", "esquema"),
])
def test_invalid_graphs(change, expected):
    draft = fixture("support_ai" if change == "invalid_schema" else "support_demo", "qwen3.5:9b")
    if change == "cycle":
        draft["edges"].append({"id": "new", "source": "output", "target": "input"})
    elif change == "orphan":
        draft["edges"].pop(0)
    elif change == "branch":
        draft["edges"][2]["branch"] = None
    elif change == "dangling":
        draft["edges"][0]["target"] = "missing"
    elif change == "duplicates":
        draft["edges"].append(dict(draft["edges"][0], id="new"))
    elif change == "http":
        draft["nodes"][1].update(type="http", config={"connector": "case"})
    elif change == "scalar":
        draft["nodes"][1]["config"]["template"] = "literal"
    elif change == "invalid_schema":
        draft["nodes"][1]["config"]["schema"] = {"$ref": "https://example.test/schema"}
    assert any(expected in issue for issue in validate_graph(Graph.model_validate(draft)))


def test_safe_json_and_predicates():
    assert render({"ticket": "$input.ticket", "current": "$value"}, {"ticket": "Synthetic"}, 3) == {
        "ticket": "Synthetic", "current": 3,
    }
    with pytest.raises(ValueError):
        render("$value.missing", {}, {})
    with pytest.raises(ValueError):
        bounded_json({"literal": "\x00"})
    with pytest.raises(ValueError):
        bounded_json({"literal": float("nan")})
    with pytest.raises(ValueError):
        bounded_json("a" * 65536)
    assert predicate({"priority": "critical"}, {"path": "priority", "operator": "equals", "value": "critical"})
    assert not predicate({"a": True}, {"path": "a", "operator": "equals", "value": 1})
    assert not predicate({}, {"path": "absent", "operator": "not_equals", "value": None})


def test_structured_output_schema_excludes_external_refs():
    check_schema(deepcopy(CLASSIFICATION_SCHEMA))
    with pytest.raises(ValueError):
        check_schema({"type": "object", "properties": {"foo": {"type": "string", "pattern": "(a+)+"}}})


@pytest.mark.parametrize("url", ["http://example.test/", "https://user@example.test/", "https://example.test:1234/"])
def test_connector_must_be_fixed_https(url):
    settings = Settings("", "", connectors={"case": url})
    with pytest.raises(NodeError, match="CONNECTOR_NOT_ALLOWED"):
        connector_url(settings, "case")


def test_mixed_public_and_non_public_dns_rejected(monkeypatch):
    async def resolve(*args, **kwargs):
        return [(None, None, None, None, ("93.184.216.34", 443)), (None, None, None, None, ("127.0.0.1", 443))]

    async def attempt():
        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
        with pytest.raises(NodeError, match="CONNECTOR_ADDRESS_BLOCKED"):
            await resolve_public("example.test")
    asyncio.run(attempt())
