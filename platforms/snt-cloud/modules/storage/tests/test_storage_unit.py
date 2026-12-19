import json

from storage.module import Stack

from engine.stack.testing import StackTestCase

_BUCKET_TYPE = "aws:s3/bucket:Bucket"


class TestStorageStack(StackTestCase):
    platform = "snt"
    account = "prod"
    module = "storage"
    resources = {
        "bucket": {
            "general": {"name": "snt-cloud-prod-storage"},
            "infra": {"name": "snt-cloud-prod-infra"},
        },
    }
    tags = {"platform_code": "snt", "account_code": "prod"}

    def test_creates_general_and_infra_buckets(self):
        self.build(Stack)
        assert sorted(_r.name for _r in self.resources_of(_BUCKET_TYPE)) == [
            "bucket/general",
            "bucket/infra",
        ]

    def test_bucket_name_and_tags(self):
        self.build(Stack)
        _bucket = self.resource("bucket/general", _BUCKET_TYPE)
        assert _bucket.inputs["bucket"] == "snt-cloud-prod-storage"
        assert _bucket.inputs["tags"] == {
            "resource_name": "snt-cloud-prod-storage",
            "resource_key": "general",
        }

    def test_bucket_is_protected(self):
        _stack = self.build(Stack)
        assert _stack.bucket_unit.general_bucket._protect is True

    def test_provider_is_pinned(self):
        self.build(Stack)
        _provider = self.resource("aws")
        assert _provider.inputs["region"] == "ap-southeast-2"

    def test_stack_tags_are_provider_default_tags(self):
        self.build(Stack)
        _provider = self.resource("aws")
        # Provider object inputs are recorded as JSON strings
        assert json.loads(_provider.inputs["defaultTags"])["tags"] == {
            "platform_code": "snt",
            "account_code": "prod",
        }

    def test_exports_bucket_outputs(self):
        _stack = self.build(Stack)
        assert set(_stack.outputs) == {
            "bucket/general/id",
            "bucket/general/arn",
            "bucket/general/name",
            "bucket/infra/id",
            "bucket/infra/arn",
            "bucket/infra/name",
        }
        assert self.resolve(_stack.outputs["bucket/general/name"]) == "snt-cloud-prod-storage"
        assert self.resolve(_stack.outputs["bucket/infra/name"]) == "snt-cloud-prod-infra"
