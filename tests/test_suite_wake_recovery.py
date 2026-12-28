"""Wake-up must obtain a fresh portal ticket once, without a redirect loop."""
from types import SimpleNamespace

import pytest
import streamlit.components.v1 as components

from services import suite_sign_in
from ui import navigation


class Stopped(Exception):
    pass


class Params(dict):
    def get_all(self, key):
        return [self[key]] if key in self else []


@pytest.mark.parametrize("retry", [False, True])
def test_expired_launch_refreshes_once_and_removes_credentials(monkeypatch, retry):
    params = Params(suite_ticket="expired-ticket")
    if retry:
        params["suite_retry"] = "1"
    scripts, links, errors = [], [], []
    state = {"user_id": 123}

    def stop():
        raise Stopped()

    def expired(ticket):
        assert ticket == "expired-ticket"
        raise suite_sign_in.SuiteTicketExpired("expired")

    monkeypatch.setattr(navigation, "st", SimpleNamespace(
        query_params=params, session_state=state, info=lambda _: None,
        error=errors.append, link_button=lambda label, url: links.append(url), stop=stop,
    ))
    monkeypatch.setattr(components, "html", lambda script, **kwargs: scripts.append(script))
    monkeypatch.setattr(suite_sign_in, "get_secret", lambda key, default: "https://portal.example.test")
    monkeypatch.setattr(suite_sign_in, "authenticate_suite_ticket", expired)
    with pytest.raises(Stopped):
        navigation.route()
    assert params == {}
    assert state["user_id"] == 123
    assert all("expired-ticket" not in script for script in scripts)
    if retry:
        assert scripts == []
        assert errors
        assert links == ["https://portal.example.test/api/quotation/launch"]
    else:
        assert len(scripts) == 1
        assert 'window.parent.location.replace("https://portal.example.test/api/quotation/launch?retry=1")' in scripts[0]
        navigation._refresh_suite_sign_in(False)
        assert len(scripts) == 1  # session guard also prevents a repeated automatic redirect
