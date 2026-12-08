# -*- coding: utf-8 -*-
#
# This file is part of CERN Open Data Portal.
# Copyright (C) 2021 CERN.
#
# CERN Open Data Portal is free software; you can redistribute it
# and/or modify it under the terms of the GNU General Public License as
# published by the Free Software Foundation; either version 2 of the
# License, or (at your option) any later version.
#
# CERN Open Data Portal is distributed in the hope that it will be
# useful, but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
# General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with CERN Open Data Portal; if not, write to the
# Free Software Foundation, Inc., 59 Temple Place, Suite 330, Boston,
# MA 02111-1307, USA.
#
# In applying this license, CERN does not
# waive the privileges and immunities granted to it by virtue of its status
# as an Intergovernmental Organization or submit itself to any jurisdiction.

import json
import logging
from unittest.mock import MagicMock

import pytest
from invenio_files_rest.models import Location
from invenio_indexer.api import RecordIndexer
from invenio_pidstore.errors import PIDDoesNotExistError
from invenio_pidstore.models import PersistentIdentifier
from invenio_records.models import RecordMetadata
from werkzeug.exceptions import NotFound

from cernopendata.modules.fixtures.cli import (
    create_record,
    delete_record,
    update_record,
)
from cernopendata.modules.records.utils import eos_send_file_or_404, record_file_page


def test_file(app, database, search, monkeypatch):
    """Checking that records can be inserted"""
    data = {
        "$schema": app.extensions["invenio-jsonschemas"].path_to_url(
            "records/record-v1.0.0.json"
        ),
        "recid": "1114",
        "date_published": "2024",
        "experiment": ["ALICE"],
        "publisher": "CERN Open Data Portal",
        "title": "Dummy file",
        "type": {
            "primary": "Dataset",
            "secondary": ["Derived"],
        },
        "files": [
            {"checksum": "adler32:9719fd6a", "size": 1053, "uri": "root://foo/bar"}
        ],
    }
    location = Location(name="local", uri="var/data", default=True)
    database.session.add(location)
    record = create_record(data, False)

    indexer = RecordIndexer()
    done = indexer.index(record)

    assert done["_index"] == "records-record-v1.0.0"
    with app.test_request_context("/group=1"):
        req = record_file_page(
            None,
            record,
        )
        response = json.loads(req.response[0])
    assert response["files"][0]["uri"] == "root://foo/bar"

    path_mock = MagicMock()
    path_mock.return_value.stat.return_value.st_size = 2048
    monkeypatch.setattr("cernopendata.modules.records.utils.Path", path_mock)
    monkeypatch.setattr("invenio_files_rest.storage.PyFSFileStorage.open", MagicMock())
    with app.test_request_context():
        download = eos_send_file_or_404("foo/baz")
        assert download.headers["Content-Length"] == "2048"
        path_mock.assert_called_with("/eos/opendata/foo/baz")
        path_mock.return_value.stat.side_effect = FileNotFoundError
        with pytest.raises(NotFound):
            eos_send_file_or_404("foo/missing")
    record.commit()
    data2 = {
        "$schema": app.extensions["invenio-jsonschemas"].path_to_url(
            "records/record-v1.0.0.json"
        ),
        "recid": "71114",
        "date_published": "2024",
        "experiment": ["ALICE"],
        "publisher": "CERN Open Data Portal",
        "title": "File modified",
        "type": {
            "primary": "Dataset",
            "secondary": ["Derived"],
        },
        "files": [
            {"checksum": "adler32:9719fd6a", "size": 1053, "uri": "root://foo/bar"}
        ],
    }
    pid = PersistentIdentifier.get("recid", data["recid"])
    # The first time that an update is done, it usually works
    record = update_record(pid, data2, False)
    record.commit()

    data3 = {
        "$schema": app.extensions["invenio-jsonschemas"].path_to_url(
            "records/record-v1.0.0.json"
        ),
        "recid": "71114",
        "date_published": "2024",
        "experiment": ["ALICE"],
        "publisher": "CERN Open Data Portal",
        "title": "File modified",
        "type": {
            "primary": "Dataset",
            "secondary": ["Derived"],
        },
        "files": [
            {"checksum": "adler32:9719fd6a", "size": 1053, "uri": "root://foo/bar"}
        ],
    }
    # Let's make sure that a new update still works. This used to fail because the first update
    # was removing the bucket
    record = update_record(pid, data3, False)
    record.commit()

    delete_record(pid, "recid")
    database.session.commit()

    with pytest.raises(PIDDoesNotExistError):
        PersistentIdentifier.get("recid", data["recid"])
    with pytest.raises(PIDDoesNotExistError):
        PersistentIdentifier.get("oai", f"oai:cernopendata.cern:{data['recid']}")


def test_delete_record_already_gone(app, database, caplog):
    """Deleting a record whose record and OAI PID are already gone."""
    data = {
        "$schema": app.extensions["invenio-jsonschemas"].path_to_url(
            "records/record-v1.0.0.json"
        ),
        "recid": "1115",
        "date_published": "2024",
        "experiment": ["ALICE"],
        "publisher": "CERN Open Data Portal",
        "title": "Dummy file",
        "type": {
            "primary": "Dataset",
            "secondary": ["Derived"],
        },
    }
    create_record(data, True)
    pid = PersistentIdentifier.get("recid", data["recid"])
    RecordMetadata.query.filter_by(id=pid.object_uuid).delete()
    database.session.delete(
        PersistentIdentifier.get("oai", f"oai:cernopendata.cern:{data['recid']}")
    )
    database.session.commit()

    with caplog.at_level(logging.WARNING, logger="cernopendata"):
        delete_record(pid, "recid")
    database.session.commit()

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2
    assert all(data["recid"] in r.getMessage() for r in warnings)
    with pytest.raises(PIDDoesNotExistError):
        PersistentIdentifier.get("recid", data["recid"])
