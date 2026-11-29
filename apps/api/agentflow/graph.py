import hashlib
import json
import re
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator, SchemaError
from pydantic import ValidationError

from .contracts import CONFIGS, Edge, Graph, Node


MAX_GRAPH_BYTES = 192 * 1024
MAX_VALUE_BYTES = 64 * 1024
MISSING = object()
REFERENCE = re.compile(r"^\$(input|value)(?:\.([A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*))?$")
SCHEMA_FIELDS = {
    "type", "properties", "required", "additionalProperties", "items", "enum", "const",
    "description", "title", "minimum", "maximum", "maxLength", "minLength",
    "maxItems", "minItems", "maxProperties", "minProperties",
}


def json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256(json_text(value).encode()).hexdigest()


def bounded_json(value: Any, max_bytes: int = MAX_VALUE_BYTES) -> None:
    minimum = 0

    def walk(item: Any, depth: int) -> None:
        nonlocal minimum
        minimum += len(item) + 2 if isinstance(item, str) else 1
        if minimum > max_bytes:
            raise ValueError("El JSON supera el tamaño admitido.")
        if depth > 24:
            raise ValueError("El JSON supera la profundidad admitida.")
        if isinstance(item, dict):
            for key, nested in item.items():
                if "\x00" in key or any(0xD800 <= ord(char) <= 0xDFFF for char in key):
                    raise ValueError("El JSON contiene caracteres incompatibles.")
                walk(nested, depth + 1)
        elif isinstance(item, list):
            for nested in item:
                walk(nested, depth + 1)
        elif isinstance(item, str) and ("\x00" in item or any(0xD800 <= ord(char) <= 0xDFFF for char in item)):
            raise ValueError("El JSON contiene caracteres incompatibles.")

    walk(value, 0)
    bytes_used = 0
    for token in json.JSONEncoder(ensure_ascii=True, allow_nan=False, separators=(",", ":")).iterencode(value):
        bytes_used += len(token)
        if bytes_used > max_bytes:
            raise ValueError("El JSON supera el tamaño admitido.")


def check_schema(schema: dict) -> None:
    bounded_json(schema, 8192)

    def check(item: Any, depth: int = 0) -> None:
        if depth > 8 or not isinstance(item, dict) or set(item) - SCHEMA_FIELDS:
            raise ValueError("El esquema usa palabras clave o profundidad fuera del subconjunto admitido.")
        if "type" not in item:
            raise ValueError("Cada esquema debe declarar type.")
        for child in item.get("properties", {}).values():
            check(child, depth + 1)
        if "items" in item:
            check(item["items"], depth + 1)
        if isinstance(item.get("additionalProperties"), dict):
            check(item["additionalProperties"], depth + 1)

    Draft202012Validator.check_schema(schema)
    if schema.get("type") != "object":
        raise ValueError("La salida del modelo debe ser un objeto JSON.")
    check(schema)


def select(value: Any, path: str) -> Any:
    for part in path.split(".") if path else []:
        if not isinstance(value, dict) or part not in value:
            return MISSING
        value = value[part]
    return value


def render(template: Any, run_input: Any, value: Any) -> Any:
    if isinstance(template, dict):
        return {key: render(item, run_input, value) for key, item in template.items()}
    if isinstance(template, list):
        return [render(item, run_input, value) for item in template]
    if isinstance(template, str) and (match := REFERENCE.fullmatch(template)):
        resolved = select(run_input if match[1] == "input" else value, match[2] or "")
        if resolved is MISSING:
            raise ValueError(f"No existe la referencia {template}.")
        return resolved
    return template


def predicate(value: Any, config: dict) -> bool:
    selected = select(value, config["path"])
    operator = config["operator"]
    expected = config["value"]
    if operator == "exists":
        return selected is not MISSING
    if selected is MISSING:
        return False
    if operator == "contains":
        if isinstance(selected, str) and isinstance(expected, str):
            return expected in selected
        return isinstance(selected, list) and any(json_text(item) == json_text(expected) for item in selected)
    equal = json_text(selected) == json_text(expected)
    return equal if operator == "equals" else not equal


@dataclass
class Topology:
    nodes: dict[str, Node]
    incoming: dict[str, list[Edge]]
    outgoing: dict[str, list[Edge]]
    order: list[str]


