from __future__ import annotations

import os
from pathlib import Path
from textwrap import dedent

import pytest
from omegaconf.errors import ReadonlyConfigError

from engine.stack.context import StackContext
from engine.workspace import NotFoundError, StackCoord, Workspace
from engine.workspace import workspace as workspace_module


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8")


@pytest.fixture
def home(tmp_path: Path) -> Path:
    _home = tmp_path / "app"
    _platform = _home / "platforms" / "snt"
    _write(
        _platform / "platform.yml",
        """
        platform:
          code: snt
          name: snt-cloud
          tags:
            env: base
            owner: platform
          resources:
            bucket:
              data:
                name: platform-data
                versioning: true
            ids: [1, 2]
        """,
    )
    _write(_platform / "platform.env", "A=platform\nB=platform\n")
    _write(
        _platform / "accounts" / "prod" / "account.yml",
        """
        account:
          code: prod
          account: "123456789012"
          region: ap-southeast-2
          tags:
            env: prod
          resources:
            bucket:
              data:
                name: prod-data
        """,
    )
    _write(_platform / "accounts" / "prod" / "account.env", "B=account\nC=account\n")
    _write(
        _platform / "accounts" / "dev" / "account.yml",
        """
        account:
          code: dev
          account: "210987654321"
          region: us-east-1
        """,
    )
    _write(
        _platform / "modules" / "storage" / "module.yml",
        """
        module:
          code: storage
          tags:
            owner: storage
          resources:
            alias: ${bucket.data.name}
            bucket:
              data:
                versioning: false
        """,
    )
    _write(_platform / "modules" / "storage" / "module.env", "C=module\n")
    _write(
        _platform / "modules" / "app" / "module.yml",
        """
        module:
          code: app
          upstream_modules: [storage]
        """,
    )
    return _home


@pytest.fixture
def workspace(home: Path, monkeypatch: pytest.MonkeyPatch) -> Workspace:
    # The app root is derived from this module's `__file__`, so fake it to point at `home`
    monkeypatch.setattr(
        workspace_module,
        "__file__",
        str(home / "engine" / "workspace" / "workspace.py"),
    )
    return Workspace()


@pytest.fixture
def context(workspace: Workspace) -> StackContext:
    return StackContext.from_workspace("snt", "prod", "storage", workspace=workspace)


@pytest.fixture
def default_workspace(workspace: Workspace, monkeypatch: pytest.MonkeyPatch) -> Workspace:
    monkeypatch.setattr(Workspace, "load", classmethod(lambda cls: workspace))
    return workspace


class TestInit:
    def test_holds_the_nodes(self, context: StackContext, workspace: Workspace):
        _platform = workspace.get_platform("snt")
        assert context.platform is _platform
        assert context.account is _platform.get_account("prod")
        assert context.module is _platform.get_module("storage")

    def test_stackcoord(self, context: StackContext):
        assert context.stackcoord == StackCoord(platform="snt", account="prod", module="storage")

    def test_names(self, context: StackContext):
        assert context.stackname == "snt-prod-storage-stack"
        assert context.project == "storage"
        assert context.qualified_stackname == "organization/storage/snt-prod-storage-stack"

    def test_account_attributes(self, context: StackContext):
        assert context.account_id == "123456789012"
        assert context.region == "ap-southeast-2"

    def test_homepath_is_module_directory(self, context: StackContext, workspace: Workspace):
        assert context.homepath == workspace.homepath / "platforms" / "snt" / "modules" / "storage"


class TestLayers:
    def test_later_resource_layer_wins_and_merges_deeply(self, context: StackContext):
        assert context.get_resources(["bucket", "data"]) == {
            "name": "prod-data",
            "versioning": False,
        }

    def test_lower_layer_resources_are_kept(self, context: StackContext):
        assert context.get_resources(["ids"]) == [1, 2]

    def test_tags_layered(self, context: StackContext):
        assert context.get_tags() == {"env": "prod", "owner": "storage"}

    def test_dotenv_layered(self, context: StackContext):
        assert context.dotenv == {"A": "platform", "B": "account", "C": "module"}

    def test_dotenv_is_a_copy(self, context: StackContext):
        context.dotenv["A"] = "changed"
        assert context.dotenv["A"] == "platform"

    def test_resources_are_read_only(self, context: StackContext):
        with pytest.raises(ReadonlyConfigError):
            context.resources["new"] = 1

    def test_tags_are_read_only(self, context: StackContext):
        with pytest.raises(ReadonlyConfigError):
            context.tags["new"] = "x"


class TestFromStackcoord:
    def test_builds_from_coord(self, workspace: Workspace):
        _coord = StackCoord(platform="snt", account="dev", module="storage")
        _context = StackContext.from_stackcoord(_coord, workspace=workspace)
        assert _context.stackcoord == _coord
        assert _context.region == "us-east-1"

    def test_defaults_to_loaded_workspace(self, default_workspace: Workspace):
        _coord = StackCoord(platform="snt", account="prod", module="storage")
        assert StackContext.from_stackcoord(_coord).platform is default_workspace.get_platform(
            "snt"
        )

    def test_unknown_platform_raises(self, workspace: Workspace):
        with pytest.raises(NotFoundError, match="Platform.*'nope'"):
            StackContext.from_workspace("nope", "prod", "storage", workspace=workspace)

    def test_unknown_account_raises(self, workspace: Workspace):
        with pytest.raises(NotFoundError, match="Account.*'nope'"):
            StackContext.from_workspace("snt", "nope", "storage", workspace=workspace)

    def test_unknown_module_raises(self, workspace: Workspace):
        with pytest.raises(NotFoundError, match="Module.*'nope'"):
            StackContext.from_workspace("snt", "prod", "nope", workspace=workspace)


