# -*- coding: utf-8 -*-
#
# This file is part of CERN Open Data Portal.
# Copyright (C) 2024 CERN.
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

"""CERN Open Data Release views."""

import json
import os
from copy import deepcopy
from datetime import datetime
from itertools import chain
from pathlib import Path

import requests
from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
)
from flask_login import current_user, login_required
from invenio_db import db
from invenio_pidstore.errors import PIDDoesNotExistError
from invenio_pidstore.models import PersistentIdentifier
from sqlalchemy.exc import NoResultFound
from werkzeug.utils import secure_filename

from cernopendata.api import RecordFilesWithIndex

from .api import Release
from .models import ReleaseStatus
from .tasks import publish_release, rollback_release, stage_release
from .utils import curator_experiments, images_dir

ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif"}

# The PID type of an entry is not the name of the field that holds its
# identifier: a document has the PID type "docid", but its identifier is in
# "slug". The entries of a release are stored as the data of the entry, so
# they have to be looked up by the field, not by the PID type.
ENTRY_ID_FIELDS = {"recid": "recid", "docid": "slug", "termid": "anchor"}
MAX_IMAGE_SIZE = 5 * 1024 * 1024


class URLFetchError(Exception):
    """URL cannot be fetched or its response cannot be parsed as JSON."""

    pass


def _fetch_json(url):
    """Fetch a URL and return the parsed JSON body, or raise URLFetchError."""
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
    except requests.HTTPError as e:
        status = e.response.status_code
        reason = e.response.reason
        detail = f"{status} ({reason})" if reason else str(status)
        raise URLFetchError(
            f"The URL returned {detail}. Please check the URL and try again."
        )
    except requests.RequestException as e:
        raise URLFetchError(f"Could not reach the URL: {e}")

    try:
        return response.json()
    except ValueError:
        raise URLFetchError(
            "The URL did not return valid JSON. Please check the URL and try again."
        )


blueprint = Blueprint(
    "cernopendata_curate",
    __name__,
    template_folder="templates",
    static_folder="static",
)


def _merge_index_files(record):
    """Merge exported index_files into files."""
    files = record.get("files") or []
    for index_file in record.pop("index_files"):
        uri = index_file.get("uri", "")
        extension = uri.rsplit(".", 1)[-1] if "." in uri else "json"
        index_file["type"] = f"index.{extension}"
        files.append(index_file)
    record["files"] = files


def _strip_derived_fields(record):
    """Return the record without the fields derived when it was created."""
    if not isinstance(record, dict):
        return record
    derived_fields = (
        "_availability_details",
        "_bucket",
        "_file_indices",
        "_files",
        "bucket",
        "dataset",
    )
    return {
        field: value for field, value in record.items() if field not in derived_fields
    }


def _normalise_record(record):
    """Normalise a single exported record for release import."""
    if not isinstance(record, dict):
        return record
    # In case we are reading from the cernopandata api, where the record is in the 'metadata' field
    if "metadata" in record:
        record = record["metadata"]
    record = _strip_derived_fields(record)
    if "index_files" in record:
        _merge_index_files(record)
    return record


def _normalise_payload(payload):
    """Normalise an uploaded JSON payload into a list of items."""
    if isinstance(payload, dict):
        items = [payload]
    elif isinstance(payload, list):
        items = payload
    else:
        return payload
    return [_normalise_record(item) for item in items]


def _split_payload(payload, source_filename):
    """Return (records, documents) from an uploaded payload."""
    if isinstance(payload, dict) and (
        isinstance(payload.get("records"), list)
        or isinstance(payload.get("documents"), list)
    ):
        records = _normalise_payload(payload.get("records") or [])
        documents = payload.get("documents") or []
    else:
        items = _normalise_payload(payload)
        sample = items[0] if items else None
        is_documents = (
            isinstance(sample, dict)
            and ("slug" in sample or "body" in sample)
            and "recid" not in sample
            and "files" not in sample
        )
        records, documents = ([], items) if is_documents else (items, [])

    for doc in documents:
        doc.setdefault("_source_filename", source_filename)
    return records, documents


