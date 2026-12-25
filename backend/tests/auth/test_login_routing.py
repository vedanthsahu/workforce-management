from types import SimpleNamespace

import pytest

from backend.api.routes import sso as sso_routes
from backend.core import sso


@pytest.mark.parametrize(
    ("hostname", "login_url", "email", "uses_gateway"),
    [
        ("example.com", "https://sso.example.com/login", "ann@example.com", True),
        ("example.com", "https://sso.example.com/login", "ann@other.example", False),
        # Half-finished settings must not send anybody to an unknown address
        ("example.com", None, "ann@example.com", False),
        (None, "https://sso.example.com/login", "ann@example.com", False),
    ],
)
def test_the_gateway_is_used_only_when_it_is_fully_configured(
    monkeypatch, hostname, login_url, email, uses_gateway
):
    settings = SimpleNamespace(
        gateway_sso_hostname=hostname,
        gateway_sso_login_url=login_url,
        backend_base_url="https://api.example.com",
    )
    monkeypatch.setattr(sso_routes, "get_settings", lambda: settings)
    monkeypatch.setattr(sso, "get_settings", lambda: settings)
    monkeypatch.setattr(sso_routes, "build_auth_cookie_settings", lambda max_age: {"max_age": max_age})
    monkeypatch.setattr(sso_routes, "build_auth_url", lambda: ("https://microsoft.example/authorize", "state"))

    location = sso_routes.auth_login(email).headers["location"]

    assert location.startswith("https://sso.example.com/login?redirectUI=") is uses_gateway
    assert location.startswith("https://microsoft.example/") is not uses_gateway
