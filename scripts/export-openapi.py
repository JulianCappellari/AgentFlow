import json
from pathlib import Path

from agentflow.api import build_app
from agentflow.config import Settings


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "packages/contracts/openapi.json"
    contract = build_app(Settings("", "")).openapi()
    path.write_text(json.dumps(contract, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