def _check_experiment(experiment):
    """Ensure that the experiment name is valid."""
    if not Release.validate_experiment(experiment):
        abort(404)
    curator_exps = {
        str(curator_experiment).lower()
        for curator_experiment in curator_experiments()["curator_experiments"]
    }
    if experiment.lower() not in curator_exps:
        abort(403)


@blueprint.route("/releases/create_from_entry/<id_field>/<entry_id>")
@login_required
def create_from_entry(id_field, entry_id):
    """Create a draft release using an existing record as its input."""
    try:
        pid = PersistentIdentifier.get(id_field, entry_id)
        record = RecordFilesWithIndex.get_record(pid.object_uuid)
    except (NoResultFound, PIDDoesNotExistError):
        abort(404)

    record_experiments = record.get("experiment") or []
    if not record_experiments:
        abort(404)
    experiment = str(record_experiments[0]).lower()
    _check_experiment(experiment)

    for release_metadata in Release.list_releases(experiment):
        if release_metadata.status == ReleaseStatus.PUBLISHED.value:
            continue
        if any(
            str(entry.get(ENTRY_ID_FIELDS.get(id_field, id_field))) == str(entry_id)
            for entry in chain(
                release_metadata.records or [],
                release_metadata.documents or [],
            )
        ):
            return redirect(f"/releases/{experiment}/{release_metadata.id}")

    record_data = deepcopy(record.dumps())
    # Records without an explicit version are legacy v1 records, so a copied
    # record always becomes the next version.
    record_data["version"] = int(record_data.get("version") or 1) + 1
    record_data["_versions"] = {
        "index": record_data["version"],
        "is_latest": True,
    }
    if "prerelease" in record_data:
        del record_data["prerelease"]

    release = Release.create(
        experiment=experiment,
        current_user=current_user,
        **(
            {"records": [record_data]}
            if id_field == "recid"
            else {"documents": [record_data]}
        ),
        name=f"Modify entry {id_field}={entry_id}",
    )
    return redirect(f"/releases/{experiment}/{release._metadata.id}")


@blueprint.route("/releases/api/list/<experiment>", methods=["GET"])
@login_required
def list_releases(experiment=None):
    """Return list of releases."""
    _check_experiment(experiment)
    releases = Release.list_releases(experiment)

    # Serialize
    def serialize_last_update(event):
        return {
            "status": event.status,
            "timestamp": event.timestamp.isoformat(),
            "user": event.user.email if event.user else None,
        }

    return jsonify(
        [
            {
                "id": r.id,
                "name": r.name,
                "discussion": r.discussion_url,
                "status": r.status.value,
                "last_update": (
                    serialize_last_update(r.history_events[-1])
                    if r.history_events
                    else None
                ),
                "num_records": r.num_records,
                "num_docs": r.num_docs,
                "num_errors": r.num_errors,
                "num_files": r.num_files,
            }
            for r in releases
        ]
    )


@blueprint.route("/releases/<experiment>")
@login_required
def release_view(experiment=None):
    """Landing page for the curation process."""
    _check_experiment(experiment)
    return render_template(
        "cernopendata_pages/releases.html", experiment=experiment.upper()
    )


@blueprint.route("/releases/<experiment>", methods=["POST"])
@login_required
def release_upload(experiment):
    """Upload a new release into the system."""
    _check_experiment(experiment)
    source = request.form.get("source")

    if source == "file":
        file = request.files.get("file")
        if not file.filename.endswith(".json"):
            return jsonify({"error": "Only JSON files are allowed"}), 400

        try:
            payload = json.load(file)
        except Exception as e:
            return jsonify({"error": "Invalid JSON", "details": str(e)}), 400
        source_filename = file.filename.rsplit("/", 1)[-1]

    elif source == "url":
        url = request.form.get("url")
        if not url:
            return jsonify({"error": "Missing URL"}), 400

        try:
            payload = _fetch_json(url)
        except URLFetchError as e:
            return jsonify({"error": str(e)}), 400
        source_filename = url.rsplit("/", 1)[-1]

    else:
        return jsonify({"error": "Invalid source"}), 400

    records, documents = _split_payload(payload, source_filename)

    release_metadata = payload if isinstance(payload, dict) else {}
    release = Release.create(
        experiment=experiment,
        current_user=current_user,
        name=release_metadata.get("name") or source_filename,
        description=release_metadata.get("description"),
        discussion_url=release_metadata.get("discussion_url"),
        records=records,
        documents=documents,
    )

    flash(f"Release {release._metadata.id} created.", "success")

    return render_template(
        "cernopendata_pages/releases.html", experiment=experiment.upper()
    )


