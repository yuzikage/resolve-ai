from backend.main import app


def test_application_imports():
    assert app.title == "Resolve AI"
