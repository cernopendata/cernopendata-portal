# -*- coding: utf-8 -*-
#
# This file is part of CERN Open Data Portal.
# Copyright (C) 2017, 2018, 2020,2022 CERN.
#
# CERN Open Data Portal is free software; you can redistribute it and/or
# modify it under the terms of the GNU General Public License as
# published by the Free Software Foundation; either version 2 of the
# License, or (at your option) any later version.
#
# CERN Open Data Portal is distributed in the hope that it will be useful, but
# WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
# General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with Invenio; if not, write to the Free Software Foundation, Inc.,
# 59 Temple Place, Suite 330, Boston, MA 02111-1307, USA.

"""Command line interface for CERN Open Data Portal."""

import importlib.resources
import json
import logging
import os
import re
import time
import uuid
from os.path import exists, isdir

import click
from deepdiff import DeepDiff
from flask import current_app
from flask.cli import with_appcontext
from invenio_db import db
from invenio_files_rest.models import BucketTag, FileInstance, ObjectVersion
from invenio_indexer.api import RecordIndexer
from invenio_pidstore.errors import PIDDoesNotExistError
from invenio_pidstore.models import PersistentIdentifier
from sqlalchemy.exc import NoResultFound
from sqlalchemy.orm.attributes import flag_modified

from cernopendata.api import FileIndexMetadata, MultiURIFileObject, RecordFilesWithIndex
from cernopendata.modules.records.api import OpenDataRecord, prefixed_recid
from cernopendata.modules.records.minters.docid import cernopendata_docid_minter
from cernopendata.modules.records.minters.recid import cernopendata_recid_minter
from cernopendata.modules.records.minters.termid import cernopendata_termid_minter

MODE_OPTIONS = [
    "insert",
    "replace",
    "insert-or-replace",
    "insert-or-skip",
    "new-version-or-skip",
    "delete",
    "delete-or-skip",
]


def setup_cli_logger(verbose=False):
    """Sets up a dedicated logger for CLI commands."""
    logger = logging.getLogger("cli_logger")
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    return logger


option_verbose = click.option(
    "verbose", "-v", "--verbose", is_flag=True, help="Output verbose logging messages"
)


def get_jsons_from_dir(dir):
    """Get JSON files inside a dir."""
    res = []
    for root, dirs, files in os.walk(dir):
        for file in files:
            if file.endswith(".json"):
                res.append(os.path.join(root, file))
    return res


def _collect_cold_tags(record):
    """Map the (uri, checksum) of the record files to their cold storage tags."""
    buckets = [record.bucket] + [
        bucket_tag.bucket_id
        for bucket_tag in BucketTag.query.filter_by(key="record", value=str(record.id))
    ]
    cold_tags = {}
    for bucket in buckets:
        for object_version in ObjectVersion.get_by_bucket(bucket).all():
            tags = {
                tag.key: tag.value
                for tag in object_version.tags
                if tag.key in ("uri_cold", "hot_deleted")
            }
            if tags:
                file_instance = object_version.file
                cold_tags[(file_instance.uri, file_instance.checksum)] = tags
    return cold_tags