def _release_state_payload(release):
    """Validation results, errors and counters of a release."""
    metadata = release._metadata
    return {
        "validations": [validation.to_dict() for validation in release.validations],
        "errors": (metadata.errors or [])[:100],
        "num_errors": metadata.num_errors or 0,
        "counts": {
            "num_records": metadata.num_records,
            "num_file_indices": metadata.num_file_indices,
            "num_files": metadata.num_files,
            "num_docs": metadata.num_docs,
        },
    }


@blueprint.route("/releases/<experiment>/<int:release_id>")
def release_detail(experiment, release_id):
    """Get the details of a release."""
    release = _get_release(experiment, release_id)
    return render_template(
        "cernopendata_pages/release_details.html",
        release=release,
        experiment=experiment,
        release_state=_release_state_payload(release),
        current_year=datetime.utcnow().year,
    )


@blueprint.route("/releases/<experiment>/<int:release_id>/state")
@login_required
def release_state(experiment, release_id):
    """Get the validation state and counters of a release."""
    release = _get_release(experiment, release_id)
    return jsonify(_release_state_payload(release))


@blueprint.route("/releases/<experiment>/<int:release_id>", methods=["PUT"])
def update_release(experiment, release_id):
    """Updte the metadata of a release: name, link and description."""
    data = request.get_json()
    release = _get_release(experiment, release_id)

    updated = release.update_metadata(data)

    return jsonify(updated)


def _release_download_filename(name, release_id):
    """Build a safe download filename from the release name."""
    base = secure_filename(name or "")
    if base.lower().endswith(".json"):
        base = base[: -len(".json")]
    return f"{base or f'release-{release_id}'}.json"


@blueprint.route("/releases/api/<experiment>/<int:release_id>")
def release_json(experiment, release_id):
    """Get the release in json."""
    release = _get_release(experiment, release_id)
    metadata = release._metadata
    body = {
        "name": metadata.name,
        "description": metadata.description,
        "discussion_url": metadata.discussion_url,
        "records": [_strip_derived_fields(record) for record in metadata.records or []],
        "documents": metadata.documents or [],
    }
    filename = _release_download_filename(metadata.name, release_id)
    return Response(
        json.dumps(body, indent=2),
        mimetype="application/json",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/generate_doi",
    methods=["POST"],
)
@login_required
def generate_doi(experiment, release_id):
    """Mint DOIs for specified records in a staged release and validate them."""
    release = _get_release(experiment, release_id, status=ReleaseStatus.STAGED)
    recids = request.json.get("recids", [])
    errors = release.generate_doi(recids)
    db.session.commit()
    return jsonify(
        {
            "status": "ok",
            "records": release.records,
            "errors": errors,
        }
    )


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/delete",
    methods=["POST"],
)
@login_required
def delete_release(experiment, release_id):
    """Delete a release."""
    release = _get_release(experiment, release_id)

    try:
        release.delete()
        flash("Release deleted successfully.", "success")
    except RuntimeError as exc:
        flash(f"Error deleting the release: {exc}", "error")

    return redirect(f"/releases/{experiment}")


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/update_records",
    methods=["POST"],
)
@login_required
def update_records(experiment, release_id):
    """Update the records of a release."""
    # Get JSON string from form

    data = request.get_json(silent=True) or {}
    records = data.get("records")
    if not records:
        return jsonify({"error": "No records provided"}), 400

    if not isinstance(records, list):
        return jsonify({"error": "Records must be a list"}), 400

    release = _get_release(experiment, release_id, lock=ReleaseStatus.EDITING)
    release.update_records(records, current_user)

    return jsonify({"status": "ok"})


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/stage",
    methods=["POST"],
)
@login_required
def stage(experiment, release_id):
    """Insert the objects defined in the release in the current system."""
    release = _get_release(
        experiment, release_id, status=ReleaseStatus.READY, lock=ReleaseStatus.STAGING
    )

    release._metadata.errors = []
    release._metadata.num_errors = 0
    db.session.add(release._metadata)
    db.session.commit()

    stage_release.delay(experiment, release_id, current_user.id)
    flash("Staging started. This may take a while for large releases.", "info")

    return redirect(f"/releases/{experiment}/{release_id}")


