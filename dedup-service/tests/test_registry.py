import json
import pytest
from pathlib import Path
from registry import DedupRegistry


def test_empty_registry_on_first_run(tmp_path):
    reg = DedupRegistry(base_path=tmp_path)
    assert reg.lookup_domain("converta.ai") is None


def test_register_new_domain(tmp_path):
    reg = DedupRegistry(base_path=tmp_path)
    reg.register("converta.ai", cnpj="12345678000199", score=0.87, tier="HOT", run_id="run_001")
    entry = reg.lookup_domain("converta.ai")
    assert entry is not None
    assert entry["last_score"] == 0.87
    assert entry["times_seen"] == 1


def test_lookup_by_cnpj_finds_existing_entry(tmp_path):
    reg = DedupRegistry(base_path=tmp_path)
    reg.register("converta.ai", cnpj="12345678000199", score=0.87, tier="HOT", run_id="run_001")
    found = reg.lookup_cnpj("12345678000199")
    assert found is not None
    assert found["domain"] == "converta.ai"


def test_update_existing_entry_increments_times_seen(tmp_path):
    reg = DedupRegistry(base_path=tmp_path)
    reg.register("converta.ai", cnpj=None, score=0.70, tier="WARM", run_id="run_001")
    reg.update("converta.ai", score=0.85, tier="HOT", run_id="run_002")
    entry = reg.lookup_domain("converta.ai")
    assert entry["times_seen"] == 2
    assert entry["last_score"] == 0.85


def test_save_writes_atomic_json(tmp_path):
    reg = DedupRegistry(base_path=tmp_path)
    reg.register("converta.ai", cnpj=None, score=0.80, tier="HOT", run_id="run_001")
    reg.save()
    registry_file = tmp_path / "dedup_registry.json"
    assert registry_file.exists()
    data = json.loads(registry_file.read_text())
    assert "converta.ai" in data


def test_load_reads_existing_registry(tmp_path):
    existing = {"converta.ai": {"last_score": 0.75, "last_tier": "WARM", "times_seen": 1,
                                "first_seen_at": "2026-01-01T00:00:00Z",
                                "last_seen_at": "2026-01-01T00:00:00Z",
                                "last_run_id": "run_000", "cnpj": None}}
    (tmp_path / "dedup_registry.json").write_text(json.dumps(existing))
    reg = DedupRegistry(base_path=tmp_path)
    assert reg.lookup_domain("converta.ai")["last_score"] == 0.75
