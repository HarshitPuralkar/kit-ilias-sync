import asyncio

import pyotp
import pytest
from PFERD.auth.authenticator import AuthError

from ilias_sync import auth

SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"


def test_secret_normalized_and_validated():
    auth.save_totp_secret("u", "jbsw y3dp ehpk 3pxp jbsw y3dp ehpk 3pxp")
    assert auth.load_totp_secret("u") == SECRET
    with pytest.raises(ValueError):
        auth.save_totp_secret("u", "not base32 !!")


def test_totp_code_matches_and_never_repeats(monkeypatch):
    auth.save_totp_secret("u", SECRET)
    t = [1_000_000.0]
    a = auth.TotpKeychainAuthenticator("auth:2fa", "u", clock=lambda: t[0])
    first = asyncio.run(a.password())
    assert first == pyotp.TOTP(SECRET).at(t[0])

    async def fake_sleep(s):
        t[0] += s

    monkeypatch.setattr(auth.asyncio, "sleep", fake_sleep)
    second = asyncio.run(a.password())
    assert second != first and second == pyotp.TOTP(SECRET).at(t[0])


def test_missing_credentials_fail_instead_of_prompting():
    with pytest.raises(AuthError):
        asyncio.run(auth.TotpKeychainAuthenticator("x", "nobody").password())
    with pytest.raises(AuthError):
        asyncio.run(auth.KeychainPasswordAuthenticator("x", "nobody").credentials())
    with pytest.raises(AuthError):
        auth.KeychainPasswordAuthenticator("x", "u").invalidate_credentials()


def test_password_roundtrip():
    auth.save_password("u", "hunter2")
    assert asyncio.run(auth.KeychainPasswordAuthenticator("x", "u").credentials()) == ("u", "hunter2")


def test_registered_with_pferd():
    from PFERD.auth import AUTHENTICATORS

    auth.register()
    assert auth.AUTH_TYPE in AUTHENTICATORS and auth.PASSWORD_AUTH_TYPE in AUTHENTICATORS


def test_otpauth_link_is_accepted():
    from ilias_sync import auth as a

    key = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
    link = f"otpauth://totp/KIT:uxxxx?secret={key.lower()}&issuer=KIT&period=30"
    assert a.normalize_secret(link) == key
