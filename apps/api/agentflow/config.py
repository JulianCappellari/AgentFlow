import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[3]
OPERATOR = "00000000-0000-4000-8000-000000000001"


@dataclass(frozen=True)
class Settings:
    database_url: str = field(repr=False)
    access_key: str = field(repr=False)
    public_origin: str = "http://127.0.0.1:3000"
    ollama_url: str = "http://127.0.0.1:11434"
    model: str = "qwen3.5:9b"
    context: int = 4096
    run_limit: int = 2000
    active_limit: int = 20
    connectors: dict[str, str] = field(default_factory=dict)
    llm_slots: int = 1
    cpu_slots: int = 3
    retention_days: int = 90

    @classmethod
    def load(cls) -> "Settings":
        get = os.environ.get
        database_url = get("DATABASE_URL", "")
        access_key = get("AGENTFLOW_ACCESS_KEY", "")
        if not database_url or len(access_key) < 32:
            raise RuntimeError("Configure DATABASE_URL and an AGENTFLOW_ACCESS_KEY of at least 32 characters.")
        origin = get("PUBLIC_ORIGIN", "http://127.0.0.1:3000").rstrip("/")
        parsed = urlsplit(origin)
        if parsed.scheme not in {"http", "https"} or parsed.hostname not in {"127.0.0.1", "localhost"} or parsed.path or parsed.query or parsed.fragment or parsed.username:
            raise RuntimeError("PUBLIC_ORIGIN must be a loopback origin.")
        connectors = json.loads(get("AGENTFLOW_CONNECTORS", "{}"))
        if not isinstance(connectors, dict) or any(not isinstance(value, str) for value in connectors.values()):
            raise RuntimeError("AGENTFLOW_CONNECTORS must map aliases to fixed URLs.")
        context = int(get("MAX_CONTEXT", "4096"))
        active_limit = int(get("MAX_ACTIVE_RUNS", "20"))
        run_limit = int(get("MAX_STORED_RUNS", "2000"))
        if not 4096 <= context <= 8192 or not 1 <= active_limit <= run_limit:
            raise RuntimeError("Invalid context or run limits.")
        llm_slots = int(get("MAX_CONCURRENT_LLM", "1"))
        cpu_slots = int(get("MAX_CPU_TASKS", "3"))
        retention_days = int(get("RETENTION_DAYS", "90"))
        if not 1 <= llm_slots <= 2 or not 1 <= cpu_slots <= 8 or not 0 <= retention_days <= 3650:
            raise RuntimeError("MAX_CONCURRENT_LLM must be 1-2, MAX_CPU_TASKS 1-8 and RETENTION_DAYS 0-3650.")
        return cls(database_url, access_key, origin, get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
                   get("MODEL_TAG", "qwen3.5:9b"), context, run_limit, active_limit, connectors,
                   llm_slots, cpu_slots, retention_days)