def _get_release(experiment, release_id, lock=False, status=None):
    """Given an experiment and a relese number, return the release object."""
    _check_experiment(experiment)

    release = Release.get(experiment, release_id)

    if not release:
        abort(404)
    if status and not release.is_status(status):
        abort(409)
    if lock and not release.lock(ReleaseStatus(release.status), lock, current_user):
        abort(409)

    return release


@blueprint.route("/releases/<experiment>/<int:release_id>/rollback", methods=["POST"])
@login_required
def rollback(experiment, release_id):
    """Remove the records from the instance."""
    release = _get_release(
        experiment,
        release_id,
        status=ReleaseStatus.STAGED,
        lock=ReleaseStatus.ROLLINGBACK,
    )

    release._metadata.errors = []
    release._metadata.num_errors = 0
    db.session.add(release._metadata)
    db.session.commit()

    rollback_release.delay(experiment, release_id, current_user.id)
    flash("Rollback started. This may take a while for large releases.", "info")

    return redirect(f"/releases/{experiment}/{release_id}")


@blueprint.route("/releases/<experiment>/<int:release_id>/publish", methods=["POST"])
@login_required
def publish(experiment, release_id):
    """Publish the records: put them in the search, and remove the box saying that they were work in progress."""
    release = _get_release(
        experiment,
        release_id,
        status=ReleaseStatus.STAGED,
        lock=ReleaseStatus.PUBLISHING,
    )

    release._metadata.errors = []
    release._metadata.num_errors = 0
    db.session.add(release._metadata)
    db.session.commit()

    publish_release.delay(experiment, release_id, current_user.id)
    flash("Publishing started. This may take a while for large releases.", "info")

    return redirect(f"/releases/{experiment}/{release_id}")


