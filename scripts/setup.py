import secrets
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def setup():
    config = ROOT / ".env"
    try:
        # Exclusive creation preserves every existing configuration.
        with config.open("x", encoding="utf-8") as file:
            file.write(f"POSTGRES_PASSWORD={secrets.token_hex(24)}\n")
            file.write(f"AGENTFLOW_ACCESS_KEY={secrets.token_urlsafe(32)}\n")
            file.write("PUBLIC_ORIGIN=http://127.0.0.1:3000\nMODEL_TAG=qwen3.5:9b\nMAX_CONTEXT=4096\n")
            file.write('AGENTFLOW_CONNECTORS={}\n')
    except FileExistsError:
        print("Existing .env preserved.")
    else:
        print("Created .env. Use its AGENTFLOW_ACCESS_KEY value to sign in.")


if __name__ == "__main__":
    setup()
