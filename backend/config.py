from pathlib import Path
import yaml

from . import env as _env  # noqa: F401 — side effect: load .env into os.environ

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: str | Path | None = None) -> dict:
    p = Path(path) if path else ROOT / "config" / "config.yaml"
    with p.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


CONFIG = load_config()
