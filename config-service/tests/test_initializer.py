import json
import pytest
from pathlib import Path
from models.config import RunConfig
from initializer import initialize_run, RunAlreadyExistsError
from tests.test_models import VALID_PAYLOAD


def test_creates_run_folder(tmp_path):
    config = RunConfig(**VALID_PAYLOAD)
    initialize_run(config, base_path=str(tmp_path))
    run_dir = tmp_path / "run_001"
    assert run_dir.is_dir()


def test_writes_run_config_json(tmp_path):
    config = RunConfig(**VALID_PAYLOAD)
    initialize_run(config, base_path=str(tmp_path))
    config_file = tmp_path / "run_001" / "run_config.json"
    assert config_file.exists()
    data = json.loads(config_file.read_text())
    assert data["run_id"] == "run_001"


def test_raises_if_run_already_exists(tmp_path):
    config = RunConfig(**VALID_PAYLOAD)
    initialize_run(config, base_path=str(tmp_path))
    with pytest.raises(RunAlreadyExistsError):
        initialize_run(config, base_path=str(tmp_path))


def test_written_config_includes_derived_fields(tmp_path):
    config = RunConfig(**VALID_PAYLOAD)
    initialize_run(config, base_path=str(tmp_path))
    data = json.loads((tmp_path / "run_001" / "run_config.json").read_text())
    assert data["guardrails"]["hard_filters"]["founded_year_min"] is not None
    assert data["guardrails"]["hard_filters"]["founded_year_max"] is not None