def _handle_record_files(record, data, logger=None, cold_tags=None):
    """Handles record files."""
    # let's make a copy of files, since we might change it
    logger = logging.getLogger(__name__) if not logger else logger
    real_files = []
    if "files" not in data and "file_indices" not in data:
        if "distribution" in record and "availability" in record["distribution"]:
            record["availability"] = record["distribution"]["availability"]
        else:
            # If the record doesn't have any files, it should be online
            record["availability"] = "online"
        return True
    data["_file_indices"] = []
    record["_file_indices"] = []
    if "files" in data:
        logger.info(f"  -> Detected {len(data['files'])} files")
        for file in data["files"]:
            assert "uri" in file
            assert "size" in file
            assert "checksum" in file
            if "type" in file and file["type"] == "index.json":
                logger.warning(
                    f"{file['uri']} is a file_index; moving it to file_indices"
                )
                if "file_indices" not in data:
                    data["file_indices"] = []
                    record["file_indices"] = []
                data["file_indices"].append(file)
                record["file_indices"].append(file)
            elif "type" in file and file["type"] == "index.txt":
                logger.warning(f"{file['uri']} is a txt file index; ignoring it")
            else:
                logger.info(f"  -> Detected direct file {file.get('uri')}")
                f = FileInstance.create()
                filename = file.get("uri").split("/")[-1:][0]
                f.set_uri(file.get("uri"), file.get("size"), file.get("checksum"))

                real_files.append(file)
                try:
                    obj = MultiURIFileObject.create(record.bucket, filename, f.id)
                    record_file = MultiURIFileObject(obj, {})
                    record_file.restore_cold_tags(cold_tags)
                    file_info = {
                        "bucket": str(obj.bucket_id),
                        "checksum": obj.file.checksum,
                        "key": obj.key,
                        "version_id": str(obj.version_id),
                        "availability": record_file.availability,
                    }
                    file.update(file_info)
                except Exception as e:
                    logger.error(
                        f"  -> Recid {data.get('recid')} file {filename} could not be loaded due to {str(e)}."
                    )
    if "file_indices" in data:
        logger.info(f"  -> Detected {len(data['file_indices'])} file indices")
        for file_index in data["file_indices"]:
            f = FileInstance.create()
            filename = file_index.get("uri").split("/")[-1:][0]
            f.set_uri(
                file_index.get("uri"),
                file_index.get("size"),
                file_index.get("checksum"),
            )
            FileIndexMetadata.create(
                record,
                f,
                description=file_index.get("description", filename),
                logger=logger,
                cold_tags=cold_tags,
            )
            f.delete()

    record["files"] = real_files
    data["files"] = real_files
    if record.files:
        record.files.flush()
    if record.file_indices:
        record.file_indices.flush()
        data["_file_indices"] = record["_file_indices"]
    record.check_availability()
    return True


def create_record(data, skip_files, logger=None):
    """Creates a new record."""
    id = uuid.uuid4()
    record = RecordFilesWithIndex.create(
        data, id_field="recid", id_=id, with_bucket=not skip_files
    )
    cernopendata_recid_minter(id, data)
    if not skip_files:
        if not _handle_record_files(record, data, logger):
            return None

    return record


def _entry_identity(record):
    """Return the fields that identify an entry and its version.

    The fixture files do not carry them (the recid of a record, for instance,
    is prefixed with the experiment only once the record is created), so they
    have to be kept from the entry that is being updated.
    """
    keys = ["_concept_parent", "_id_field", "_versions", "version"]
    id_field = record.get("_id_field")
    if id_field:
        keys.append(id_field)
    return {key: record[key] for key in keys if key in record}


def update_record(pid, data, skip_files, logger=None):
    """Updates the given record."""
    record = RecordFilesWithIndex.get_record(pid.object_uuid)
    identity = _entry_identity(record)
    file_keys = ["files", "_files", "file_indices", "_file_indices"]
    availability_keys = ["availability", "_availability_details"]
    cold_tags = None
    if not skip_files:
        cold_tags = _collect_cold_tags(record)
        for o in ObjectVersion.get_by_bucket(record.bucket).all():
            o.remove()
            FileInstance.query.filter_by(id=o.file_id).delete()
        FileIndexMetadata.delete_by_record(record=record)
    # This is to ensure that fields that do not appear in the new data
    # are not just kept from the previous version
    for k in list(record.keys()):
        if k in ["_bucket", "pids"]:
            continue
        if skip_files and k in file_keys + availability_keys:
            continue
        del record[k]
    if skip_files:
        record.update({k: v for k, v in data.items() if k not in file_keys})
    else:
        record.update(data)
    record.update(identity)
    if not skip_files:
        _handle_record_files(record, data, logger, cold_tags)
        record.update(data)
        record.update(identity)
        db.session.commit()
    return record


