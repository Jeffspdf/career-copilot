import sys
from pathlib import Path

import uvicorn

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.config import Config


if __name__ == "__main__":
    env = Config().values()
    uvicorn.run("backend.api.main:app", host=env.get("BACKEND_HOST") or "127.0.0.1",
                port=int(env.get("BACKEND_PORT") or 8000))
