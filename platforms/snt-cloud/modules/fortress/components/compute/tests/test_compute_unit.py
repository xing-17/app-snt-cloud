import io
import json
import tarfile
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pulumi
import pytest
from fortress.components.code.release import ReleaseUnit
from fortress.components.code.source import CodeArchive
from fortress.components.compute.package import zip_package
from fortress.components.compute.run_datasets import build_payload
from fortress.components.setting.model import FortressSetting
from fortress.module import Stack
from pydantic import ValidationError

from engine.stack.testing import StackTestCase

_OBJECT = "aws:s3/bucketObjectv2:BucketObjectv2"
_JOB = "aws:glue/job:Job"
_SCHEDULE = "aws:scheduler/schedule:Schedule"
_MACHINE = "aws:sfn/stateMachine:StateMachine"
_ROLE = "aws:iam/role:Role"
_POLICY = "aws:iam/rolePolicy:RolePolicy"

_VPC = "organization/vpc/snt-prod-vpc-stack"
_STORAGE = "organization/storage/snt-prod-storage-stack"
_BUCKET = "infra-bucket"

_RESOURCES: dict[str, Any] = {
    "fortress": {
        "cloudflare": {
            "account_id": "a" * 32,
            "zone_id": "b" * 32,
            "zone": "example.com",
            "team_domain": "team.cloudflareaccess.com",
            "users": {"x-xing": "x.xing@example.com"},
            "redirect_uris": ["https://chatgpt.com/connector_platform_oauth_redirect"],
        },
        "nodes": {
            "snt": {
                "host": "ec2",
                "tunnel": "snt-tunnel",
                "instance": {
                    "vpc_key": "main",
                    "subnet_key": "public-a",
                    "instance_type": "t3.small",
                    "volume_size": 30,
                    "ami_parameter": "/aws/service/ami/test",
                    "env_parameter": "/fortress/snt/env",
                },
                "mcp": {"host": "snt-mcp", "port": 8801},
                "code": {"bucket_key": "infra"},
            },
        },
        "compute": {
            "node": "snt",
            "jobs": {
                "run-abs": {
                    "vault": "lake",
                    "source": "abs",
                    "worker_type": "G.2X",
                    "schedule": {"cron": "cron(0 6 ? * FRI *)"},
                },
                "run-rba": {
                    "vault": "lake",
                    "source": "rba",
                    "datasets": "cash_*",
                    "modules": ["rbadata", "polars"],
                    "schedule": {"cron": "cron(30 6 ? * FRI *)", "enabled": False},
                },
            },
        },
    },
}


def _tarball(path: Path) -> Path:
    with tarfile.open(path, mode="w:gz") as _tar:
        for _name, _data in {
            "app/__init__.py": b"",
            "app/entrypoint/run_datasets.py": b"x = 1\n",
            "app/entrypoint/tests/test_x.py": b"",
            "app/__pycache__/x.pyc": b"",
            "pyproject.toml": b"",
        }.items():
            _info = tarfile.TarInfo(_name)
            _info.size = len(_data)
            _tar.addfile(_info, io.BytesIO(_data))
    return path


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")
    monkeypatch.setattr(
        "fortress.components.cloudflare.infra.get_zero_trust_tunnel_cloudflared_token_output",
        lambda **kw: SimpleNamespace(
            token=pulumi.Output.from_input(kw["tunnel_id"]).apply(lambda _i: f"tok-{_i}")
        ),
    )
    _archive: Path = _tarball(tmp_path / "app.tar.gz")
    monkeypatch.setattr(
        "fortress.components.code.release.fetch_archive",
        lambda url, ref: CodeArchive(repo="app", sha="f" * 40, path=_archive, md5="0" * 32),
    )
    _base: Path = ReleaseUnit.source_dir
    (_base / "snt" / "system.yaml").write_text("alias: snt\n")
    (_base / "snt" / "services.yaml").write_text(
        "node:\n  host: 127.0.0.1\n  port: 8800\nmcphost:\n  nodes:\n    - endpoint: http://127.0.0.1:8800\n"
    )


class _ComputeCase(StackTestCase):
    module = "fortress"
    resources = _RESOURCES
    upstream_modules = ("vpc", "storage")
    stack_references = {
        _VPC: {
            "vpc/main/id": "vpc-1",
            "vpc/main/subnet/public-a/id": "subnet-1",
        },
        _STORAGE: {
            "bucket/infra/name": _BUCKET,
            "bucket/infra/arn": f"arn:aws:s3:::{_BUCKET}",
        },
    }


