import keyring
import pytest
from keyring.backend import KeyringBackend


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.store: dict[tuple[str, str], str] = {}

    def get_password(self, service, username):
        return self.store.get((service, username))

    def set_password(self, service, username, password):
        self.store[(service, username)] = password

    def delete_password(self, service, username):
        self.store.pop((service, username), None)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Every test gets its own ~/.ilias-sync and an in-memory Keychain."""
    monkeypatch.setenv("ILIAS_SYNC_HOME", str(tmp_path / "app"))
    kr = MemoryKeyring()
    keyring.set_keyring(kr)
    return kr


@pytest.fixture
def course():
    from ilias_sync.config import parse

    return parse({"root": "/tmp/x", "username": "uabcd", "course": [{"name": "Algorithms II"}]}).courses[0]