class TestFromWorkspace:
    def test_selects_the_account(self, workspace: Workspace):
        _context = StackContext.from_workspace("snt", "dev", "storage", workspace=workspace)
        assert _context.stackname == "snt-dev-storage-stack"
        assert _context.account_id == "210987654321"

    def test_defaults_to_loaded_workspace(self, default_workspace: Workspace):
        _context = StackContext.from_workspace("snt", "prod", "storage")
        assert _context.stackname == "snt-prod-storage-stack"


class TestFromStack:
    def test_finds_the_stack(self, workspace: Workspace):
        _context = StackContext.from_stack("snt-prod-storage-stack", "storage", workspace=workspace)
        assert _context.stackcoord == StackCoord(platform="snt", account="prod", module="storage")

    def test_defaults_to_loaded_workspace(self, default_workspace: Workspace):
        _context = StackContext.from_stack("snt-dev-storage-stack", "storage")
        assert _context.account.code == "dev"

    def test_unknown_stack_raises(self, workspace: Workspace):
        with pytest.raises(NotFoundError, match="Stack.*nope"):
            StackContext.from_stack("nope", "storage", workspace=workspace)

    def test_project_mismatch_raises(self, workspace: Workspace):
        with pytest.raises(NotFoundError, match="project 'storage', not 'network'"):
            StackContext.from_stack("snt-prod-storage-stack", "network", workspace=workspace)


class TestGetResources:
    def test_no_keys_returns_everything(self, context: StackContext):
        assert context.get_resources() == {
            "alias": "prod-data",
            "bucket": {"data": {"name": "prod-data", "versioning": False}},
            "ids": [1, 2],
        }

    def test_leaf_value(self, context: StackContext):
        assert context.get_resources(["bucket", "data", "name"]) == "prod-data"

    def test_str_is_a_single_key(self, context: StackContext):
        assert context.get_resources("ids") == [1, 2]
        assert context.get_resources("bucket") == context.get_resources(["bucket"])

    def test_str_is_not_split_into_characters(self, context: StackContext):
        with pytest.raises(NotFoundError, match="Resource 'bucket.data' not found"):
            context.get_resources("bucket.data")

    def test_empty_list_returns_everything(self, context: StackContext):
        assert context.get_resources([]) == context.get_resources()

    def test_returns_plain_container(self, context: StackContext):
        _node = context.get_resources(["bucket", "data"])
        assert type(_node) is dict
        _node["name"] = "changed"
        assert context.get_resources(["bucket", "data", "name"]) == "prod-data"

    def test_interpolation_is_resolved(self, context: StackContext):
        assert context.get_resources(["alias"]) == "prod-data"

    def test_unknown_key_raises(self, context: StackContext):
        with pytest.raises(NotFoundError, match="Resource 'nope' not found"):
            context.get_resources(["nope"])

    def test_unknown_nested_key_raises(self, context: StackContext):
        with pytest.raises(NotFoundError, match="Resource 'bucket.nope' not found"):
            context.get_resources(["bucket", "nope"])

    def test_key_below_a_leaf_raises(self, context: StackContext):
        with pytest.raises(NotFoundError, match="Resource 'bucket.data.name.x' not found"):
            context.get_resources(["bucket", "data", "name", "x"])


class TestGetTags:
    def test_extra_overrides_and_adds(self, context: StackContext):
        assert context.get_tags({"owner": "other", "Name": "n"}) == {
            "env": "prod",
            "owner": "other",
            "Name": "n",
        }

    def test_returns_a_copy(self, context: StackContext):
        context.get_tags()["env"] = "changed"
        assert context.get_tags()["env"] == "prod"


class TestUpstreamStackcoord:
    @pytest.fixture
    def app(self, workspace: Workspace) -> StackContext:
        return StackContext.from_workspace("snt", "prod", "app", workspace=workspace)

    def test_declared_module_in_same_account(self, app: StackContext):
        assert app.upstream_stackcoord("storage") == StackCoord(
            platform="snt", account="prod", module="storage"
        )

    def test_does_not_change_the_context(self, app: StackContext):
        app.upstream_stackcoord("storage")
        assert app.stackcoord == StackCoord(platform="snt", account="prod", module="app")

    def test_undeclared_module_raises(self, context: StackContext):
        with pytest.raises(NotFoundError, match="'storage' does not declare 'app'"):
            context.upstream_stackcoord("app")

    def test_unknown_module_raises(self, app: StackContext):
        with pytest.raises(NotFoundError, match="does not declare 'nope'"):
            app.upstream_stackcoord("nope")


class TestInjectDotenv:
    def test_overwrites_by_default(self, context: StackContext, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(os, "environ", {"B": "existing"})
        context.inject_dotenv()
        assert os.environ == {"A": "platform", "B": "account", "C": "module"}

    def test_keeps_existing_when_not_overwriting(
        self, context: StackContext, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(os, "environ", {"B": "existing"})
        context.inject_dotenv(overwrite=False)
        assert os.environ == {"A": "platform", "B": "existing", "C": "module"}
