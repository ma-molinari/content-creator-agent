"""Tests for isolated asset copies; authorization is supplied by the API."""

import asyncio
import io
from uuid import uuid4

import pytest

from app.immutable_assets import AssetCopyError, copy_version_assets
from app.post_document import PostDocumentV1
from app.post_document_v2 import promote_v1
from app.post_document_v3 import PostDocumentV3
from tests.test_post_document_v3 import document as v3_document


def document(ids):
    return PostDocumentV1.model_validate({"schemaVersion": 1, "postType": "single", "slides": [{
        "id": "s", "layout": "hero", "background": {"type": "solid", "color": "#000000"},
        "elements": [{"id": f"i{i}", "type": "image", "assetId": asset_id, "fit": "cover"} for i, asset_id in enumerate(ids)],
    }]})


class FakeS3:
    def __init__(self, objects, fail_at=None):
        self.objects = objects
        self.uploaded = {}
        self.fail_at = fail_at
    def get_object(self, Bucket, Key): return {"Body": io.BytesIO(self.objects[Key])}
    def put_object(self, Bucket, Key, Body, ContentType, IfNoneMatch):
        assert IfNoneMatch == "*"
        if self.fail_at is not None and len(self.uploaded) == self.fail_at:
            raise RuntimeError("failed")
        self.uploaded[Key] = (Body, ContentType)


def test_copies_current_and_inherited_assets():
    png = b"\x89PNG\r\n\x1a\nimage"
    client = FakeS3({"users/u/current": png, "slides/old/inherited": png})
    job_id = str(uuid4())
    result = asyncio.run(copy_version_assets(document(["a", "b"]), job_id=job_id, bucket="test", authorized_sources={"a": "users/u/current", "b": "slides/old/inherited"}, client=client))
    assert result.keys == {"a": f"slides/{job_id}/assets/a.png", "b": f"slides/{job_id}/assets/b.png"}
    client.objects.clear()
    assert result.contents == {"a": png, "b": png}
    assert client.uploaded[f"slides/{job_id}/assets.json"][1] == "application/json"
    assert all(client.uploaded[key][1] == "image/png" for key in result.keys.values())


@pytest.mark.parametrize("version", [1, 2])
def test_rejects_unknown_id_before_any_upload(version):
    client = FakeS3({})
    with pytest.raises(ValueError, match="not authorized"):
        doc = document(["a"])
        asyncio.run(copy_version_assets(promote_v1(doc) if version == 2 else doc, job_id=str(uuid4()), bucket="test", authorized_sources={}, client=client))
    assert client.uploaded == {}


@pytest.mark.parametrize("version", [1, 2])
def test_partial_upload_includes_uncertain_key_for_reconciliation(version):
    png = b"\x89PNG\r\n\x1a\nimage"
    client = FakeS3({"x": png, "y": png}, fail_at=1)
    job_id = str(uuid4())
    with pytest.raises(AssetCopyError) as exc:
        doc = document(["a", "b"])
        asyncio.run(copy_version_assets(promote_v1(doc) if version == 2 else doc, job_id=job_id, bucket="test", authorized_sources={"a": "x", "b": "y"}, client=client))
    assert exc.value.attempted_keys == (f"slides/{job_id}/assets/a.png", f"slides/{job_id}/assets/b.png")


def test_dispatch_carries_authorized_sources():
    from app.job_payload import DispatchPayload, initial_state

    job_id, user_id, chat_id = uuid4(), uuid4(), uuid4()
    payload = DispatchPayload(job_id=job_id, user_id=user_id, chat_id=chat_id,
                              authorized_asset_sources={"asset": "users/u/reference.jpg"})
    assert initial_state(payload)["authorized_asset_sources"] == {"asset": "users/u/reference.jpg"}


def test_immutable_upload_allows_identical_retry_but_rejects_changed_body():
    from botocore.exceptions import ClientError
    from app.immutable_assets import _put_immutable

    class Existing:
        def put_object(self, **kwargs):
            raise ClientError({"Error": {"Code": "PreconditionFailed", "Message": "exists"}}, "PutObject")
        def get_object(self, **kwargs):
            return {"Body": io.BytesIO(b"saved"), "ContentType": "image/png"}
    _put_immutable(Existing(), "bucket", "key", b"saved", "image/png")
    with pytest.raises(ValueError, match="different content"):
        _put_immutable(Existing(), "bucket", "key", b"changed", "image/png")


def test_v3_copies_selected_background_to_version_and_rejects_overlapping_sources():
    png = b"\x89PNG\r\n\x1a\nimage"
    client = FakeS3({})
    doc = PostDocumentV3.model_validate(v3_document())
    job_id = str(uuid4())
    result = asyncio.run(copy_version_assets(doc, job_id=job_id, bucket="test", authorized_sources={},
                                             selected_assets={"photo": png}, client=client))
    assert result.keys == {"photo": f"slides/{job_id}/assets/photo.png"}
    assert result.contents == {"photo": png}
    with pytest.raises(ValueError, match="overlap"):
        asyncio.run(copy_version_assets(doc, job_id=str(uuid4()), bucket="test", authorized_sources={"photo": "old"},
                                        selected_assets={"photo": png}, client=client))


def unsplash_document():
    raw = v3_document()
    raw["credits"]["photo"] = {"title": "Praia", "creator": "Ana", "license": "unsplash",
        "sourceUrl": "https://unsplash.com/photos/abc?utm_source=postmind&utm_medium=referral",
        "creatorUrl": "https://unsplash.com/@ana?utm_source=postmind&utm_medium=referral",
        "licenseUrl": "https://unsplash.com/license"}
    return PostDocumentV3.model_validate(raw)


@pytest.mark.parametrize("inherited", [False, True])
def test_unsplash_original_is_never_uploaded_or_read_from_s3(inherited):
    import json
    client = FakeS3({})
    job_id = str(uuid4())
    source = {"photo": "https://images.unsplash.com/photo-123?ixid=tracking&w=1080"}
    result = asyncio.run(copy_version_assets(unsplash_document(), job_id=job_id, bucket="test",
        authorized_sources=source if inherited else {}, selected_assets={} if inherited else source, client=client))
    assert result.keys == source and result.contents == source
    assert set(client.uploaded) == {f"slides/{job_id}/assets.json"}
    assert json.loads(client.uploaded[f"slides/{job_id}/assets.json"][0]) == source


@pytest.mark.parametrize("url", ["https://evil.test/photo-123?ixid=x", "https://images.unsplash.com/photo-123"])
def test_untrusted_remote_asset_is_rejected_without_upload(url):
    client = FakeS3({})
    with pytest.raises(AssetCopyError):
        asyncio.run(copy_version_assets(unsplash_document(), job_id=str(uuid4()), bucket="test",
            authorized_sources={}, selected_assets={"photo": url}, client=client))
    assert client.uploaded == {}
