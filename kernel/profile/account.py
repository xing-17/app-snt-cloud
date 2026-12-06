from __future__ import annotations

from typing import (
    ClassVar,
)

from pydantic import Field

from ._base import BaseProfile


class AccountProfile(BaseProfile):
    """
    Settings of one AWS account: which account it is and where it runs.

    Files:
    ----------
    ```
    <home>/platforms/<platform name>/accounts/<account name>/account.yml
    <home>/platforms/<platform name>/accounts/<account name>/account.env
    ```

    Args:
    ----------
    account (str):
        AWS account ID, 12 digits
    region (str):
        AWS region, e.g. `ap-southeast-2`

    """

    kind: ClassVar[str] = "account"

    # [parent]: code(str)
    # [parent]: name(str | None) = None
    # [parent]: alias(str | None) = None
    # [parent]: description(str | None) = None
    # [parent]: resources(Mapping[str, Any]) = {}
    # [parent]: tags(Mapping[str, str]) = {}
    account: str = Field(
        ...,
        description="Provider account ID",
        pattern=r"^\d{12}$",
    )
    region: str = Field(
        ...,
        description="Account region",
        pattern=r"^[a-z]{2}(-[a-z]+)+-\d$",
    )
