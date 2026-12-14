from copy import deepcopy
from unittest.mock import MagicMock, call

import pytest

from cernopendata.modules.releases.api import Release
from cernopendata.modules.releases.models import ReleaseStatus
from cernopendata.modules.releases.utils import images_dir, published_images_dir


def test_delete_removes_draft_images(mocker, images_root):
    mock_session = mocker.patch("cernopendata.modules.releases.api.db.session")

    release_dir = images_root / "draft" / "1"
    (release_dir / "doc-a").mkdir(parents=True)
    (release_dir / "doc-a" / "fig.png").write_bytes(b"a")
    (release_dir / "doc-b").mkdir()
    (release_dir / "doc-b" / "fig.png").write_bytes(b"b")
    (images_root / "draft" / "2" / "doc-a").mkdir(parents=True)
    (images_root / "draft" / "2" / "doc-a" / "fig.png").write_bytes(b"other-release")

    metadata = MagicMock()
    metadata.id = 1
    metadata.status = ReleaseStatus.DRAFT.value

    release = Release(metadata)
    release.delete()

    assert not release_dir.exists()
    assert (images_root / "draft" / "2" / "doc-a" / "fig.png").exists()
    mock_session.delete.assert_called_once_with(metadata)
    mock_session.commit.assert_called_once()


def test_delete_draft_images_logs_oserror(mocker, images_root):
    mock_api_app = mocker.patch("cernopendata.modules.releases.api.current_app")

    release_dir = images_root / "draft" / "1"
    release_dir.mkdir(parents=True)

    mocker.patch(
        "cernopendata.modules.releases.api.shutil.rmtree", side_effect=OSError("locked")
    )

    metadata = MagicMock()
    metadata.id = 1

    release = Release(metadata)
    release._delete_draft_images()

    mock_api_app.logger.warning.assert_called_once()
    assert release_dir.exists()


def test_delete_draft_images_without_folder_does_nothing(mocker, images_root):
    mock_api_app = mocker.patch("cernopendata.modules.releases.api.current_app")

    metadata = MagicMock()
    metadata.id = 1

    release = Release(metadata)
    release._delete_draft_images()

    mock_api_app.logger.warning.assert_not_called()


def test_delete_draft_images_rejects_slug_outside_release(mocker, images_root):
    mock_api_app = mocker.patch("cernopendata.modules.releases.api.current_app")

    (images_root / "draft" / "1").mkdir(parents=True)
    (images_root / "draft" / "2").mkdir()

    metadata = MagicMock()
    metadata.id = 1

    release = Release(metadata)
    release._delete_draft_images("../2")
    release._delete_draft_images(".")

    assert (images_root / "draft" / "1").exists()
    assert (images_root / "draft" / "2").exists()
    assert mock_api_app.logger.warning.call_count == 2


def test_remove_item_deletes_document_images(mocker, images_root):
    mock_session = mocker.patch("cernopendata.modules.releases.api.db.session")
    mocker.patch("cernopendata.modules.releases.api.flag_modified")

    (images_root / "draft" / "1" / "doc-a").mkdir(parents=True)
    (images_root / "draft" / "1" / "doc-a" / "fig.png").write_bytes(b"a")
    (images_root / "draft" / "1" / "doc-b").mkdir()
    (images_root / "draft" / "1" / "doc-b" / "fig.png").write_bytes(b"b")

    metadata = MagicMock()
    metadata.id = 1
    metadata.documents = [{"slug": "doc-a"}, {"slug": "doc-b"}]

    release = Release(metadata)
    mock_validate = mocker.patch.object(release, "validate")
    user = MagicMock()

    remaining = release.remove_item("documents", 0, user)

    assert remaining == [{"slug": "doc-b"}]
    assert metadata.documents == [{"slug": "doc-b"}]
    assert metadata.num_docs == 1
    mock_validate.assert_called_once_with(user)
    mock_session.commit.assert_called_once()
    assert not (images_root / "draft" / "1" / "doc-a").exists()
    assert (images_root / "draft" / "1" / "doc-b" / "fig.png").exists()


def test_remove_item_without_slug_keeps_images(mocker, images_root):
    mocker.patch("cernopendata.modules.releases.api.db.session")
    mocker.patch("cernopendata.modules.releases.api.flag_modified")

    (images_root / "draft" / "1" / "doc-a").mkdir(parents=True)
    (images_root / "draft" / "1" / "doc-a" / "fig.png").write_bytes(b"a")

    metadata = MagicMock()
    metadata.id = 1
    metadata.documents = [{"title": "No slug"}, {"slug": "doc-a"}]

    release = Release(metadata)
    mocker.patch.object(release, "validate")

    release.remove_item("documents", 0, MagicMock())

    assert metadata.documents == [{"slug": "doc-a"}]
    assert (images_root / "draft" / "1" / "doc-a" / "fig.png").exists()


def test_images_dir_resolves_under_draft(images_root):
    assert images_dir(1) == images_root.resolve() / "draft" / "1"
    assert images_dir(1, "doc-a") == images_root.resolve() / "draft" / "1" / "doc-a"


def test_images_dir_rejects_slug_outside_release(images_root):
    with pytest.raises(ValueError):
        images_dir(1, "../2")


def test_published_images_dir_resolves_under_year(images_root):
    assert (
        published_images_dir(2026, "doc-a")
        == images_root.resolve() / "published" / "2026" / "doc-a"
    )


def test_published_images_dir_rejects_slug_outside_year(images_root):
    with pytest.raises(ValueError):
        published_images_dir(2026, "../2025")