class TestJobs(_ComputeCase):
    def test_one_job_and_one_schedule_per_entry(self):
        self.build(Stack)
        assert sorted(_r.name for _r in self.resources_of(_JOB)) == [
            "compute/job/run-abs",
            "compute/job/run-rba",
        ]
        assert sorted(_r.name for _r in self.resources_of(_SCHEDULE)) == [
            "compute/schedule/run-abs",
            "compute/schedule/run-rba",
        ]

    def test_job_runs_the_script_of_the_stack_on_glue_5(self):
        self.build(Stack)
        _inputs = self.resource("compute/job/run-abs", _JOB).inputs
        assert _inputs["name"] == "run-abs"
        assert _inputs["glueVersion"] == "5.0"
        assert _inputs["workerType"] == "G.2X"
        assert _inputs["numberOfWorkers"] == 2
        assert _inputs["maxRetries"] == 0
        assert _inputs["executionProperty"] == {"maxConcurrentRuns": 1}
        assert _inputs["command"]["name"] == "glueetl"
        assert (
            _inputs["command"]["scriptLocation"]
            == f"s3://{_BUCKET}/modules/fortress/compute/script/run_datasets.py"
        )

    def test_job_arguments_say_what_to_run(self):
        self.build(Stack)
        _abs = self.resource("compute/job/run-abs", _JOB).inputs["defaultArguments"]
        assert _abs["--vault"] == "lake"
        assert _abs["--source"] == "abs"
        assert "--datasets" not in _abs
        assert (
            _abs["--extra-py-files"]
            == f"s3://{_BUCKET}/modules/fortress/compute/code/fortress-glue.zip"
        )
        assert (
            _abs["--system"]
            == f"s3://{_BUCKET}/modules/fortress/compute/setting/snt/system.yaml"
        )

        _rba = self.resource("compute/job/run-rba", _JOB).inputs["defaultArguments"]
        assert _rba["--datasets"] == "cash_*"
        assert _rba["--additional-python-modules"].split(",").count("polars") == 1
        assert "rbadata" in _rba["--additional-python-modules"]
        assert "rbadata" not in _abs["--additional-python-modules"]

    def test_schedule_is_read_in_sydney_time_and_starts_the_state_machine(self):
        self.build(Stack)
        _inputs = self.resource("compute/schedule/run-abs", _SCHEDULE).inputs
        assert _inputs["scheduleExpression"] == "cron(0 6 ? * FRI *)"
        assert _inputs["scheduleExpressionTimezone"] == "Australia/Sydney"
        assert _inputs["state"] == "ENABLED"
        assert _inputs["target"]["arn"].endswith(":stateMachine:run-abs")
        assert json.loads(_inputs["target"]["input"]) == {}
        assert self.resource("compute/schedule/run-rba", _SCHEDULE).inputs["state"] == "DISABLED"

    def test_state_machine_of_the_same_name_runs_the_job_and_waits(self):
        self.build(Stack)
        assert sorted(_r.name for _r in self.resources_of(_MACHINE)) == [
            "compute/sfn/run-abs",
            "compute/sfn/run-rba",
        ]
        _inputs = self.resource("compute/sfn/run-abs", _MACHINE).inputs
        assert _inputs["name"] == "run-abs"
        _task = json.loads(_inputs["definition"])["States"]["RunJob"]
        assert _task["Resource"] == "arn:aws:states:::glue:startJobRun.sync"
        assert _task["Parameters"] == {"JobName": "run-abs"}

    def test_schedule_role_can_only_start_these_state_machines(self):
        self.build(Stack)
        _policy = json.loads(self.resource("compute/schedule/role/start", _POLICY).inputs["policy"])
        _statement = _policy["Statement"][0]
        assert _statement["Action"] == "states:StartExecution"
        assert [_a.rsplit(":", 1)[1] for _a in _statement["Resource"]] == ["run-abs", "run-rba"]

    def test_state_machine_role_can_only_run_these_jobs(self):
        self.build(Stack)
        _policy = json.loads(self.resource("compute/sfn/role/run", _POLICY).inputs["policy"])
        _statement = _policy["Statement"][0]
        assert "glue:StartJobRun" in _statement["Action"]
        assert [_a.rsplit("/", 1)[1] for _a in _statement["Resource"]] == ["run-abs", "run-rba"]

    def test_role_writes_the_bucket_of_the_node_and_reads_only_its_own_files(self):
        self.build(Stack)
        _statements = json.loads(self.resource("compute/role/data", _POLICY).inputs["policy"])[
            "Statement"
        ]
        assert _statements[0]["Action"] == "s3:*"
        assert _statements[0]["Resource"] == "arn:aws:s3:::snt-cloud-prod-fortress-snt/*"
        assert _statements[2] == {
            "Effect": "Allow",
            "Action": "s3:GetObject",
            "Resource": f"arn:aws:s3:::{_BUCKET}/modules/fortress/compute/*",
        }

    def test_script_zip_and_encrypted_setting_are_staged(self):
        self.build(Stack)
        _keys = {
            _r.inputs["key"] for _r in self.resources_of(_OBJECT) if "/compute/" in _r.inputs["key"]
        }
        assert _keys == {
            "modules/fortress/compute/code/fortress-glue.zip",
            "modules/fortress/compute/script/run_datasets.py",
            "modules/fortress/compute/setting/snt/system.yaml",
        }
        _system = self.resource("compute/setting", _OBJECT).inputs
        assert _system["serverSideEncryption"] == "AES256"

    def test_no_compute_no_jobs(self):
        _res = json.loads(json.dumps(_RESOURCES))
        del _res["fortress"]["compute"]
        self.build(Stack, context=self.make_context(resources=_res))
        assert self.resources_of(_JOB) == []
        assert self.resources_of(_SCHEDULE) == []


