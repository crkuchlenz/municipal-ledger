"""Load ml_api_ro DSN from platform/.env without printing it."""

from urllib.parse import quote


def load_dsn():
    env = {}
    with open("/workspace/municipal-ledger/platform/.env") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    pw = env["ML_API_RO_PASSWORD"]
    port = env.get("ML_PG_PORT", "5433")
    db = env.get("POSTGRES_DB", "municipal_ledger")
    return f"postgresql://ml_api_ro:{quote(pw, safe='')}@127.0.0.1:{port}/{db}", pw
