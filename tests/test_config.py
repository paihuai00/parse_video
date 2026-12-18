"""Server credentials stay independent and valid for header transport."""

import pytest

from app.config import Settings


def test_bugpk_key_is_optional_and_does_not_inherit_other_credentials(monkeypatch):
    monkeypatch.setenv("XHS_API_KEY", "caller-only")
    monkeypatch.setenv("IFPHP_API_KEY", "ifphp-only")
    monkeypatch.delenv("BUGPK_API_KEY", raising=False)
    config = Settings.from_env()
    assert config.bugpk_api_key == ""
    monkeypatch.setenv("BUGPK_API_KEY", " bugpk-only ")
    config = Settings.from_env()
    assert config.bugpk_api_key == "bugpk-only"
    assert config.api_key == "caller-only" and config.ifphp_api_key == "ifphp-only"
    assert "bugpk-only" not in repr(config)


@pytest.mark.parametrize("key", ["key\r\nHeader:value", "内部key", "bad key", "key\x7f"])
def test_bugpk_key_rejects_unsafe_header_values_without_disclosing_value(key):
    with pytest.raises(RuntimeError) as error:
        Settings(api_key="test", bugpk_api_key=key)
    assert key not in str(error.value)
