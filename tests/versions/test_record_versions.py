"""Tests of the creation of new versions of records."""

import logging

from cernopendata.modules.records.api import OpenDataRecord
from cernopendata.modules.theme.views import entry_versions

from .utils import record_data


def test_first_version_mints_the_concept_and_the_version_pids(
    fixtures_cli, record_versions
):
    """The first version of a record gets the concept PID and the version one."""
    recid = "alice-7101"
    fixtures_cli.load("records", [record_data(recid)])

    assert record_versions.values(recid) == [recid, f"{recid}-v1"]
    # Both PIDs point to the same record, which is the only version there is
    assert record_versions.uuid(recid) == record_versions.uuid(f"{recid}-v1")

    record = record_versions.record(recid)
    assert record["version"] == 1
    assert record["_versions"] == {"index": 1, "is_latest": True}
    assert record["_concept_parent"] == recid
    assert record.pid_value == f"{recid}-v1"
    assert OpenDataRecord.get_latest_version(recid) == 1


def test_new_version_moves_the_concept_pid(fixtures_cli, record_versions, caplog):
    """A new version is a new record, and the concept PID follows it."""
    caplog.set_level(logging.INFO, logger="cli_logger")
    recid = "alice-7102"
    fixtures_cli.load("records", [record_data(recid)])
    first_uuid = record_versions.uuid(f"{recid}-v1")

    fixtures_cli.new_version("records", [record_data(recid, title="Reprocessed data")])

    assert "new_version=1" in caplog.text
    assert record_versions.values(recid) == [recid, f"{recid}-v1", f"{recid}-v2"]

    second_uuid = record_versions.uuid(f"{recid}-v2")
    assert second_uuid != first_uuid
    # The concept PID is the permanent entry point, so it now resolves to the
    # new version, while the previous one keeps its own version PID.
    assert record_versions.uuid(recid) == second_uuid
    assert record_versions.uuid(f"{recid}-v1") == first_uuid

    previous = record_versions.record(f"{recid}-v1")
    assert previous["title"] == f"Record {recid}"
    assert previous["_versions"] == {"index": 1, "is_latest": False}
    assert previous.is_latest is False

    latest = record_versions.record(f"{recid}-v2")
    assert latest["title"] == "Reprocessed data"
    assert latest["_versions"] == {"index": 2, "is_latest": True}
    assert latest["_concept_parent"] == recid
    assert latest.version_index == 2
    assert OpenDataRecord.get_latest_version(recid) == 2


def test_only_the_last_of_several_versions_is_the_latest(fixtures_cli, record_versions):
    """Every new version takes over, and the older ones stop being the latest."""
    recid = "alice-7103"
    fixtures_cli.load("records", [record_data(recid)])
    for index in (2, 3):
        fixtures_cli.new_version(
            "records", [record_data(recid, title=f"Version {index}")]
        )

    assert record_versions.values(recid) == [
        recid,
        f"{recid}-v1",
        f"{recid}-v2",
        f"{recid}-v3",
    ]
    assert [
        record_versions.record(f"{recid}-v{index}").is_latest for index in (1, 2, 3)
    ] == [False, False, True]
    assert record_versions.uuid(recid) == record_versions.uuid(f"{recid}-v3")
    assert OpenDataRecord.get_latest_version(recid) == 3


def test_unchanged_record_is_skipped(fixtures_cli, record_versions, caplog):
    """Loading the same data again does not create another version."""
    caplog.set_level(logging.INFO, logger="cli_logger")
    recid = "alice-7104"
    # A fixture file may carry the version of the entry, which is then compared
    # like any other field
    entry = record_data(recid, version=1)
    fixtures_cli.load("records", [entry])
    first_uuid = record_versions.uuid(recid)

    caplog.clear()
    fixtures_cli.new_version("records", [entry])

    assert "skipped=1" in caplog.text
    assert record_versions.values(recid) == [recid, f"{recid}-v1"]
    assert record_versions.uuid(recid) == first_uuid
    assert record_versions.record(recid)["_versions"] == {
        "index": 1,
        "is_latest": True,
    }


def test_entry_versions_lists_every_version_of_the_record(
    fixtures_cli, record_versions
):
    """The view helper reports all the versions, flagging the one being shown."""
    recid = "alice-7105"
    fixtures_cli.load("records", [record_data(recid)])
    for index in (2, 3):
        fixtures_cli.new_version(
            "records", [record_data(recid, title=f"Version {index}")]
        )

    current = record_versions.uuid(f"{recid}-v2")
    versions = entry_versions("recid", recid, current_uuid=current)

    assert [version["index"] for version in versions] == [1, 2, 3]
    assert [version["pid_value"] for version in versions] == [
        f"{recid}-v1",
        f"{recid}-v2",
        f"{recid}-v3",
    ]
    assert [version["is_current"] for version in versions] == [False, True, False]
    # The versions are reported with the date their record was created
    assert all(version["created"] for version in versions)


