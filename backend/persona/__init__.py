from pathlib import Path
import yaml
from ..config import CONFIG, ROOT


def load_persona() -> dict:
    p = ROOT / CONFIG["persona"]["file"]
    with p.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    data.setdefault("master_title", "ご主人様")
    data["system_prompt"] = data["system_prompt"].format(
        name=data["name"],
        master_title=data["master_title"],
    )
    return data