def _delete_pid(pid_field, pid_value):
    """Deletes a single PID, if it still exists."""
    logger = setup_cli_logger()
    try:
        db.session.delete(PersistentIdentifier.get(pid_field, pid_value))
    except PIDDoesNotExistError:
        logger.warning(f"No {pid_field} PID '{pid_value}'; nothing to remove.")


def _delete_entry_pids(pid, pid_field, with_oai=False):
    """Deletes the PIDs of the version of the entry that `pid` points to.

    The concept PIDs (the ones without the '-v<version>' suffix) are shared by
    all the versions of an entry, so they are only removed when they are still
    pointing to the version that is being deleted.
    """
    logger = setup_cli_logger()
    version_value = str(pid.pid_value)
    concept_value = re.sub(r"-v\d+$", "", version_value)
    object_uuid = pid.object_uuid

    values = [version_value]
    if concept_value != version_value:
        try:
            concept_pid = PersistentIdentifier.get(pid_field, concept_value)
            if concept_pid.object_uuid == object_uuid:
                values.append(concept_value)
        except PIDDoesNotExistError:
            logger.warning(
                f"No concept {pid_field} PID '{concept_value}'; nothing to remove."
            )

    for value in values:
        _delete_pid(pid_field, value)
        if with_oai:
            _delete_pid("oai", f"oai:cernopendata.cern:{value}")


def delete_record(pid, pid_field, logger=None):
    """Deletes a record, including its pid and all the buckets and files."""
    try:
        record = RecordFilesWithIndex.get_record(pid.object_uuid)
        for o in ObjectVersion.get_by_bucket(record.bucket).all():
            o.remove()
            FileInstance.query.filter_by(id=o.file_id).delete()
        FileIndexMetadata.delete_by_record(record=record)
        record.delete()
    except NoResultFound:
        if logger:
            logger.warning(
                f"No record found for {pid_field} '{pid.pid_value}'; "
                "removing the orphaned PID."
            )

    _delete_entry_pids(pid, pid_field, with_oai=True)
    return None


def create_doc(data, skip_files, logger=None):
    """Creates a new doc record."""
    id = uuid.uuid4()
    record = OpenDataRecord.create(data, "slug", id_=id)
    cernopendata_docid_minter(id, data)
    return record


def update_doc_or_glossary(pid, data, skip_files, logger=None):
    """Updates the given doc/glossary record."""
    record = OpenDataRecord.get_record(pid.object_uuid)
    identity = _entry_identity(record)
    # This is to ensure that fields that do not appear in the new data
    # are not just maintained from the previous version
    for k in list(record.keys()):
        del record[k]
    record.update(data)
    record.update(identity)
    return record


def delete_doc_or_glossary(pid, pid_field, logger=None):
    """Deletes a document or a glossary term."""
    try:
        record = OpenDataRecord.get_record(pid.object_uuid)
        record.delete()
    except NoResultFound:
        logger.warning(
            f"No record found for {pid_field} '{pid.pid_value}'; "
            "removing the orphaned PID."
        )

    _delete_entry_pids(pid, pid_field)


def create_glossary_term(data, skip_files, logger=None):
    """Creates a new glossary term record."""
    id = uuid.uuid4()
    # Let's create the object first, to get the version
    record = OpenDataRecord.create(data, "anchor", id_=id)
    cernopendata_termid_minter(id, data)
    return record


@click.group(chain=True)
def fixtures():
    """Automate site bootstrap process and testing."""


def _get_list_of_fixture_files(files, type, logger):
    """Return the list of files that should be loaded."""
    data_dir = None
    if files:
        if not exists(files[0]):
            logger.error(f"The path {files[0]} does not exist")
            return
        if isdir(files[0]):
            data_dir = files[0]
        else:
            return files
    if not data_dir:
        data_dir = str(
            importlib.resources.files("cernopendata").joinpath(
                f"modules/fixtures/data/{type}"
            )
        )

    return get_jsons_from_dir(data_dir)


