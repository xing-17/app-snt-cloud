from pulumi_aws.s3 import Bucket

from engine.stack import StackComponent, StackFramework


class BucketUnit(StackComponent):
    def __init__(
        self,
        stack: StackFramework,
        name: str = "bucket",
    ) -> None:
        super().__init__(stack, name)
        self.bucket_conf: dict = self.context.get_resources(["bucket", "general"])
        self.bucket_name: str = self.bucket_conf["name"]
        self.bucket_tags: dict = self.context.get_tags({"Name": self.bucket_name})
        self.general_bucket = Bucket(
            "bucket/general",
            bucket=self.bucket_name,
            tags=self.bucket_tags,
            opts=self.opts(
                protect=True,
            ),
        )
        self.outputs["s3/bucket/general/name"] = self.general_bucket.bucket
        self.outputs["s3/bucket/general/arn"] = self.general_bucket.arn
        self.done()
