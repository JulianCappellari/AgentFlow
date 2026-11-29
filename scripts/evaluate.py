"""Frozen-dataset evaluation of the support classifier (section 10 protocol).

Each case runs --repeats times to expose variability, results are compared with a fixed deterministic baseline,
and a sample is exported for manual review so the model is never judged only by another model.
"""
import argparse
import asyncio
import json
import re
from collections import Counter
from pathlib import Path
from statistics import median, quantiles

from agentflow.config import ROOT, Settings
from agentflow.fixtures import SUPPORT_PROMPT, fixture
from agentflow.integrations import NodeError, OllamaProvider


DATASET = ROOT / "evals/datasets/support-v1.json"
# Fixed keyword baseline. Written before looking at model outputs and never tuned on the test set.
SCOPE = re.compile(r"\b(tod[oa]s?|entero|entera|ning[uú]n|every|all|entire|whole|organizaci[oó]n|regiones|regions)\b", re.I)
IMPACT = re.compile(r"(ca[ií]d|no funciona|unavailable|down|outage|perdi|perdier|lost|503|500|fall[oó]|bloque)", re.I)


def baseline(ticket: str) -> str:
    words = re.findall(r"\w+", ticket)
    if len(words) < 6:
        return "unknown"
    if SCOPE.search(ticket) and IMPACT.search(ticket):
        return "critical"
    return "normal"


async def evaluate(args):
    settings = Settings("unused", "unused", model=args.model)
    provider = OllamaProvider(settings)
    config = fixture("support_ai", settings.model)["nodes"][1]["config"]
    cases = json.loads(DATASET.read_text(encoding="utf-8-sig"))
    rows = []
    for position, (expected, ticket) in enumerate(cases, 1):
        row = {"case": position, "expected": expected, "baseline": baseline(ticket), "attempts": []}
        for _ in range(args.repeats):
            try:
                result, metrics = await provider.chat(config, {"ticket": ticket})
                row["attempts"].append({"priority": result["priority"], "summary": result["summary"], "metrics": metrics})
            except NodeError as exc:
                row["attempts"].append({"error": exc.code})
                if position == 1 and exc.code in {"MODEL_UNAVAILABLE", "MODEL_NOT_INSTALLED"}:
                    raise SystemExit(exc.code) from exc
        labels = [item.get("priority") for item in row["attempts"]]
        row["consistent"] = len(set(labels)) == 1
        row["majority"] = Counter(labels).most_common(1)[0][0]
        rows.append(row)
        if position % 10 == 0:
            print(f"{position}/{len(cases)}", flush=True)

    attempts = [item for row in rows for item in row["attempts"]]
    valid = [item for item in attempts if "priority" in item]
    warm = [item["metrics"]["first_token_ms"] for row in rows[1:] for item in row["attempts"]
            if "priority" in item and item["metrics"]["first_token_ms"] is not None]
    per_repeat = [sum(row["attempts"][index].get("priority") == row["expected"] for row in rows)
                  for index in range(args.repeats)]
    report = {
        "dataset": DATASET.relative_to(ROOT).as_posix(), "prompt": SUPPORT_PROMPT.relative_to(ROOT).as_posix(),
        "model": settings.model, "context": settings.context, "temperature": 0, "cases": len(cases), "repeats": args.repeats,
        "calls": len(attempts), "valid_calls": len(valid),
        "correct_calls": sum(item.get("priority") == row["expected"] for row in rows for item in row["attempts"]),
        "correct_per_repeat": per_repeat,
        "consistent_cases": sum(row["consistent"] for row in rows),
        "majority_correct": sum(row["majority"] == row["expected"] for row in rows),
        "baseline_correct": sum(row["baseline"] == row["expected"] for row in rows),
        "baseline_by_class": {label: f"{sum(r['baseline'] == label for r in rows if r['expected'] == label)}/"
                              f"{sum(r['expected'] == label for r in rows)}" for label in ("critical", "normal", "unknown")},
        "warm_first_token_ms_median": median(warm) if warm else None,
        "warm_first_token_ms_p95": round(quantiles(warm, n=20)[18]) if len(warm) >= 2 else None,
        "rows": rows,
    }
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_review(args.review, rows, cases, report)
    print(json.dumps({key: value for key, value in report.items() if key != "rows"}, ensure_ascii=False))


def write_review(path: Path, rows, cases, report):
    # Every fifth case, all classes represented. A person fills the last two columns.
    sample = rows[::5]
    lines = [
        "# Revisión manual · clasificador de soporte", "",
        f"Modelo `{report['model']}`, prompt `{report['prompt']}`, {report['repeats']} repeticiones por caso, temperatura 0. "
        "Muestra fija: uno de cada cinco casos del conjunto congelado.", "",
        "Completá **Revisión** con `ok` o `desacuerdo` y explicá el motivo. Evaluá si la prioridad es razonable para el ticket "
        "y si el resumen es fiel, breve y no agrega datos.", "",
        "| Caso | Ticket | Esperado | Modelo (3 corridas) | Resumen (1.ª corrida) | Revisión | Motivo |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in sample:
        ticket = cases[row["case"] - 1][1].replace("|", "\\|")
        labels = ", ".join(item.get("priority", item.get("error", "?")) for item in row["attempts"])
        summary = row["attempts"][0].get("summary", "—").replace("|", "\\|")
        lines.append(f"| {row['case']} | {ticket} | {row['expected']} | {labels} | {summary} |  |  |")
    lines += ["", "Desacuerdos encontrados: _pendiente de revisión humana_.", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.5:9b")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, default=ROOT / "evals" / f"{SUPPORT_PROMPT.stem}-x3.json")
    parser.add_argument("--review", type=Path, default=ROOT / "evals" / f"manual-review-{SUPPORT_PROMPT.stem}.md")
    asyncio.run(evaluate(parser.parse_args()))
