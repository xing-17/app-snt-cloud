from __future__ import annotations

from typing import (
    ClassVar,
)

from pydantic import BaseModel, ConfigDict, Field

from ._base import BaseProfile


class AccountBootstrap(BaseModel):
    """
    Optional `bootstrap` overrides of an account; unset means the default.

    Args:
    ----------
    state_bucket (str | None):
        Pulumi state bucket, default `<platform code>-<account code>-pulumi-states`
    parent_role (str | None):
        Parent role name, default `PulumiDeployParentRole`

    """

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )

    state_bucket: str | None = Field(
        default=None,
        description="State bucket name, default derived from platform and account codes",
        pattern=r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$",
    )
    parent_role: str | None = Field(
        default=None,
        description="Parent role name, default PulumiDeployParentRole",
        pattern=r"^[\w+=,.@-]{1,64}$",
    )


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
    bootstrap (AccountBootstrap):
        Overrides of the bootstrap names, default is empty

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
    bootstrap: AccountBootstrap = Field(
        default_factory=AccountBootstrap,
        description="Bootstrap name overrides, default is empty",
    )
