"""Startup must not initialize document editors before an employee chooses one."""
import subprocess
import sys
from types import SimpleNamespace


def test_navigation_import_does_not_load_document_screens():
    result = subprocess.run(
        [sys.executable, '-c', 'import ui.navigation, sys; assert not any(n.startswith("ui.screens.") for n in sys.modules)'],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr


def test_screen_loads_at_render_time_and_passes_the_current_user(monkeypatch):
    from ui import navigation
    loaded = []
    user = object()
    def load(name):
        loaded.append(name)
        return SimpleNamespace(render=lambda actor: actor)
    monkeypatch.setattr(navigation, 'import_module', load)
    render = navigation.screen('quotation_editor')
    assert loaded == []
    assert render(user) is user
    assert loaded == ['ui.screens.quotation_editor']