@blueprint.route("/releases/<experiment>/<int:release_id>/retry_dois", methods=["POST"])
@login_required
def retry_dois(experiment, release_id):
    """Register again the DOIs of a published release that DataCite did not accept."""
    release = _get_release(experiment, release_id, status=ReleaseStatus.PUBLISHED)
    release.retry_doi_registration()

    return jsonify({"status": "ok", **_release_state_payload(release)})


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/add_documents",
    methods=["POST"],
)
@login_required
def add_documents(experiment, release_id):
    """Add documents to a release."""
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "Missing request body"}), 400

    release = _get_release(experiment, release_id)
    source = data.get("source", "json")

    if source == "urls":
        urls = data.get("urls", [])
        if not urls:
            return jsonify({"error": "Missing URLs"}), 400
        json_docs = []
        for url in urls:
            clean_url = url.split("?")[0]
            if not clean_url.endswith(".json"):
                return (
                    jsonify(
                        {
                            "error": "The URL must point to a .json file. Please check the URL and try again."
                        }
                    ),
                    400,
                )
            try:
                payload = _fetch_json(url)
            except URLFetchError as e:
                return jsonify({"error": str(e)}), 400
            filename = clean_url.rsplit("/", 1)[-1]
            payload = payload if isinstance(payload, list) else [payload]
            for doc in payload:
                doc.setdefault("_source_filename", filename)
            json_docs.extend(payload)
        docs = json_docs
    else:
        docs = data.get("documents")
        if not docs or not isinstance(docs, list):
            return jsonify({"error": "Missing or invalid documents"}), 400

    for doc in docs:
        content = doc.get("body", {}).get("content", "")
        if isinstance(content, str) and content.endswith(".md"):
            return (
                jsonify(
                    {
                        "error": f"Document '{doc.get('slug', '?')}' has a filename pointer "
                        "in body.content. Inline the markdown text before uploading."
                    }
                ),
                400,
            )

    release.add_documents(docs, current_user)

    return jsonify(
        {"status": "ok", "num_docs": release._metadata.num_docs, "documents": docs}
    )


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/add_records",
    methods=["POST"],
)
@login_required
def add_records(experiment, release_id):
    """Add records to a release."""
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "Missing request body"}), 400

    release = _get_release(experiment, release_id)
    source = data.get("source", "json")

    if source == "url":
        url = data.get("url")
        if not url:
            return jsonify({"error": "Missing URL"}), 400
        try:
            payload = _fetch_json(url)
        except URLFetchError as e:
            return jsonify({"error": str(e)}), 400
    else:
        payload = data.get("records")
        if payload is None:
            return jsonify({"error": "Missing records"}), 400

    records = _normalise_payload(payload)
    if not isinstance(records, list):
        return jsonify({"error": "Records must be a list"}), 400

    release.add_records(records, current_user)

    return jsonify(
        {
            "status": "ok",
            "num_records": release._metadata.num_records,
            "records": records,
        }
    )


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/upload_image",
    methods=["POST"],
)
@login_required
def upload_image(experiment, release_id):
    """Upload one or more images attached to a parent document."""
    parent_slug = request.form.get("parent_slug")
    if not parent_slug:
        return jsonify({"error": "Missing parent_slug"}), 400

    files = [
        image for image in request.files.getlist("images") if image and image.filename
    ]
    if not files:
        return jsonify({"error": "No image files provided"}), 400

    release = _get_release(experiment, release_id)

    parent = next(
        (doc for doc in release.documents if doc.get("slug") == parent_slug),
        None,
    )
    if not parent:
        return (
            jsonify({"error": f"No document with slug '{parent_slug}' in release"}),
            400,
        )

    try:
        target_dir = images_dir(release_id, parent_slug)
    except ValueError:
        return jsonify({"error": "Invalid parent_slug"}), 400
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        already_existing = {p.name for p in target_dir.iterdir()}
    except OSError as e:
        return jsonify({"error": f"Could not prepare upload directory: {e}"}), 500

    images = []
    for file in files:
        filename = secure_filename(file.filename or "").lower()
        if not filename:
            return jsonify({"error": "Invalid filename"}), 400
        extension = Path(filename).suffix.lower()
        if extension not in ALLOWED_IMAGE_EXTENSIONS:
            return (
                jsonify({"error": f"Unsupported image extension: {extension}"}),
                400,
            )

        file.stream.seek(0, os.SEEK_END)
        size = file.stream.tell()
        file.stream.seek(0)
        if size > MAX_IMAGE_SIZE:
            return (
                jsonify(
                    {
                        "error": f"Image '{filename}' exceeds maximum size of "
                        f"{MAX_IMAGE_SIZE} bytes"
                    }
                ),
                400,
            )

        target_path = (target_dir / filename).resolve()
        try:
            target_path.relative_to(target_dir)
        except ValueError:
            return jsonify({"error": "Invalid filename"}), 400

        if filename in already_existing:
            return (
                jsonify(
                    {
                        "error": f"Image '{filename}' already exists for "
                        f"'{parent_slug}'. Rename the file and try again."
                    }
                ),
                409,
            )
        already_existing.add(filename)

        try:
            file.save(str(target_path))
        except OSError as e:
            return jsonify({"error": f"Could not save image '{filename}': {e}"}), 500
        images.append(
            {
                "filename": filename,
                "parent_slug": parent_slug,
                "url": f"/static/upload/{release_id}/{parent_slug}/{filename}",
            }
        )

    return jsonify({"status": "ok", "images": images})


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/images",
    methods=["GET"],
)
@login_required
def list_images(experiment, release_id):
    """Return all uploaded images for a release, grouped by parent document slug."""
    release = _get_release(experiment, release_id)

    images = []
    for doc in release.documents:
        slug = doc.get("slug")
        if not slug:
            continue
        try:
            doc_dir = images_dir(release_id, slug)
        except ValueError:
            continue
        if not doc_dir.is_dir():
            continue
        try:
            entries = sorted(doc_dir.iterdir())
        except OSError:
            current_app.logger.warning(f"Could not list images directory {doc_dir}")
            continue
        for entry in entries:
            if entry.is_file() and entry.suffix.lower() in ALLOWED_IMAGE_EXTENSIONS:
                images.append(
                    {
                        "filename": entry.name,
                        "parent_slug": slug,
                        "url": f"/static/upload/{release_id}/{slug}/{entry.name}",
                    }
                )

    return jsonify({"status": "ok", "images": images})


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/<any(records,documents):collection>/<int:index>",
    methods=["DELETE"],
)
@login_required
def delete_item(experiment, release_id, collection, index):
    """Delete a record or a document from a release."""
    editable = [ReleaseStatus.DRAFT, ReleaseStatus.READY]
    release = _get_release(experiment, release_id, status=editable)
    items = release.records if collection == "records" else release.documents
    if not 0 <= index < len(items):
        return jsonify({"error": f"No item at index {index} in {collection}"}), 404
    identifier = "recid" if collection == "records" else "slug"
    expected = request.args.get(identifier) or None
    actual = items[index].get(identifier)
    if expected != (str(actual) if actual else None):
        return (
            jsonify(
                {
                    "error": f"The {collection} of this release have changed. "
                    "Reload the page and try again."
                }
            ),
            409,
        )

    release = _get_release(
        experiment, release_id, status=editable, lock=ReleaseStatus.EDITING
    )
    items = release.remove_item(collection, index, current_user)

    return jsonify({"status": "ok", collection: items})


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/images/<parent_slug>/<filename>",
    methods=["DELETE"],
)
@login_required
def delete_image(experiment, release_id, parent_slug, filename):
    """Delete a single uploaded image from a release."""
    release = _get_release(experiment, release_id)

    parent = next(
        (doc for doc in release.documents if doc.get("slug") == parent_slug),
        None,
    )
    if not parent:
        return (
            jsonify({"error": f"No document with slug '{parent_slug}' in release"}),
            404,
        )

    try:
        slug_dir = images_dir(release_id, parent_slug)
    except ValueError:
        return jsonify({"error": "Invalid parent_slug"}), 400

    safe_filename = secure_filename(filename)
    if not safe_filename:
        return jsonify({"error": "Invalid filename"}), 400
    target_path = (slug_dir / safe_filename).resolve()
    try:
        target_path.relative_to(slug_dir)
    except ValueError:
        return jsonify({"error": "Invalid filename"}), 400

    if not target_path.is_file():
        return jsonify({"error": "Image not found"}), 404

    try:
        target_path.unlink()
    except FileNotFoundError:
        return jsonify({"error": "Image not found."}), 404
    except OSError as e:
        return jsonify({"error": f"Could not delete image: {e}"}), 500

    try:
        if slug_dir.is_dir() and not any(slug_dir.iterdir()):
            slug_dir.rmdir()
    except OSError:
        current_app.logger.warning(f"Could not remove images directory {slug_dir}")

    return jsonify({"status": "ok"})


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/images/<parent_slug>/<filename>",
    methods=["PUT"],
)
@login_required
def rename_image(experiment, release_id, parent_slug, filename):
    """Rename a single uploaded image."""
    data = request.get_json(silent=True) or {}
    new_filename = data.get("filename")
    if not new_filename:
        return jsonify({"error": "Missing filename"}), 400

    release = _get_release(experiment, release_id)

    parent = next(
        (doc for doc in release.documents if doc.get("slug") == parent_slug),
        None,
    )
    if not parent:
        return (
            jsonify({"error": f"No document with slug '{parent_slug}' in release"}),
            404,
        )

    try:
        slug_dir = images_dir(release_id, parent_slug)
    except ValueError:
        return jsonify({"error": "Invalid parent_slug"}), 400

    safe_old = secure_filename(filename).lower()
    safe_new = secure_filename(new_filename).lower()
    if not safe_old or not safe_new:
        return jsonify({"error": "Invalid filename"}), 400

    new_extension = Path(safe_new).suffix.lower()
    if new_extension not in ALLOWED_IMAGE_EXTENSIONS:
        return (
            jsonify({"error": f"Unsupported image extension: {new_extension}"}),
            400,
        )

    source_path = (slug_dir / safe_old).resolve()
    target_path = (slug_dir / safe_new).resolve()
    try:
        source_path.relative_to(slug_dir)
        target_path.relative_to(slug_dir)
    except ValueError:
        return jsonify({"error": "Invalid filename"}), 400

    if not source_path.is_file():
        return jsonify({"error": "Image not found"}), 404

    if target_path == source_path:
        return jsonify(
            {
                "status": "ok",
                "image": {
                    "filename": safe_new,
                    "parent_slug": parent_slug,
                    "url": f"/static/upload/{release_id}/{parent_slug}/{safe_new}",
                },
            }
        )

    if target_path.exists():
        return (
            jsonify(
                {
                    "error": f"An image named '{safe_new}' already exists. "
                    "Choose a different name."
                }
            ),
            409,
        )

    try:
        source_path.rename(target_path)
    except OSError as e:
        return jsonify({"error": f"Could not rename image: {e}"}), 500

    return jsonify(
        {
            "status": "ok",
            "image": {
                "filename": safe_new,
                "parent_slug": parent_slug,
                "url": f"/static/upload/{release_id}/{parent_slug}/{safe_new}",
            },
        }
    )


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/documents/<slug>",
    methods=["PUT"],
)
@login_required
def update_document(experiment, release_id, slug):
    """Update a document in a release."""
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "Missing request body"}), 400
    updated_doc = data.get("document")
    if not updated_doc:
        return jsonify({"error": "Missing document data"}), 400

    release = _get_release(experiment, release_id)
    try:
        release.update_document(slug, updated_doc, current_user)
    except ValueError as e:
        return jsonify({"error": str(e)}), 404

    return jsonify({"status": "ok"})


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/bulk_records/preview",
    methods=["POST"],
)
@login_required
def bulk_edit_records_preview(experiment, release_id):
    """Preview the changes that a bulk action would do."""
    payload = request.get_json()
    updates = payload.get("updates", {})

    release = _get_release(experiment, release_id)
    diffs = release.bulk_preview(updates)
    return {
        "total_records": len(release.records),
        "diffed_records": len(diffs),
        "diffs": diffs,
    }


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/bulk_records/apply",
    methods=["POST"],
)
@login_required
def bulk_edit_records_apply(experiment, release_id):
    """Perform a bulk update on all the records."""
    data = request.get_json(silent=True) or {}
    updates = data.get("updates")

    if not updates:
        return jsonify({"error": "Missing updates"}), 400

    release = _get_release(experiment, release_id, lock=ReleaseStatus.EDITING)
    diff = release.bulk_update(updates, current_user)

    return jsonify({"status": "ok", "updated": diff, "records": release.records})


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/fix_checks",
    methods=["POST"],
)
@login_required
def fix_checks(experiment, release_id):
    """Fix automatically part of the metadata of the release."""
    release = _get_release(
        experiment,
        release_id,
        status=[ReleaseStatus.DRAFT, ReleaseStatus.READY],
        lock=ReleaseStatus.EDITING,
    )
    summary = release.fix_checks(current_user)

    return jsonify(
        {
            "status": "ok",
            **summary,
            "records": release.records,
            "documents": release.documents,
        }
    )


