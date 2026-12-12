from storage.module import Stack

from engine.stack.testing import StackTestCase

_BUCKET_TYPE = "aws:s3/bucket:Bucket"


class TestStorageStack(StackTestCase):
    platform = "snt"
    account = "prod"
    module = "storage"
    resources = {"bucket": {"general": {"name": "snt-cloud-prod-storage"}}}
    tags = {"platform_code": "snt", "account_code": "prod"}

    def test_creates_one_general_bucket(self):
        self.build(Stack)
        assert [_r.name for _r in self.resources_of(_BUCKET_TYPE)] == ["bucket/general"]

    def test_bucket_name_and_tags(self):
        self.build(Stack)
        _bucket = self.resource("bucket/general", _BUCKET_TYPE)
        assert _bucket.inputs["bucket"] == "snt-cloud-prod-storage"
        assert _bucket.inputs["tags"] == {
            "platform_code": "snt",
            "account_code": "prod",
            "Name": "snt-cloud-prod-storage",
        }

    def test_bucket_is_protected(self):
        _stack = self.build(Stack)
        assert _stack.bucket_unit.general_bucket._protect is True

    def test_provider_is_pinned(self):
        self.build(Stack)
        _provider = self.resource("aws")
        assert _provider.inputs["region"] == "ap-southeast-2"

    def test_exports_bucket_outputs(self):
        _stack = self.build(Stack)
        assert set(_stack.outputs) == {"s3/bucket/general/name", "s3/bucket/general/arn"}
        assert self.resolve(_stack.outputs["s3/bucket/general/name"]) == "snt-cloud-prod-storage"