def _check_or_create_new_version(create_function, data, pid_object, pid_object_concept):
    """This function compares the current record with the provided data.

    If they are not the same, it creates a new version.
    """
    record = OpenDataRecord.get_record(pid_object.object_uuid)
    diff = DeepDiff(
        data,
        record.dumps(),
        # The version and the OAI identifier are added when the entry is
        # created, so a fixture file that does not have them is not different
        exclude_paths=["root['version']", "root['pids']"],
        exclude_regex_paths=[r".*\['_.*'\]", "availability", "files"],
    )
    if not diff:
        return True, None, None
    # The number of the new version follows the entry that is being replaced,
    # and not the fixture file, where it is optional
    index = record.version_index + 1
    data["_concept_parent"] = record.concept_parent or pid_object_concept.pid_value
    data["version"] = index
    data["_versions"] = {"index": index, "is_latest": True}
    record.setdefault("_versions", {})["is_latest"] = False
    record.commit()
    new_record = create_function(data, None)
    if not new_record:
        return False, None, None
    # And let's update the PID to point to this one
    pid_object_concept.object_uuid = new_record.id
    return (True, new_record, record)


def _process_fixture_files(
    files,
    entry_type,
    schema_name,
    skip_files,
    mode,
    load_entry_data,
    pid_field,
    update_function=update_record,
    create_function=create_record,
    delete_function=delete_record,
):
    logger = setup_cli_logger()
    if mode not in MODE_OPTIONS:
        logger.error(
            f"Error: mode '{mode}' not understood. Available options are '{MODE_OPTIONS}'"
        )
        return
    indexer = RecordIndexer()
    schema = current_app.extensions["invenio-jsonschemas"].path_to_url(schema_name)

    record_json = _get_list_of_fixture_files(files, entry_type, logger)

    i = 1
    total_files = len(record_json)
    statistics = {
        "inserted": 0,
        "updated": 0,
        "error": 0,
        "skipped": 0,
        "deleted": 0,
        "new_version": 0,
    }
    for filename in record_json:
        logger.info(f"Loading records from {filename} ({i}/{total_files})...")
        i += 1
        with open(filename, "rb") as source:
            json_data = json.load(source)
            for data in json_data:
                pid = load_entry_data(data, filename)
                if not pid:
                    continue
                logger.info(f"==> Processing {entry_type} {pid}")
                logger.debug(f"  -> Detected DOI {data.get('doi')}")
                data["$schema"] = schema
                old_record = None
                try:
                    # This should be the pid of the concept
                    pid_object_concept = PersistentIdentifier.get(pid_field, pid)
                    parent = OpenDataRecord.get_record(pid_object_concept.object_uuid)
                    pid_object = PersistentIdentifier.get(pid_field, parent.pid_value)
                    if mode == "insert":
                        logger.error(
                            f"==> {entry_type.capitalize()} {pid} exists already; cannot insert it."
                        )
                        statistics["error"] += 1
                        break
                    if mode == "insert-or-skip":
                        logger.warning(
                            f"==> {entry_type.capitalize()} {pid} already exists... skipping"
                        )
                        statistics["skipped"] += 1
                        continue
                    if mode in ("delete", "delete-or-skip"):
                        record = delete_function(pid_object, pid_field)
                        action = "deleted"
                    elif mode == "new-version-or-skip":
                        status, record, old_record = _check_or_create_new_version(
                            create_function, data, pid_object, pid_object_concept
                        )
                        if not status:
                            statistics["error"] += 1
                            break
                        if not record:
                            statistics["skipped"] += 1
                            continue
                        action = "new_version"
                    else:
                        record = update_function(pid_object, data, skip_files)
                        if not record:
                            statistics["error"] += 1
                            break
                        action = "updated"
                except PIDDoesNotExistError:
                    if mode in ("replace", "delete", "delete-or-skip"):
                        logger.error(
                            f"==> {entry_type.capitalize()} {pid} does not exist; cannot {mode} it."
                        )
                        statistics["error"] += 1
                        if mode == "delete-or-skip":
                            continue
                        return statistics
                    record = create_function(data, skip_files)
                    if not record:
                        return statistics
                    action = "inserted"
                try:
                    if record:
                        record.commit()
                    db.session.commit()
                    statistics[action] += 1
                except Exception as e:
                    logger.error(f"==> There was an exception during the commit: {e}")
                    statistics["error"] += 1
                    break
                logger.info(f"==> {entry_type.capitalize()} {pid} {action}")
                if record:
                    indexer.index(record)
                if old_record:
                    indexer.index(old_record)
                db.session.expunge_all()
    return statistics


