from __future__ import annotations

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
)


class BootstrapResult(BaseModel):
    """
    Outcome of one bootstrap run; holds no secrets.

    Attributes:
    ----------
        state_bucket (str):
            Name of the Pulumi state bucket
        backend_url (str):
            Pulumi backend URL for `pulumi login`
        parent_role_arn (str):
            ARN of the parent role
        created_bucket (bool):
            True when this run created the bucket
        created_role (bool):
            True when this run created the parent role

    """

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )

    state_bucket: str = Field(
        ...,
        description="Name of the Pulumi state bucket",
    )
    backend_url: str = Field(
        ...,
        description="Pulumi backend URL for `pulumi login`",
    )
    parent_role_arn: str = Field(
        ...,
        description="ARN of the parent role",
    )
    created_bucket: bool = Field(
        False,
        description="True when this run created the bucket",
    )
    created_role: bool = Field(
        False,
        description="True when this run created the parent role",
    )
