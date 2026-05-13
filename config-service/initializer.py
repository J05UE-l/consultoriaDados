import json
from pathlib import Path
from models.config import RunConfig
from deriver import derive_fields


class RunAlreadyExistsError(Exception):
    pass


def initialize_run(config: RunConfig, base_path: str = "./outputs") -> Path:
    config = derive_fields(config)
    run_dir = Path(base_path) / config.run_id

    if run_dir.exists():
        raise RunAlreadyExistsError(f"Run folder already exists: {run_dir}")

    run_dir.mkdir(parents=True)
    config_path = run_dir / "run_config.json"
    config_path.write_text(
        json.dumps(config.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return run_dir