def topology(graph: Graph) -> Topology:
    nodes = {node.id: node for node in graph.nodes}
    incoming, outgoing = defaultdict(list), defaultdict(list)
    for edge in graph.edges:
        if edge.source in nodes and edge.target in nodes:
            incoming[edge.target].append(edge)
            outgoing[edge.source].append(edge)
    degrees = {key: len(incoming[key]) for key in nodes}
    ready = deque(key for key, degree in degrees.items() if degree == 0)
    order = []
    while ready:
        key = ready.popleft()
        order.append(key)
        for edge in outgoing[key]:
            degrees[edge.target] -= 1
            if degrees[edge.target] == 0:
                ready.append(edge.target)
    return Topology(nodes, incoming, outgoing, order)


def validate_graph(graph: Graph) -> list[str]:
    plan = topology(graph)
    errors = []
    if len(plan.nodes) != len(graph.nodes) or len({edge.id for edge in graph.edges}) != len(graph.edges):
        errors.append("Los identificadores de nodos y conexiones deben ser únicos.")
    if len({(e.source, e.target, e.branch) for e in graph.edges}) != len(graph.edges):
        errors.append("Hay conexiones duplicadas.")
    if len(plan.order) != len(plan.nodes):
        errors.append("El flujo contiene un ciclo.")
    triggers = [node.id for node in graph.nodes if node.type == "trigger"]
    if len(triggers) != 1:
        errors.append("El flujo necesita exactamente un disparador manual.")
    if not any(node.type == "output" for node in graph.nodes):
        errors.append("Agregá al menos un nodo de salida.")
    for edge in graph.edges:
        source = plan.nodes.get(edge.source)
        if not source or edge.target not in plan.nodes:
            errors.append(f"La conexión {edge.id} apunta a un nodo inexistente.")
        elif (source.type == "condition") != (edge.branch is not None):
            errors.append(f"La conexión desde {source.label} necesita una rama solo si el origen es una condición.")
    for node in graph.nodes:
        inputs, outputs = plan.incoming[node.id], plan.outgoing[node.id]
        if (node.type == "trigger") != (not inputs):
            errors.append(f"{node.label}: conexión de entrada inválida o nodo huérfano.")
        if (node.type == "output") != (not outputs):
            errors.append(f"{node.label}: solo una salida puede terminar una ruta.")
        if node.type == "condition" and {edge.branch for edge in outputs} != {"true", "false"}:
            errors.append(f"{node.label}: conectá las ramas Sí y No.")
        if node.type == "http" and (len(inputs) != 1 or plan.nodes[inputs[0].source].type != "approval"):
            errors.append(f"{node.label}: HTTP necesita una única entrada directa desde una aprobación.")
        try:
            config = CONFIGS[node.type].model_validate(node.config)
            if node.type == "llm":
                check_schema(config.schema_)
        except (ValidationError, SchemaError, ValueError):
            errors.append(f"{node.label}: revisá la configuración y el esquema del nodo.")
    if len(plan.order) == len(plan.nodes):
        classify_types(plan, errors)
    return list(dict.fromkeys(errors))


def classify_types(plan: Topology, errors: list[str]) -> None:
    # Statically known JSON types only. Dynamic paths are checked by their handlers.
    known = {}
    for node_id in plan.order:
        node = plan.nodes[node_id]
        parents = plan.incoming[node_id]
        source_type = known[parents[0].source] if len(parents) == 1 else None
        config = node.config
        known[node_id] = None
        if node.type in {"llm", "http"}:
            known[node_id] = "object"
        elif node.type in {"condition", "approval"}:
            known[node_id] = source_type
        elif node.type == "transform" and config.get("operation", "template") == "template":
            value = config.get("template")
            if not (isinstance(value, str) and REFERENCE.fullmatch(value)):
                known[node_id] = "object" if isinstance(value, dict) else "scalar"
        if source_type == "scalar" and node.type in {"condition", "output", "transform"} and config.get("path"):
            if node.type != "transform" or config.get("operation") == "select":
                errors.append(f"{node.label}: la ruta requiere un objeto, pero recibe un valor sin propiedades.")
