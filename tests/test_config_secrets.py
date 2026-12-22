from pydantic import SecretStr

from app.core.config import secret_value


def test_secret_value_unwraps_only_nonempty_configured_secrets():
    assert secret_value(SecretStr("configured-secret")) == "configured-secret"
    assert secret_value(None) is None
    assert secret_value(SecretStr("")) is None
