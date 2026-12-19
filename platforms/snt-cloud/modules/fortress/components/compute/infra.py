import json
from collections.abc import Mapping
from pathlib import Path
from typing import ClassVar

import pulumi
from pulumi_aws import glue, iam, s3, scheduler, sfn

from engine.stack import StackComponent, StackFramework

from ..code.release import ReleaseUnit
from ..code.source import md5_of
from ..nodes.instance import NodeInstance
from ..setting.model import FortressSetting, GlueJobSetting
from .package import zip_package

GLUE_SCRIPT: Path = Path(__file__).parent / "run_datasets.py"

# What the app needs to run a dataset; Glue brings boto3 itself
CORE_MODULES: tuple[str, ...] = (
    "polars",
    "pydantic",
    "pydantic-settings",
    "pyyaml",
    "requests",
    "mashumaro>=3.23",
)

GLUE_VERSION: str = "5.0"  # Python 3.11, the one the app needs
GLUE_SERVICE_POLICY: str = "arn:aws:iam::aws:policy/service-role/AWSGlueServiceRole"


class ComputeUnit(StackComponent):
    """
    Glue jobs that run the datasets of a source into the bucket of a node, each wrapped by a state machine of
    the same name that its own schedule starts (and that can be started by hand).

    The app is the code of the node (`release.archives`), its `system.yaml` is the one of the node, so a job
    writes where the node reads. Both go to the `storage` bucket of the node's code and are read by the job
    at every run, so `pulumi up` is the only deploy.
    """

    # Where the app of the Glue jobs is packed
    package_name: ClassVar[str] = "fortress-glue.zip"

    def __init__(
        self,
        stack: StackFramework,
        setting: FortressSetting,
        instances: Mapping[str, NodeInstance],
        release: ReleaseUnit,
        name: str = "compute",
    ) -> None:
        super().__init__(stack, name)
        if setting.compute is None:
            _msg: str = "`compute` is not set"
            raise ValueError(_msg)
        self.setting: FortressSetting = setting

        _conf = setting.compute
        _node: NodeInstance = instances[_conf.node]
        _code = setting.nodes[_conf.node].code
        if _code is None:
            _msg = f"Node '{_conf.node}' has no `code`"
            raise ValueError(_msg)
        _archive = release.archives[_conf.node]

        _zip: Path = zip_package(
            archive=_archive.path,
            dest=_archive.path.with_name(self.package_name),
        )
        _zip_md5: str = md5_of(_zip)
        _script_md5: str = md5_of(GLUE_SCRIPT)

        # Pulumi resource name and output prefix are the same: compute/<module>[/<kind>]
        _module_code: str = self.context.module.code
        _prefix: str = f"modules/{_module_code}/compute"
        _upstream = stack.upstream("storage")
        _bucket_name = _upstream.require(f"bucket/{_code.bucket_key}/name")
        _bucket_arn = _upstream.require(f"bucket/{_code.bucket_key}/arn")
        _zip_key: str = f"{_prefix}/code/{self.package_name}"
        _script_key: str = f"{_prefix}/script/{GLUE_SCRIPT.name}"
        _system_key: str = f"{_prefix}/setting/{_conf.node}/system.yaml"

        self.zip_object = s3.BucketObjectv2(
            "compute/code",
            bucket=_bucket_name,
            key=_zip_key,
            source=pulumi.FileAsset(str(_zip)),
            source_hash=_zip_md5,
            tags={"resource_name": _zip_key},
            opts=self.opts(),
        )
        self.script_object = s3.BucketObjectv2(
            "compute/script",
            bucket=_bucket_name,
            key=_script_key,
            source=pulumi.FileAsset(str(GLUE_SCRIPT)),
            source_hash=_script_md5,
            tags={"resource_name": _script_key},
            opts=self.opts(),
        )
        self.system_object = s3.BucketObjectv2(
            "compute/setting",
            bucket=_bucket_name,
            key=_system_key,
            content=pulumi.Output.secret(release.files[_conf.node]["system.yaml"]),
            server_side_encryption="AES256",
            tags={"resource_name": _system_key},
            opts=self.opts(),
        )

        # One role for every job: its node's bucket to write, the files above to read
        _pname: str = self.context.platform.name
        _acode: str = self.context.account.code
        _role_name: str = f"{_pname}-{_acode}-{_module_code}-glue-role"
        self.role = iam.Role(
            "compute/role",
            name=_role_name,
            assume_role_policy=json.dumps(self._trust("glue.amazonaws.com")),
            tags={"resource_name": _role_name},
            opts=self.opts(),
        )
        self.role_service = iam.RolePolicyAttachment(
            "compute/role/service",
            role=self.role.name,
            policy_arn=GLUE_SERVICE_POLICY,
            opts=self.opts(),
        )
        self.role_policy = iam.RolePolicy(
            "compute/role/data",
            name=f"{_role_name}-data",
            role=self.role.name,
            policy=pulumi.Output.all(_node.bucket.arn, _bucket_arn).apply(
                lambda _a, _p=_prefix: json.dumps(
                    {
                        "Version": "2012-10-17",
                        "Statement": [
                            {
                                "Effect": "Allow",
                                "Action": "s3:*",
                                "Resource": f"{_a[0]}/*",
                            },
                            {
                                "Effect": "Allow",
                                "Action": [
                                    "s3:ListBucket",
                                    "s3:ListBucketMultipartUploads",
                                    "s3:GetBucketLocation",
                                ],
                                "Resource": _a[0],
                            },
                            {
                                "Effect": "Allow",
                                "Action": "s3:GetObject",
                                "Resource": f"{_a[1]}/{_p}/*",
                            },
                        ],
                    }
                )
            ),
            opts=self.opts(),
        )
        self.outputs["compute/role/arn"] = self.role.arn

        # The schedules start the state machines under one role that can do nothing else
        _schedule_role_name: str = f"{_pname}-{_acode}-{_module_code}-schedule-role"
        self.schedule_role = iam.Role(
            "compute/schedule/role",
            name=_schedule_role_name,
            assume_role_policy=json.dumps(self._trust("scheduler.amazonaws.com")),
            tags={"resource_name": _schedule_role_name},
            opts=self.opts(),
        )
        _job_arns: list[str] = [
            f"arn:aws:glue:{self.context.region}:{self.context.account_id}:job/{_n}"
            for _n in _conf.jobs
        ]
        _machine_arns: list[str] = [
            f"arn:aws:states:{self.context.region}:{self.context.account_id}:stateMachine:{_n}"
            for _n in _conf.jobs
        ]
        self.schedule_policy = iam.RolePolicy(
            "compute/schedule/role/start",
            name=f"{_schedule_role_name}-start",
            role=self.schedule_role.name,
            policy=json.dumps(
                {
                    "Version": "2012-10-17",
                    "Statement": [
                        {
                            "Effect": "Allow",
                            "Action": "states:StartExecution",
                            "Resource": _machine_arns,
                        }
                    ],
                }
            ),
            opts=self.opts(),
        )

        # The state machines run the jobs and wait for them, under one role that can only run these jobs
        _machine_role_name: str = f"{_pname}-{_acode}-{_module_code}-sfn-role"
        self.machine_role = iam.Role(
            "compute/sfn/role",
            name=_machine_role_name,
            assume_role_policy=json.dumps(self._trust("states.amazonaws.com")),
            tags={"resource_name": _machine_role_name},
            opts=self.opts(),
        )
        self.machine_policy = iam.RolePolicy(
            "compute/sfn/role/run",
            name=f"{_machine_role_name}-run",
            role=self.machine_role.name,
            policy=json.dumps(
                {
                    "Version": "2012-10-17",
                    "Statement": [
                        {
                            "Effect": "Allow",
                            "Action": [
                                "glue:StartJobRun",
                                "glue:GetJobRun",
                                "glue:GetJobRuns",
                                "glue:BatchStopJobRun",
                            ],
                            "Resource": _job_arns,
                        }
                    ],
                }
            ),
            opts=self.opts(),
        )

        self.jobs: dict[str, glue.Job] = {}
        self.machines: dict[str, sfn.StateMachine] = {}
        self.schedules: dict[str, scheduler.Schedule] = {}
        for _job_name, _job in _conf.jobs.items():
            self.jobs[_job_name] = self._job(
                job_name=_job_name,
                job=_job,
                node_key=_conf.node,
                bucket_name=_bucket_name,
                script_key=_script_key,
                zip_key=_zip_key,
                system_key=_system_key,
            )
            self.machines[_job_name] = self._machine(_job_name)
            self.schedules[_job_name] = self._schedule(
                job_name=_job_name,
                job=_job,
            )

        self.outputs["compute/archive"] = _bucket_name.apply(lambda _n: f"s3://{_n}/{_zip_key}")
        self.outputs["compute/sha"] = _archive.sha
        self.done()

    @staticmethod
    def _trust(service: str) -> dict:
        return {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"Service": service},
                    "Action": "sts:AssumeRole",
                }
            ],
        }

    def _job(
        self,
        job_name: str,
        job: GlueJobSetting,
        node_key: str,
        bucket_name: pulumi.Output[str],
        script_key: str,
        zip_key: str,
        system_key: str,
    ) -> glue.Job:
        _modules: list[str] = list(dict.fromkeys([*CORE_MODULES, *job.modules]))

        def _arguments(
            _bucket: str,
        ) -> dict[str, str]:
            _args: dict[str, str] = {
                "--extra-py-files": f"s3://{_bucket}/{zip_key}",
                "--system": f"s3://{_bucket}/{system_key}",
                "--additional-python-modules": ",".join(_modules),
                "--enable-continuous-cloudwatch-log": "true",
                "--vault": job.vault,
                "--source": job.source,
            }
            if job.datasets:
                _args["--datasets"] = job.datasets
            return _args

        _resource: str = f"compute/job/{job_name}"
        _glue_job = glue.Job(
            _resource,
            name=job_name,
            description=f"Run the datasets of '{job.source}' into the bucket of node '{node_key}'",
            role_arn=self.role.arn,
            glue_version=GLUE_VERSION,
            worker_type=job.worker_type,
            number_of_workers=job.number_of_workers,
            timeout=job.timeout_minutes,
            max_retries=0,
            execution_property=glue.JobExecutionPropertyArgs(max_concurrent_runs=1),
            command=glue.JobCommandArgs(
                name="glueetl",
                python_version="3",
                script_location=bucket_name.apply(lambda _b: f"s3://{_b}/{script_key}"),
            ),
            default_arguments=bucket_name.apply(_arguments),
            tags={
                "resource_name": job_name,
                "resource_key": job_name,
            },
            opts=self.opts(
                depends_on=[
                    self.zip_object,
                    self.script_object,
                    self.system_object,
                    self.role_service,
                    self.role_policy,
                ]
            ),
        )
        self.outputs[f"{_resource}/name"] = _glue_job.name
        self.outputs[f"{_resource}/arn"] = _glue_job.arn
        pulumi.log.info(
            f"Fortress Glue job '{job_name}' OK [{job.worker_type} x {job.number_of_workers}]"
        )
        return _glue_job

    def _machine(
        self,
        job_name: str,
    ) -> sfn.StateMachine:
        _resource: str = f"compute/sfn/{job_name}"

        def _definition(
            _name: str,
        ) -> str:
            return json.dumps(
                {
                    "Comment": f"Runs the Glue job '{_name}' and waits for it",
                    "StartAt": "RunJob",
                    "States": {
                        "RunJob": {
                            "Type": "Task",
                            "Resource": "arn:aws:states:::glue:startJobRun.sync",
                            "Parameters": {"JobName": _name},
                            "End": True,
                        }
                    },
                }
            )

        _machine = sfn.StateMachine(
            _resource,
            name=job_name,
            role_arn=self.machine_role.arn,
            definition=self.jobs[job_name].name.apply(_definition),
            tags={
                "resource_name": job_name,
                "resource_key": job_name,
            },
            opts=self.opts(depends_on=[self.machine_policy]),
        )
        self.outputs[f"{_resource}/arn"] = _machine.arn
        pulumi.log.info(f"Fortress state machine '{job_name}' OK")
        return _machine

    def _schedule(
        self,
        job_name: str,
        job: GlueJobSetting,
    ) -> scheduler.Schedule:
        _when = job.schedule
        _resource: str = f"compute/schedule/{job_name}"
        _schedule = scheduler.Schedule(
            _resource,
            name=f"{job_name}-schedule",
            description=f"Starts the state machine '{job_name}' of the Glue job",
            state="ENABLED" if _when.enabled else "DISABLED",
            schedule_expression=_when.cron,
            schedule_expression_timezone=_when.timezone,
            flexible_time_window=scheduler.ScheduleFlexibleTimeWindowArgs(mode="OFF"),
            target=scheduler.ScheduleTargetArgs(
                arn=self.machines[job_name].arn,
                role_arn=self.schedule_role.arn,
                input="{}",
                retry_policy=scheduler.ScheduleTargetRetryPolicyArgs(
                    maximum_retry_attempts=2,
                    maximum_event_age_in_seconds=3600,
                ),
            ),
            opts=self.opts(depends_on=[self.schedule_policy]),
        )
        self.outputs[f"{_resource}/arn"] = _schedule.arn
        pulumi.log.info(f"Fortress schedule of '{job_name}' OK [{_when.cron} {_when.timezone}]")
        return _schedule
