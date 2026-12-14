# -*- coding: utf-8 -*-
#
# This file is part of CERN Open Data Portal.
# Copyright (C) 2017 CERN.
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

import os
import shutil
import tempfile
from unittest.mock import MagicMock

import pytest
from aiosmtpd.controller import Controller
from click.testing import CliRunner
from invenio_files_rest.models import Location
from invenio_search.errors import IndexAlreadyExistsError
from invenio_search.utils import prefix_index
from sqlalchemy.engine import make_url

from cernopendata.factory import create_app


class MockSMTPHandler:
    """A mock mail server handler that captures messages."""

    def __init__(self):
        self.inbox = []

    async def handle_DATA(self, server, session, envelope):
        """Called when a message is received."""
        self.inbox.append(
            {
                "from": envelope.mail_from,
                "to": envelope.rcpt_tos,
                "data": envelope.content,
            }
        )
        return "250 OK"


@pytest.fixture
def smtp_server():
    """Fixture to set up and tear down the mock mail server."""
    handler = MockSMTPHandler()
    controller = Controller(handler, hostname="localhost", port=1026)

    controller.start()
    yield handler

    controller.stop()


@pytest.fixture(scope="session")
def instance_path():
    """Default instance path."""
    path = tempfile.mkdtemp()

    yield path

    shutil.rmtree(path)


@pytest.fixture(scope="session")
def env_config(instance_path):
    """Default instance path."""
    database_url = make_url(os.environ["INVENIO_SQLALCHEMY_DATABASE_URI"])
    os.environ.update(
        APP_INSTANCE_PATH=os.environ.get("INSTANCE_PATH", instance_path),
        INVENIO_SQLALCHEMY_DATABASE_URI=database_url.set(
            database=f"{database_url.database}_test"
        ).render_as_string(hide_password=False),
        INVENIO_SEARCH_INDEX_PREFIX="test-",
    )

    return os.environ


@pytest.fixture(scope="session")
def default_config(instance_path, env_config):
    """Default configuration."""
    # os.environ.update(
    #     INVENIO_INSTANCE_PATH=os.environ.get("INSTANCE_PATH", instance_path),
    #     INVENIO_STATIC_FOLDER=os.path.join(sys.prefix, "var/instance/static"),
    # )

    return dict(
        DEBUG_TB_ENABLED=False,
        SQLALCHEMY_DATABASE_URI=os.environ.get(
            "SQLALCHEMY_DATABASE_URI", "sqlite:///test.db"
        ),
        TESTING=True,
        MAIL_SERVER="localhost",
        MAIL_PORT=1026,
        MAIL_SUPPRESS_SEND=False,
        ACCOUNTS_SESSION_STORE_FACTORY=lambda app: MagicMock(),
        REDIS_URL=None,
        INVENIO_REDIS_URL=None,
        ACCOUNTS_SESSION_REDIS_URL=None,
        SESSION_REDIS_URL=None,
        CACHE_TYPE="SimpleCache",
        RATELIMIT_ENABLED=False,
    )


@pytest.fixture(scope="session")
def app(env_config, default_config):
    """Flask application fixture."""

    app = create_app(**default_config)

    with app.app_context():
        yield app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture(scope="module")
def database(app):
    """Setup database.

    Scope: module

    Normally, tests should use the function-scoped :py:data:`db` fixture
    instead. This fixture takes care of creating the database/tables and
    removing the tables once tests are done.
    """
    from invenio_db import db as db_
    from sqlalchemy_utils.functions import create_database, database_exists

    if not database_exists(os.environ["INVENIO_SQLALCHEMY_DATABASE_URI"]):
        create_database(os.environ["INVENIO_SQLALCHEMY_DATABASE_URI"])
    # Use unlogged tables for PostgreSQL (see https://github.com/sqlalchemy/alembic/discussions/1108)
    if db_.engine.name == "postgresql":
        from sqlalchemy.ext.compiler import compiles
        from sqlalchemy.schema import CreateTable

        @compiles(CreateTable)
        def _compile_unlogged(element, compiler, **kwargs):
            return compiler.visit_create_table(element).replace(
                "CREATE TABLE ",
                "CREATE UNLOGGED TABLE ",
            )

    db_.create_all()

    yield db_

    db_.session.remove()
    db_.drop_all()


def _search_create_indexes(current_search, current_search_client):
    """Create all registered search indexes."""
    from invenio_search.engine import search

    try:
        list(current_search.create())
    except (search.RequestError, IndexAlreadyExistsError):
        list(current_search.delete(ignore=[404]))
        list(current_search.create())
    current_search_client.indices.refresh()


def _search_delete_indexes(current_search):
    """Delete all registered search indexes."""
    list(current_search.delete(ignore=[404]))
    for my_index in current_search.index_templates.keys():
        current_search.client.indices.delete(prefix_index(my_index), ignore=[404])


@pytest.fixture(scope="module")
def search(app):
    """Setup and teardown all registered search indices.

    Scope: module

    This fixture will create all registered indexes in search and remove
    once done. Fixtures that perform changes (e.g. index or remove documents),
    should used the function-scoped :py:data:`search_clear` fixture to leave the
    indexes clean for the following tests.
    """
    from invenio_search import current_search, current_search_client

    _search_create_indexes(current_search, current_search_client)
    yield current_search_client
    _search_delete_indexes(current_search)


@pytest.fixture(scope="module")
def cli_runner():
    """Provides a Click CliRunner instance."""
    return CliRunner()


@pytest.fixture()
def location(database):
    location = Location.query.filter_by(name="local").first()
    if not location:
        location = Location(name="local", uri="var/data", default=True)
        database.session.add(location)
        database.session.commit()
    return location
