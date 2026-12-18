"""Render every Streamlit page headlessly against a fresh SYNTHETIC demo DB."""
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["roster", "collect", "posts", "review", "export_page"]


@pytest.fixture(scope="module", autouse=True)
def demo_env(tmp_path_factory):
    d = tmp_path_factory.mktemp("ui")
    os.environ["MLSBRAND_DEMO_DB_PATH"] = str(d / "demo.sqlite")
    os.environ["MLSBRAND_DB_PATH"] = str(d / "study.sqlite")
    import importlib

    import mlsbrand.config as cfg
    importlib.reload(cfg)
    import app_pages.common as common
    importlib.reload(common)
    yield
    os.environ.pop("MLSBRAND_DEMO_DB_PATH")
    os.environ.pop("MLSBRAND_DB_PATH")


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_without_exception(page, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.chdir(ROOT)
    at = AppTest.from_file(str(ROOT / "app_pages" / f"{page}.py"), default_timeout=30)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("SYNTHETIC" in w.value for w in at.warning)


def test_live_collection_blocked_by_default(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.chdir(ROOT)
    monkeypatch.delenv("LIVE_COLLECTION_ENABLED", raising=False)
    at = AppTest.from_file(str(ROOT / "app_pages" / "collect.py"), default_timeout=30)
    at.run()
    at.radio[0].set_value("Meta Business Discovery API (live — disabled until approved)").run()
    assert not at.exception
    errors = " ".join(e.value for e in at.error)
    assert "LIVE_COLLECTION_ENABLED" in errors and "synthetic demo" in errors
    btn = [b for b in at.button if b.label == "Start bounded collection"][0]
    assert btn.disabled


def test_study_db_page_renders_empty(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.chdir(ROOT)
    at = AppTest.from_file(str(ROOT / "app_pages" / "roster.py"), default_timeout=30)
    at.session_state["db_kind"] = "Study (real data)"
    at.run()
    assert not at.exception
    assert any("No players yet" in i.value for i in at.info)


def test_coding_flow_saves_independent_coding(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.chdir(ROOT)
    at = AppTest.from_file(str(ROOT / "app_pages" / "review.py"), default_timeout=30)
    at.run()
    at.text_input(key="coder_id").set_value("coderA").run()
    assert not at.exception
    sb = {s.label: s for s in at.selectbox}
    sb["primary_theme"].set_value("commercial")
    sb["sponsorship_classification"].set_value("confirmed_observable_evidence")
    at.button[-1].click().run()   # form submit with no evidence -> must be refused
    assert any("requires evidence" in e.value for e in at.error)
    from app_pages.common import get_conn  # same cached connection as the page
    n = get_conn().execute("SELECT COUNT(*) FROM coding WHERE coder_id='coderA'").fetchone()[0]
    assert n == 0
    sb = {s.label: s for s in at.selectbox}
    sb["sponsorship_classification"].set_value("ambiguous")
    at.button[-1].click().run()
    assert any("Saved" in s.value for s in at.success)