def _log_statistics(statistics, type, start_time):
    logger = setup_cli_logger()
    total_records = sum([value for value in statistics.values()])
    stats_str = ", ".join(
        f"{key}={value}" for key, value in statistics.items() if value != 0
    )
    logger.info(f"Processed {total_records} {type} ({stats_str})")
    end_time = time.time()
    duration_seconds = end_time - start_time
    records_per_second = total_records / duration_seconds if duration_seconds > 0 else 0
    logger.info(
        f"Processing took {(duration_seconds / 60):.2f} minutes "
        f"({records_per_second:.2f} {type} per second)"
    )


@fixtures.command()
@click.option("--skip-files", is_flag=True, default=False, help="Skip loading of files")
@click.option(
    "files",
    "--file",
    "-f",
    multiple=True,
    type=click.Path(exists=True),
    help="Path to the file(s) to be loaded. If not provided, all"
    "files will be loaded",
)
@click.option("--profile", is_flag=True, help="Output profiling information.")
@click.option(
    "--mode",
    required=True,
    type=click.Choice(MODE_OPTIONS),
    default="insert-or-replace",
)
@option_verbose
@with_appcontext
def records(skip_files, files, profile, mode, verbose):
    """Load all records."""
    start_time = time.time()
    logger = setup_cli_logger(verbose)
    if profile:
        import cProfile
        import pstats
        from io import StringIO

        pr = cProfile.Profile()
        pr.enable()

    def load_record_data(data, filename):
        if not data:
            logger.warning(
                f"IGNORING a possibly broken or corrupted record entry in file {filename} ..."
            )
            return False
        # The PIDs of the records are prefixed with the experiment, so the
        # recid of the fixture file has to be prefixed as well, both to find
        # the record and to compare the file with it
        data["recid"] = prefixed_recid(data["recid"], data.get("experiment"))
        return data["recid"]

    result = _process_fixture_files(
        files,
        "record",
        "records/record-v1.0.0.json",
        skip_files=skip_files,
        mode=mode,
        load_entry_data=load_record_data,
        pid_field="recid",
        update_function=update_record,
        create_function=create_record,
        delete_function=delete_record,
    )

    if profile:
        pr.disable()
        s = StringIO()
        sortby = "cumulative"
        ps = pstats.Stats(pr, stream=s).sort_stats(sortby)
        ps.print_stats()
        print(s.getvalue())

    _log_statistics(result, "records", start_time)


@fixtures.command()
@with_appcontext
@click.option(
    "files",
    "--file",
    "-f",
    multiple=True,
    type=click.Path(exists=True),
    help="Path to the file(s) to be loaded. If not provided, all"
    "files will be loaded",
)
@click.option(
    "--mode",
    required=True,
    type=click.Choice(MODE_OPTIONS),
    default="insert-or-replace",
)
@option_verbose
def glossary(files, mode, verbose):
    """Load glossary term records."""
    start_time = time.time()
    setup_cli_logger(verbose)

    def load_glossary_data(data, filename):
        return data["anchor"]

    result = _process_fixture_files(
        files,
        "terms",
        "records/glossary-term-v1.0.0.json",
        True,
        mode,
        load_glossary_data,
        "termid",
        update_function=update_doc_or_glossary,
        create_function=create_glossary_term,
        delete_function=delete_doc_or_glossary,
    )

    _log_statistics(result, "terms", start_time)


