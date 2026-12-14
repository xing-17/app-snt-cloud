from pulumi_aws.s3 import Bucket

from engine.stack import StackComponent, StackFramework


class BucketUnit(StackComponent):
    def __init__(
        self,
        stack: StackFramework,
        name: str = "bucket",
    ) -> None:
        super().__init__(stack, name)
        self.general_bucket_key: str = "general"
        self.general_bucket_conf: dict = self.context.get_resources(
            ["bucket", self.general_bucket_key]
        )
        self.general_bucket_name: str = self.general_bucket_conf["name"]

        # Pulumi resource name and output prefix are the same: bucket/<key>
        _bucket: str = f"bucket/{self.general_bucket_key}"
        self.general_bucket = Bucket(
            _bucket,
            bucket=self.general_bucket_name,
            tags={
                "resource_name": self.general_bucket_name,
                "resource_key": self.general_bucket_key,
            },
            opts=self.opts(
                protect=True,
            ),
        )
        self.outputs[f"{_bucket}/id"] = self.general_bucket.id
        self.outputs[f"{_bucket}/arn"] = self.general_bucket.arn
        self.outputs[f"{_bucket}/name"] = self.general_bucket.bucket

        # Infra bucket configuration and creation
        self.infra_bucket_key: str = "infra"
        self.infra_bucket_conf: dict = self.context.get_resources(["bucket", self.infra_bucket_key])
        self.infra_bucket_name: str = self.infra_bucket_conf["name"]

        # Pulumi resource name and output prefix are the same: bucket/<key>
        _infra_bucket: str = f"bucket/{self.infra_bucket_key}"
        self.infra_bucket = Bucket(
            _infra_bucket,
            bucket=self.infra_bucket_name,
            tags={
                "resource_name": self.infra_bucket_name,
                "resource_key": self.infra_bucket_key,
            },
            opts=self.opts(
                protect=True,
            ),
        )
        self.outputs[f"{_infra_bucket}/id"] = self.infra_bucket.id
        self.outputs[f"{_infra_bucket}/arn"] = self.infra_bucket.arn
        self.outputs[f"{_infra_bucket}/name"] = self.infra_bucket.bucket

        self.done()
