"""Tests of the creation of new versions of glossary terms."""

import logging

from cernopendata.modules.records.api import OpenDataRecord

from .utils import term_data


def test_first_version_mints_the_concept_and_the_version_pids(
    fixtures_cli, term_versions
):
    """The first version of a term gets the concept PID and the version one."""
    anchor = "term-one"
    fixtures_cli.load("glossary", [term_data(anchor)])

    assert term_versions.values(anchor) == [anchor, f"{anchor}-v1"]
    assert term_versions.uuid(anchor) == term_versions.uuid(f"{anchor}-v1")

    term = term_versions.record(anchor)
    assert term["version"] == 1
    assert term["_versions"] == {"index": 1, "is_latest": True}
    assert term["_concept_parent"] == anchor
    assert term.pid_value == f"{anchor}-v1"
    assert OpenDataRecord.get_latest_version(anchor) == 1


def test_new_version_moves_the_concept_pid(fixtures_cli, term_versions, caplog):
    """A new version of a term is a new record pointed at by the anchor."""
    caplog.set_level(logging.INFO, logger="cli_logger")
    anchor = "term-two"
    fixtures_cli.load("glossary", [term_data(anchor)])
    first_uuid = term_versions.uuid(f"{anchor}-v1")

    fixtures_cli.new_version(
        "glossary", [term_data(anchor, definition="A better definition")]
    )

    assert "new_version=1" in caplog.text
    assert term_versions.values(anchor) == [anchor, f"{anchor}-v1", f"{anchor}-v2"]

    second_uuid = term_versions.uuid(f"{anchor}-v2")
    assert second_uuid != first_uuid
    assert term_versions.uuid(anchor) == second_uuid

    previous = term_versions.record(f"{anchor}-v1")
    assert previous["definition"] == f"Definition of {anchor}"
    assert previous["_versions"] == {"index": 1, "is_latest": False}

    latest = term_versions.record(f"{anchor}-v2")
    assert latest["definition"] == "A better definition"
    assert latest["_versions"] == {"index": 2, "is_latest": True}
    assert latest["_concept_parent"] == anchor
    assert OpenDataRecord.get_latest_version(anchor) == 2


def test_unchanged_term_is_skipped(fixtures_cli, term_versions, caplog):
    """Loading the same term again does not create another version."""
    caplog.set_level(logging.INFO, logger="cli_logger")
    anchor = "term-three"
    entry = term_data(anchor)
    fixtures_cli.load("glossary", [entry])
    first_uuid = term_versions.uuid(anchor)

    caplog.clear()
    fixtures_cli.new_version("glossary", [entry])

    assert "skipped=1" in caplog.text
    assert term_versions.values(anchor) == [anchor, f"{anchor}-v1"]
    assert term_versions.uuid(anchor) == first_uuid
