from fastapi.testclient import TestClient
from main import app


def test_enrich_run_endpoint_exists():
    client = TestClient(app)
    # endpoint should accept POST /enrich/run
    # Since we can't actually run the pipeline in tests (needs file system),
    # just verify the app is importable and has the endpoint registered
    routes = [r.path for r in app.routes]
    assert "/enrich/run" in routes