@blueprint.route(
    "/releases/<experiment>/<int:release_id>/validations/<int:validation_id>/enable",
    methods=["POST"],
)
@login_required
def enable_validation(experiment, release_id, validation_id):
    """Enables a validation."""
    release = _get_release(
        experiment,
        release_id,
        status=[ReleaseStatus.DRAFT, ReleaseStatus.READY],
    )
    data = request.get_json() or {}
    enabled = data.get("enabled")

    release.enable_validation(validation_id, enabled, current_user)

    return {"success": True}, 200


@blueprint.route("/releases/preview_record", methods=["POST"])
@login_required
def preview_record():
    """Preview a record."""
    data = request.json
    if not data or not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON payload"}), 400
    return {
        "html": render_template(
            [
                "cernopendata_records_ui/records/record_detail.html",
            ],
            pid=data.get("recid", ""),
            record=data,
            title=data.get("title", "Untitled record") + " | CERN Open Data Portal",
        )
    }


@blueprint.route("/releases/preview_document", methods=["POST"])
@login_required
def preview_document():
    """Preview a document."""
    data = request.json
    if not data or not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON payload"}), 400
    return {
        "html": render_template(
            ["cernopendata_records_ui/docs/detail.html"],
            pid=data.get("slug", ""),
            record=data,
            title=data.get("title", "Untitled document") + " | CERN Open Data Portal",
        )
    }
