import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from creds import load_dsn  # noqa: E402  (import after sys.path setup)

os.environ["ML_API_DSN"], _ = load_dsn()
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import uvicorn  # noqa: E402  (import after sys.path setup)

uvicorn.run("app.main:app", host="127.0.0.1", port=8000, log_level="warning")
