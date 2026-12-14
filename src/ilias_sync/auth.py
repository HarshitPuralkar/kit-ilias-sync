"""KIT credentials in the macOS Keychain, and two PFERD authenticators that read them.

`KeychainPasswordAuthenticator` hands PFERD the KIT username and password.
`TotpKeychainAuthenticator` makes the 6-digit code for the 2FA step of the KIT Shibboleth
login. Neither ever prompts on the terminal: a scheduled run has no terminal, so a missing
or rejected credential fails the run with a clear message instead of hanging.
"""

import asyncio
import time
from configparser import SectionProxy

import keyring
import pyotp
from PFERD.auth import AUTHENTICATORS
from PFERD.auth.authenticator import Authenticator, AuthError, AuthSection
from PFERD.config import Config as PferdConfig

KEYRING_SERVICE = "ilias-sync"
TOTP_KEY_PREFIX = "totp:"
AUTH_TYPE = "totp-keychain"
PASSWORD_AUTH_TYPE = "kit-keychain"


def save_password(username: str, password: str) -> None:
    keyring.set_password(KEYRING_SERVICE, username, password)


def has_password(username: str) -> bool:
    return keyring.get_password(KEYRING_SERVICE, username) is not None


def normalize_secret(secret: str) -> str:
    """Accept the setup key as shown by KIT (spaces, lower case) or a whole otpauth:// link,
    and check it is valid base32."""
    secret = secret.strip()
    if secret.lower().startswith("otpauth://"):
        from urllib.parse import parse_qs, urlparse

        found = parse_qs(urlparse(secret).query).get("secret")
        if not found:
            raise ValueError("That otpauth:// link has no secret= part")
        secret = found[0]
    cleaned = secret.replace(" ", "").replace("-", "").upper()
    try:
        pyotp.TOTP(cleaned).now()
    except Exception as e:  # binascii.Error and friends
        raise ValueError("That does not look like a TOTP setup key (base32 text)") from e
    return cleaned


def save_totp_secret(username: str, secret: str) -> None:
    keyring.set_password(KEYRING_SERVICE, TOTP_KEY_PREFIX + username, normalize_secret(secret))


def load_totp_secret(username: str) -> str | None:
    return keyring.get_password(KEYRING_SERVICE, TOTP_KEY_PREFIX + username)


class KeychainPasswordAuthenticator(Authenticator):
    def __init__(self, name: str, username: str) -> None:
        super().__init__(name)
        self._username = username

    async def credentials(self) -> tuple[str, str]:
        password = keyring.get_password(KEYRING_SERVICE, self._username)
        if password is None:
            raise AuthError("No KIT password in the Keychain. Run `ilias-sync setup` to store it.")
        return self._username, password

    def invalidate_username(self) -> None:
        raise AuthError(f"KIT rejected the username {self._username!r}. Fix `username` in config.toml.")

    def invalidate_password(self) -> None:
        raise AuthError("KIT rejected the password. Run `ilias-sync setup` to store the new one.")

    def invalidate_credentials(self) -> None:
        raise AuthError(
            "KIT rejected the login (password or 2FA code). Run `ilias-sync setup` to update them."
        )


class TotpKeychainAuthSection(AuthSection):
    def username(self) -> str:
        value = self.s.get("username")
        if not value:
            self.missing_value("username")
        return value


class TotpKeychainAuthenticator(Authenticator):
    """Returns the current 6-digit code. Never hands out the same code twice.

    KIT's IdP rejects a code that was already used, so if PFERD has to log in a second
    time within the same 30-second window, we wait for the next one.
    """

    def __init__(self, name: str, username: str, clock=time.time) -> None:
        super().__init__(name)
        self._username = username
        self._clock = clock
        self._last_code: str | None = None

    def _totp(self) -> pyotp.TOTP:
        secret = load_totp_secret(self._username)
        if not secret:
            raise AuthError(
                "No TOTP secret in the Keychain. Run `ilias-sync setup` to store it."
            )
        return pyotp.TOTP(secret)

    async def password(self) -> str:
        totp = self._totp()
        code = totp.at(self._clock())
        if code == self._last_code:
            wait = totp.interval - (self._clock() % totp.interval) + 1
            await asyncio.sleep(wait)
            code = totp.at(self._clock())
        self._last_code = code
        return code

    async def username(self) -> str:
        raise AuthError("The TOTP authenticator has no username")

    async def credentials(self) -> tuple[str, str]:
        raise AuthError("The TOTP authenticator has no username")

    def invalidate_username(self) -> None:
        raise AuthError("The TOTP authenticator has no username")

    def invalidate_password(self) -> None:
        # A rejected code is not fixable by asking again with the same secret.
        raise AuthError("KIT rejected the 2FA code. Check the TOTP secret with `ilias-sync setup`.")

    def invalidate_credentials(self) -> None:
        self.invalidate_password()


def _construct_totp(name: str, section: SectionProxy, config: PferdConfig) -> Authenticator:
    return TotpKeychainAuthenticator(name, TotpKeychainAuthSection(section).username())


def _construct_password(name: str, section: SectionProxy, config: PferdConfig) -> Authenticator:
    # Same section shape: just a username.
    return KeychainPasswordAuthenticator(name, TotpKeychainAuthSection(section).username())


def register() -> None:
    """Make both authenticator types available in PFERD configs. Safe to call twice."""
    AUTHENTICATORS[AUTH_TYPE] = _construct_totp
    AUTHENTICATORS[PASSWORD_AUTH_TYPE] = _construct_password
