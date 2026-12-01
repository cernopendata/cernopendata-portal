"""Fixtures to load entries through the fixtures CLI and inspect their versions."""

import json

import pytest
from click.testing import CliRunner
from invenio_pidstore.models import PersistentIdentifier

from cernopendata.modules.fixtures.cli import docs as docs_command
from cernopendata.modules.fixtures.cli import glossary as glossary_command
from cernopendata.modules.fixtures.cli import records as records_command
from cernopendata.modules.records.api import OpenDataRecord

COMMANDS = {
    "records": records_command,
    "docs": docs_command,
    "glossary": glossary_command,
}


class FixtureLoader:
    """Writes fixture files and loads them with the `cernopendata fixtures` CLI."""

    def __init__(self, app, directory):
        """Store the application and the directory where the files are written."""
        self.app = app
        self.directory = directory
        self.counter = 0

    def load(self, entry_type, entries, mode=None):
        """Load the given entries, returning the result of the command."""
        self.counter += 1
        fixture_file = self.directory / f"{entry_type}-{self.counter}.json"
        fixture_file.write_text(json.dumps(entries))

        args = ["-f", str(fixture_file)]
        if mode:
            args += ["--mode", mode]
        result = CliRunner().invoke(COMMANDS[entry_type], args, obj=self.app)
        if result.exception:
            raise AssertionError(
                f"'fixtures {entry_type} {' '.join(args)}' raised an exception"
            ) from result.exception
        assert result.exit_code == 0
        return result

    def new_version(self, entry_type, entries):
        """Load the entries in the mode that creates new versions."""
        return self.load(entry_type, entries, mode="new-version-or-skip")

    def load_error(self, entry_type, entries, mode=None):
        """Load entries that cannot be loaded, returning the exception raised."""
        with pytest.raises(AssertionError) as error:
            self.load(entry_type, entries, mode=mode)
        return error.value.__cause__


class EntryVersions:
    """Reads the PIDs and the records of the versions of an entry."""

    def __init__(self, pid_type):
        """Store the type of PID of the entries (recid, docid or termid)."""
        self.pid_type = pid_type

    def pid(self, pid_value):
        """Return the PID, or None if it does not exist."""
        return PersistentIdentifier.query.filter_by(
            pid_type=self.pid_type, pid_value=pid_value
        ).one_or_none()

    def uuid(self, pid_value):
        """Return the uuid of the entry that the given PID points to."""
        pid = self.pid(pid_value)
        assert pid is not None, f"There is no {self.pid_type} PID '{pid_value}'"
        return pid.object_uuid

    def record(self, pid_value):
        """Return the record that the given PID points to."""
        return OpenDataRecord.get_record(self.uuid(pid_value))

    def values(self, entry_id):
        """Return every PID value of the entry, the concept one included."""
        return sorted(
            pid.pid_value
            for pid in PersistentIdentifier.query.filter(
                PersistentIdentifier.pid_type == self.pid_type,
                PersistentIdentifier.pid_value.like(f"{entry_id}%"),
            )
        )


@pytest.fixture
def fixtures_cli(app, database, location, search, tmp_path):
    """Loader of fixture files.

    The `location` is needed because records create a bucket, and the `search`
    indices because every entry that is loaded is also indexed.
    """
    return FixtureLoader(app, tmp_path)


@pytest.fixture
def record_versions():
    """Reader of the versions of a record."""
    return EntryVersions("recid")


@pytest.fixture
def doc_versions():
    """Reader of the versions of a document."""
    return EntryVersions("docid")


@pytest.fixture
def term_versions():
    """Reader of the versions of a glossary term."""
    return EntryVersions("termid")
