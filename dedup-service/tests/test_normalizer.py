from normalizer import normalize_domain


def test_strips_www():
    assert normalize_domain("www.converta.ai") == "converta.ai"

def test_strips_https():
    assert normalize_domain("https://converta.ai") == "converta.ai"

def test_strips_subdomain():
    assert normalize_domain("app.converta.ai") == "converta.ai"

def test_strips_path():
    assert normalize_domain("https://converta.ai/sobre") == "converta.ai"

def test_already_normalized():
    assert normalize_domain("converta.ai") == "converta.ai"

def test_none_returns_none():
    assert normalize_domain(None) is None

def test_empty_string_returns_none():
    assert normalize_domain("") is None
