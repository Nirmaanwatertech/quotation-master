"""Quotation History must survive restarts: the hosted app warns when it has no lasting database."""
from database.connection import database_is_temporary

NEON = 'postgresql://user:secret@example.neon.tech/neondb?options=-csearch_path%3Dquotation'


def test_hosted_app_on_a_local_file_is_temporary():
    assert database_is_temporary('sqlite:////home/appuser/.local/share/nirmaan.db', '/mount/src/quotation-master')


def test_hosted_app_on_neon_is_kept():
    assert not database_is_temporary(NEON, '/mount/src/quotation-master')


def test_a_local_computer_may_use_a_file():
    assert not database_is_temporary('sqlite:////Users/demo/nirmaan.db', '/Users/demo/quotation-master')


def test_warning_shows_on_every_page_when_history_would_be_lost(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path / "db.sqlite"}')
    import database.connection as connection
    monkeypatch.setattr(connection, 'database_is_temporary', lambda *a, **k: True)
    app = AppTest.from_file('../app.py', default_timeout=30).run()
    assert any('Quotation History is not being kept' in e.value for e in app.error)
    monkeypatch.setattr(connection, 'database_is_temporary', lambda *a, **k: False)
    app = AppTest.from_file('../app.py', default_timeout=30).run()
    assert not any('Quotation History is not being kept' in e.value for e in app.error)
