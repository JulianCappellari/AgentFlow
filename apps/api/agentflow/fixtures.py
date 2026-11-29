from .config import ROOT


SUPPORT_PROMPT = ROOT / "prompts/support-v2.txt"

CLASSIFICATION_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "priority": {"type": "string", "enum": ["critical", "normal", "unknown"]},
        "summary": {"type": "string", "minLength": 1, "maxLength": 240},
    },
    "required": ["priority", "summary"],
}


def fixture(template, model):
    def node(key, kind, label, x, y, **config):
        return {"id": key, "type": kind, "label": label, "position": {"x": x, "y": y}, "config": config}

    if template == "blank":
        return {"nodes": [node("input", "trigger", "Inicio manual", 0, 0)], "edges": []}
    if template == "support_ai":
        classify = node("classify", "llm", "Clasificar ticket", 280, 0, model=model, max_tokens=192,
                        timeout=75, schema=CLASSIFICATION_SCHEMA,
                        prompt=SUPPORT_PROMPT.read_text(encoding="utf-8-sig").strip())
    else:
        classify = node("classify", "transform", "Leer prioridad", 280, 0, operation="template",
                        template={"priority": "$input.priority", "summary": "$input.ticket"})
    nodes = [
        node("input", "trigger", "Nuevo ticket", 0, 0),
        classify,
        node("route", "condition", "¿Es crítico?", 560, 0, path="priority", operator="equals", value="critical"),
        node("review", "approval", "Revisar ticket", 840, -87, message="Revisá la clasificación antes de registrar el ticket crítico."),
        node("output", "output", "Guardar resultado", 1120, 0),
    ]
    connections = [
        ("input", "classify", None), ("classify", "route", None), ("route", "review", "true"),
        ("route", "output", "false"), ("review", "output", None),
    ]
    return {"nodes": nodes, "edges": [
        {"id": f"e-{index}", "source": source, "target": target, "branch": branch}
        for index, (source, target, branch) in enumerate(connections)
    ]}