def _release_to_publish(mocker, documents):
    mocker.patch("cernopendata.modules.releases.api.RecordIndexer")
    mocker.patch("cernopendata.modules.releases.api.PersistentIdentifier.get")
    mocker.patch("cernopendata.modules.releases.api.current_app")
    mock_datetime = mocker.patch("cernopendata.modules.releases.api.datetime")
    mock_datetime.utcnow.return_value.year = 2026

    metadata = MagicMock()
    metadata.id = 1
    metadata.records = []
    metadata.documents = documents

    release = Release(metadata)
    mocker.patch.object(release, "is_status", return_value=True)
    mocker.patch.object(release, "change_status")
    return release


def test_publish_moves_images_and_rewrites_urls(mocker, images_root):
    mock_update_doc = mocker.patch(
        "cernopendata.modules.releases.api.update_doc_or_glossary"
    )
    mock_flag_modified = mocker.patch("cernopendata.modules.releases.api.flag_modified")
    mock_session = mocker.patch("cernopendata.modules.releases.api.db.session")

    draft_dir = images_root / "draft" / "1" / "doc-a"
    draft_dir.mkdir(parents=True)
    (draft_dir / "fig.png").write_bytes(b"figure")
    (draft_dir / "plot.jpg").write_bytes(b"plot")

    documents = [
        {
            "slug": "doc-a",
            "body": {
                "format": "md",
                "content": "![fig](/static/upload/draft/1/doc-a/fig.png)\n"
                '<img src="/static/upload/draft/1/doc-a/plot.jpg">',
            },
        }
    ]
    release = _release_to_publish(mocker, documents)

    draft_exists_at_commit = []
    mock_session.commit.side_effect = lambda: draft_exists_at_commit.append(
        draft_dir.exists()
    )

    release.publish(MagicMock())

    published_dir = images_root / "published" / "2026" / "doc-a"
    assert (published_dir / "fig.png").read_bytes() == b"figure"
    assert (published_dir / "plot.jpg").read_bytes() == b"plot"
    expected_content = (
        "![fig](/static/upload/published/2026/doc-a/fig.png)\n"
        '<img src="/static/upload/published/2026/doc-a/plot.jpg">'
    )
    published_document = mock_update_doc.call_args[0][1]
    assert published_document["body"]["content"] == expected_content
    assert release._metadata.documents[0]["body"]["content"] == expected_content
    mock_flag_modified.assert_any_call(release._metadata, "documents")
    assert draft_exists_at_commit == [True]
    assert not (images_root / "draft" / "1").exists()


def test_publish_skips_identical_published_image(mocker, images_root):
    mocker.patch("cernopendata.modules.releases.api.update_doc_or_glossary")
    mocker.patch("cernopendata.modules.releases.api.flag_modified")
    mocker.patch("cernopendata.modules.releases.api.db.session")

    draft_dir = images_root / "draft" / "1" / "doc-a"
    draft_dir.mkdir(parents=True)
    (draft_dir / "fig.png").write_bytes(b"figure")
    published_dir = images_root / "published" / "2026" / "doc-a"
    published_dir.mkdir(parents=True)
    (published_dir / "fig.png").write_bytes(b"figure")

    documents = [{"slug": "doc-a", "body": {"content": "no references"}}]
    release = _release_to_publish(mocker, documents)

    release.publish(MagicMock())

    assert (published_dir / "fig.png").read_bytes() == b"figure"
    assert not draft_dir.exists()


def test_publish_with_clashing_image_keeps_draft(mocker, images_root):
    mock_update_doc = mocker.patch(
        "cernopendata.modules.releases.api.update_doc_or_glossary"
    )
    mocker.patch("cernopendata.modules.releases.api.flag_modified")
    mock_session = mocker.patch("cernopendata.modules.releases.api.db.session")

    draft_dir = images_root / "draft" / "1" / "doc-a"
    draft_dir.mkdir(parents=True)
    (draft_dir / "fig.png").write_bytes(b"new figure")
    published_dir = images_root / "published" / "2026" / "doc-a"
    published_dir.mkdir(parents=True)
    (published_dir / "fig.png").write_bytes(b"older figure")

    original_content = "![fig](/static/upload/draft/1/doc-a/fig.png)"
    documents = [{"slug": "doc-a", "body": {"content": original_content}}]
    release = _release_to_publish(mocker, documents)

    with pytest.raises(RuntimeError, match="already exists"):
        release.publish(MagicMock())

    assert (draft_dir / "fig.png").read_bytes() == b"new figure"
    assert (published_dir / "fig.png").read_bytes() == b"older figure"
    assert release._metadata.documents[0]["body"]["content"] == original_content
    mock_update_doc.assert_not_called()
    mock_session.commit.assert_not_called()


def test_publish_without_images_changes_nothing(mocker, images_root):
    mock_update_doc = mocker.patch(
        "cernopendata.modules.releases.api.update_doc_or_glossary"
    )
    mock_flag_modified = mocker.patch("cernopendata.modules.releases.api.flag_modified")
    mocker.patch("cernopendata.modules.releases.api.db.session")

    documents = [{"slug": "doc-b", "body": {"format": "md", "content": "Plain text"}}]
    release = _release_to_publish(mocker, deepcopy(documents))

    release.publish(MagicMock())

    assert release._metadata.documents == documents
    assert mock_update_doc.call_args[0][1] == documents[0]
    assert not (images_root / "published").exists()
    assert call(release._metadata, "documents") not in mock_flag_modified.call_args_list
