from __future__ import annotations

from pathlib import Path

from kernel.project.node import Account
from kernel.project.profile import AccountProfile


def _make_account(root: Path, dirname: str, text: str) -> Path:
    _home = root / dirname
    _home.mkdir(parents=True)
    (_home / "account.yml").write_text(text, encoding="utf-8")
    return _home


class TestAccount:
    def test_profile_class(self):
        assert Account.profile_class is AccountProfile

    def test_profile_is_account_profile(self, tmp_path: Path):
        _home = _make_account(
            tmp_path,
            "a",
            "account:\n  code: a1\n  account: '123456789012'\n  region: ap-southeast-2\n",
        )
        _node = Account(_home)
        assert isinstance(_node.profile, AccountProfile)
        assert _node.profile.account == "123456789012"
        assert _node.profile.region == "ap-southeast-2"
