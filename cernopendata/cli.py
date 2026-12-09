# -*- coding: utf-8 -*-

"""Command line interface for CERN Open Data Portal."""

import click
from flask.helpers import get_debug_flag
from invenio_base.app import create_cli
from werkzeug.serving import run_simple

from .factory import create_app
from .modules.datacite.cli import datacite
from .modules.fixtures.cli import fixtures

# Werkzeug has two reloaders. It picks the one of watchdog by itself whenever
# watchdog is installed, and that one waits for the file events of inotify,
# which never arrive for a change made on the host through the bind mount of
# the sources: the watches are created, but no event is ever delivered, so the
# change is never detected. The other one compares the modification times of
# the files, and that one does see the change. `cernopendata run` is the
# `flask run` of invenio, which offers no way of choosing it, hence `rundev`.
RELOADER_TYPE = "stat"

# Only the application sources are watched. Without these exclusions the
# reloader also walks the virtualenv and the standard library, which are
# thousands of files that never change.
RELOADER_EXCLUDE_PATTERNS = ["/opt/invenio/src/.venv*", "/usr/local/lib/python3*"]


@click.command()
@click.option("-h", "--host", default="0.0.0.0", help="The interface to bind to.")
@click.option("-p", "--port", default=5000, type=int, help="The port to bind to.")
def rundev(host, port):
    """Run the development server, reloading it when the sources change."""
    run_simple(
        host,
        port,
        create_app(),
        use_reloader=True,
        reloader_type=RELOADER_TYPE,
        use_debugger=get_debug_flag(),
        threaded=True,
        exclude_patterns=RELOADER_EXCLUDE_PATTERNS,
    )


cli = create_cli(create_app=create_app)
cli.add_command(fixtures)
cli.add_command(datacite)
cli.add_command(rundev)