@fixtures.command()
@click.option(
    "files",
    "--file",
    "-f",
    multiple=True,
    type=click.Path(exists=True),
    help="Path to the file(s) to be loaded. If not provided, all"
    "files will be loaded",
)
@click.option(
    "--mode",
    required=True,
    type=click.Choice(MODE_OPTIONS),
    default="insert-or-replace",
)
@option_verbose
@with_appcontext
def docs(files, mode, verbose):
    """Load the document records."""
    start_time = time.time()
    setup_cli_logger(verbose)

    def read_doc_content(data, filename):
        assert data["body"]["content"]
        assert data["slug"]
        content_filename = os.path.join(
            *(
                [
                    "/",
                ]
                + filename.split("/")[:-1]
                + [
                    data["body"]["content"],
                ]
            )
        )

        with open(content_filename) as body_field:
            data["body"]["content"] = body_field.read()
        return data["slug"]

    result = _process_fixture_files(
        files,
        entry_type="docs",
        schema_name="records/docs-v1.0.0.json",
        skip_files=True,
        mode=mode,
        load_entry_data=read_doc_content,
        pid_field="docid",
        update_function=update_doc_or_glossary,
        create_function=create_doc,
        delete_function=delete_doc_or_glossary,
    )

    _log_statistics(result, "docs", start_time)


@fixtures.command()
@with_appcontext
def pids():
    """Fetch and register PIDs."""
    from invenio_db import db
    from invenio_oaiserver.fetchers import oaiid_fetcher
    from invenio_oaiserver.minters import oaiid_minter
    from invenio_pidstore.errors import PIDDoesNotExistError
    from invenio_pidstore.fetchers import recid_fetcher
    from invenio_pidstore.models import PersistentIdentifier, PIDStatus
    from invenio_records.models import RecordMetadata

    logger = setup_cli_logger()
    recids = [r.id for r in RecordMetadata.query.all()]
    db.session.expunge_all()

    with click.progressbar(recids) as bar:
        for record_id in bar:
            record = RecordMetadata.query.get(record_id)
            try:
                pid = recid_fetcher(record.id, record.json)
                found = PersistentIdentifier.get(
                    pid_type=pid.pid_type,
                    pid_value=pid.pid_value,
                    pid_provider=pid.provider.pid_provider,
                )
                logger.info(f"Found {found}.")
            except PIDDoesNotExistError:
                db.session.add(
                    PersistentIdentifier.create(
                        pid.pid_type,
                        pid.pid_value,
                        object_type="rec",
                        object_uuid=record.id,
                        status=PIDStatus.REGISTERED,
                    )
                )
            except KeyError:
                logger.warning(f"Skipped: {record.id}")
                continue

            pid_value = record.json.get("_oai", {}).get("id")
            if pid_value is None:
                pid_value = current_app.config.get("OAISERVER_ID_PREFIX") + str(
                    record.json["recid"]
                )

                record.json.setdefault("_oai", {})
                record.json["_oai"]["id"] = pid.pid_value

            pid = oaiid_fetcher(record.id, record.json)
            try:
                found = PersistentIdentifier.get(
                    pid_type=pid.pid_type,
                    pid_value=pid.pid_value,
                    pid_provider=pid.provider.pid_provider,
                )
                logger.info(f"Found {found}.")
            except PIDDoesNotExistError:
                pid = oaiid_minter(record.id, record.json)
                db.session.add(pid)

            flag_modified(record, "json")
            assert record.json["_oai"]["id"]
            db.session.add(record)
            db.session.commit()
            db.session.expunge_all()