def test_new_version_of_a_record_with_a_numeric_recid(
    fixtures_cli, record_versions, caplog
):
    """A record loaded with a numeric recid also gets a new version.

    The fixture files of the portal carry numeric recids, which are prefixed
    with the experiment when the record is created, so the recid of the file
    and the value of the PIDs are not the same.
    """
    caplog.set_level(logging.INFO, logger="cli_logger")
    recid = "7107"
    prefixed = f"alice-{recid}"
    fixtures_cli.load("records", [record_data(recid)])
    first_uuid = record_versions.uuid(f"{prefixed}-v1")
    assert record_versions.record(prefixed)["_concept_parent"] == prefixed

    fixtures_cli.new_version("records", [record_data(recid, title="Reprocessed data")])

    assert "new_version=1" in caplog.text
    second_uuid = record_versions.uuid(f"{prefixed}-v2")
    assert second_uuid != first_uuid
    assert record_versions.uuid(prefixed) == second_uuid
    assert record_versions.record(f"{prefixed}-v1").is_latest is False

    latest = record_versions.record(f"{prefixed}-v2")
    assert latest["recid"] == prefixed
    assert latest["_concept_parent"] == prefixed
    assert latest["_versions"] == {"index": 2, "is_latest": True}


def test_unchanged_record_with_a_numeric_recid_is_skipped(
    fixtures_cli, record_versions, caplog
):
    """A record whose recid is a number is also compared with the fixture file."""
    caplog.set_level(logging.INFO, logger="cli_logger")
    recid = "7108"
    entry = record_data(recid)
    fixtures_cli.load("records", [entry])

    caplog.clear()
    fixtures_cli.new_version("records", [entry])

    assert "skipped=1" in caplog.text
    assert record_versions.values(f"alice-{recid}") == [
        f"alice-{recid}",
        f"alice-{recid}-v1",
    ]


def test_version_of_the_fixture_file_does_not_set_the_new_version(
    fixtures_cli, record_versions
):
    """The new version follows the entry, whatever the fixture file says."""
    recid = "alice-7109"
    fixtures_cli.load("records", [record_data(recid)])

    fixtures_cli.new_version(
        "records", [record_data(recid, title="Reprocessed data", version=7)]
    )

    assert record_versions.values(recid) == [recid, f"{recid}-v1", f"{recid}-v2"]
    latest = record_versions.record(recid)
    assert latest["version"] == 2
    assert latest["_versions"] == {"index": 2, "is_latest": True}


def test_replacing_a_version_keeps_its_identity(fixtures_cli, record_versions):
    """Loading an entry again in the default mode updates the version in place."""
    recid = "7110"
    prefixed = f"alice-{recid}"
    fixtures_cli.load("records", [record_data(recid)])
    fixtures_cli.new_version("records", [record_data(recid, title="Reprocessed data")])
    second_uuid = record_versions.uuid(f"{prefixed}-v2")

    # The default mode of the command replaces the contents of the version
    fixtures_cli.load("records", [record_data(recid, title="Corrected title")])

    assert record_versions.values(prefixed) == [
        prefixed,
        f"{prefixed}-v1",
        f"{prefixed}-v2",
    ]
    assert record_versions.uuid(prefixed) == second_uuid

    latest = record_versions.record(prefixed)
    assert latest["title"] == "Corrected title"
    # The fields that identify the entry and the version are not in the file
    assert latest["recid"] == prefixed
    assert latest["version"] == 2
    assert latest["_versions"] == {"index": 2, "is_latest": True}
    assert latest["_concept_parent"] == prefixed
    assert latest["_id_field"] == "recid"


def test_record_without_an_experiment_is_refused(fixtures_cli, record_versions):
    """The experiment is needed to build the recid, so it has to be there.

    The command stops at the entry that cannot be created, so the entries that
    come after it in the same file are not loaded either.
    """
    entry = record_data("7301")
    del entry["experiment"]

    error = fixtures_cli.load_error("records", [entry, record_data("7302")])

    assert isinstance(error, ValueError)
    assert "'experiment' must be a defined, non-empty list" in str(error)
    assert record_versions.values("7301") == []
    assert record_versions.values("alice-7301") == []
    assert record_versions.values("alice-7302") == []


def test_record_with_several_experiments_is_refused(fixtures_cli, record_versions):
    """A recid is prefixed with one experiment, so only one is accepted."""
    error = fixtures_cli.load_error(
        "records",
        [record_data("7303", experiment=["ALICE", "ATLAS", "CMS", "LHCb"])],
    )

    assert isinstance(error, ValueError)
    assert "'experiment' must contain exactly one experiment" in str(error)
    assert record_versions.values("alice-7303") == []
