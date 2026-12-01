"""Tests of the creation of new versions of documents."""

import logging

from cernopendata.modules.records.api import OpenDataRecord
from cernopendata.modules.theme.views import entry_versions

from .utils import doc_data


def test_first_version_mints_the_concept_and_the_version_pids(
    fixtures_cli, doc_versions
):
    """The first version of a document gets the concept PID and the version one."""
    slug = "doc-one"
    fixtures_cli.load("docs", [doc_data(slug, fixtures_cli.directory)])

    assert doc_versions.values(slug) == [slug, f"{slug}-v1"]
    assert doc_versions.uuid(slug) == doc_versions.uuid(f"{slug}-v1")

    doc = doc_versions.record(slug)
    assert doc["version"] == 1
    assert doc["_versions"] == {"index": 1, "is_latest": True}
    assert doc["_concept_parent"] == slug
    assert doc.pid_value == f"{slug}-v1"
    assert OpenDataRecord.get_latest_version(slug) == 1


def test_new_version_moves_the_concept_pid(fixtures_cli, doc_versions, caplog):
    """A new version of a document is a new record pointed at by the slug."""
    caplog.set_level(logging.INFO, logger="cli_logger")
    slug = "doc-two"
    directory = fixtures_cli.directory
    fixtures_cli.load("docs", [doc_data(slug, directory)])
    first_uuid = doc_versions.uuid(f"{slug}-v1")

    fixtures_cli.new_version("docs", [doc_data(slug, directory, title="Rewritten")])

    assert "new_version=1" in caplog.text
    assert doc_versions.values(slug) == [slug, f"{slug}-v1", f"{slug}-v2"]

    second_uuid = doc_versions.uuid(f"{slug}-v2")
    assert second_uuid != first_uuid
    assert doc_versions.uuid(slug) == second_uuid

    previous = doc_versions.record(f"{slug}-v1")
    assert previous["title"] == f"Document {slug}"
    assert previous["_versions"] == {"index": 1, "is_latest": False}

    latest = doc_versions.record(f"{slug}-v2")
    assert latest["title"] == "Rewritten"
    assert latest["_versions"] == {"index": 2, "is_latest": True}
    assert latest["_concept_parent"] == slug
    assert OpenDataRecord.get_latest_version(slug) == 2


def test_unchanged_document_is_skipped(fixtures_cli, doc_versions, caplog):
    """Loading the same document again does not create another version."""
    caplog.set_level(logging.INFO, logger="cli_logger")
    slug = "doc-three"
    entry = doc_data(slug, fixtures_cli.directory)
    fixtures_cli.load("docs", [entry])
    first_uuid = doc_versions.uuid(slug)

    caplog.clear()
    fixtures_cli.new_version("docs", [entry])

    assert "skipped=1" in caplog.text
    assert doc_versions.values(slug) == [slug, f"{slug}-v1"]
    assert doc_versions.uuid(slug) == first_uuid


def test_versions_of_a_slug_with_an_underscore(fixtures_cli, doc_versions):
    """A slug with an underscore does not pick up the versions of other slugs.

    The underscore is a single character wildcard for the LIKE of the database,
    so a slug that only differs in that position has to be discarded.
    """
    slug = "doc_four"
    fixtures_cli.load(
        "docs",
        [
            doc_data(slug, fixtures_cli.directory),
            doc_data("docxfour", fixtures_cli.directory),
        ],
    )
    fixtures_cli.new_version(
        "docs", [doc_data(slug, fixtures_cli.directory, title="Rewritten")]
    )

    assert [version["pid_value"] for version in entry_versions("docid", slug)] == [
        f"{slug}-v1",
        f"{slug}-v2",
    ]
    assert [
        version["pid_value"] for version in entry_versions("docid", "docxfour")
    ] == ["docxfour-v1"]


def test_replacing_a_version_keeps_its_identity(fixtures_cli, doc_versions):
    """Loading a document again in the default mode updates the version in place."""
    slug = "doc-five"
    directory = fixtures_cli.directory
    fixtures_cli.load("docs", [doc_data(slug, directory)])
    fixtures_cli.new_version("docs", [doc_data(slug, directory, title="Rewritten")])
    second_uuid = doc_versions.uuid(f"{slug}-v2")

    # The default mode of the command replaces the contents of the version
    fixtures_cli.load("docs", [doc_data(slug, directory, title="Corrected title")])

    assert doc_versions.values(slug) == [slug, f"{slug}-v1", f"{slug}-v2"]
    assert doc_versions.uuid(slug) == second_uuid

    latest = doc_versions.record(slug)
    assert latest["title"] == "Corrected title"
    # The fields that identify the entry and the version are not in the file
    assert latest["version"] == 2
    assert latest["_versions"] == {"index": 2, "is_latest": True}
    assert latest["_concept_parent"] == slug
    assert latest["_id_field"] == "slug"


def test_versions_of_a_document_without_an_experiment(fixtures_cli, doc_versions):
    """Documents are identified by their slug, which carries no experiment."""
    slug = "doc-six"
    directory = fixtures_cli.directory
    entry = doc_data(slug, directory)
    del entry["experiment"]
    fixtures_cli.load("docs", [entry])

    changed = doc_data(slug, directory, title="Rewritten")
    del changed["experiment"]
    fixtures_cli.new_version("docs", [changed])

    assert doc_versions.values(slug) == [slug, f"{slug}-v1", f"{slug}-v2"]
    assert doc_versions.uuid(slug) == doc_versions.uuid(f"{slug}-v2")
    assert doc_versions.record(f"{slug}-v1").is_latest is False
