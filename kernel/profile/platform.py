from __future__ import annotations

from typing import ClassVar

from ._base import BaseProfile


class PlatformProfile(BaseProfile):
    """
    Settings of one platform, i.e. one project.

    It has no fields of its own beyond the common ones. The platform's accounts
    and modules live in the `accounts/` and `modules/` folders next to it.

    Files:
    ----------
    ```
    <home>/platforms/<platform name>/platform.yml
    <home>/platforms/<platform name>/platform.env
    ```

    """

    kind: ClassVar[str] = "platform"

    # [parent]: code(str)
    # [parent]: name(str | None) = None
    # [parent]: alias(str | None) = None
    # [parent]: description(str | None) = None
    # [parent]: resources(Mapping[str, Any]) = {}
    # [parent]: tags(Mapping[str, str]) = {}
