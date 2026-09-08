import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "reporting-service"))

from config import Settings


def test_settings_defaults():
    s = Settings()
    assert s.top_leads_count == 15
    assert s.output_base_path == "./outputs"