class TestSetting:
    @staticmethod
    def _with(**compute: Any) -> dict[str, Any]:
        _res = json.loads(json.dumps(_RESOURCES["fortress"]))
        _res["compute"] = {**_res["compute"], **compute}
        return _res

    def test_node_must_be_an_ec2_node_with_code(self):
        with pytest.raises(ValidationError, match="must be a `host: ec2` node with `code`"):
            FortressSetting.model_validate(self._with(node="ghost"))

    @pytest.mark.parametrize("cron", ["rate(1 day)", "cron(0 6 * FRI)", "0 6 * * FRI"])
    def test_schedule_needs_a_six_field_cron(self, cron: str):
        _res = self._with()
        _res["compute"]["jobs"]["run-abs"]["schedule"]["cron"] = cron
        with pytest.raises(ValidationError):
            FortressSetting.model_validate(_res)

    def test_unknown_time_zone_is_refused(self):
        _res = self._with()
        _res["compute"]["jobs"]["run-abs"]["schedule"]["timezone"] = "Mars/Olympus"
        with pytest.raises(ValidationError, match="Unknown time zone"):
            FortressSetting.model_validate(_res)

    def test_glue_needs_two_workers(self):
        _res = self._with()
        _res["compute"]["jobs"]["run-abs"]["number_of_workers"] = 1
        with pytest.raises(ValidationError):
            FortressSetting.model_validate(_res)


class TestPackage:
    def test_zip_holds_only_the_app_without_tests(self, tmp_path: Path):
        _zip = zip_package(_tarball(tmp_path / "src.tar.gz"), tmp_path / "out" / "app.zip")
        with zipfile.ZipFile(_zip) as _z:
            assert _z.namelist() == ["app/__init__.py", "app/entrypoint/run_datasets.py"]

    def test_same_tree_same_bytes(self, tmp_path: Path):
        _src = _tarball(tmp_path / "src.tar.gz")
        _one = zip_package(_src, tmp_path / "one.zip").read_bytes()
        _two = zip_package(_src, tmp_path / "two.zip").read_bytes()
        assert _one == _two

    def test_archive_without_app_is_refused(self, tmp_path: Path):
        _src: Path = tmp_path / "bare.tar.gz"
        with tarfile.open(_src, mode="w:gz") as _tar:
            _info = tarfile.TarInfo("README.md")
            _tar.addfile(_info, io.BytesIO(b""))
        with pytest.raises(ValueError, match="No `app/` package"):
            zip_package(_src, tmp_path / "x.zip")


class TestScript:
    def test_arguments_of_the_job_make_the_payload(self):
        _argv = [
            "--JOB_NAME",
            "j",
            "--vault",
            "lake",
            "--source",
            "abs",
            "--extra-py-files",
            "s3://x",
        ]
        assert build_payload(_argv) == {"vault": "lake", "source": "abs"}

    def test_payload_wins_over_the_arguments(self):
        _argv = [
            "--vault",
            "lake",
            "--source",
            "abs",
            "--payload",
            '{"source": "rba", "datasets": "a_*"}',
        ]
        assert build_payload(_argv) == {"vault": "lake", "source": "rba", "datasets": "a_*"}
