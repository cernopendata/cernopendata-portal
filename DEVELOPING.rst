============
 Developing
============

.. contents::
   :backlinks: none

Installation
============

You can run a local CERN Open Data instance for development purposes using
container technology such as Docker or Podman.

This repository contains the CERN Open Data portal infrastructure code. The
content lives in a separate repository, `opendata.cern.ch
<https://github.com/cernopendata/opendata.cern.ch>`_. The development
configuration (``docker-compose-dev.yml``) mounts the content repository from
``../opendata.cern.ch``, so it should be cloned as a sibling directory of this
one:

.. code-block:: console

   $ git clone https://github.com/cernopendata/opendata.cern.ch

Install with Docker
-------------------

One popular solution to develop the CERN Open Data instance locally is to use
Docker. For development purposes, please use the ``docker-compose-dev.yml``
configuration. The source code directory will be mounted in the container and
the system will be ready for "live editing". This is useful for active feature
development or for pull request integration purposes. A usage example:

.. code-block:: console

   $ ./scripts/generate-localhost-certificate.sh
   $ docker compose -f docker-compose.yml -f docker-compose-dev.yml build
   $ docker compose -f docker-compose.yml -f docker-compose-dev.yml up -d
   $ docker exec -i -t cernopendata-portal-web-1 /code/scripts/populate-instance.sh
   $ docker exec -i -t cernopendata-portal-web-1 \
       cernopendata fixtures records --mode insert -f /content/data/records/cms-primary-datasets.json
   $ firefox http://0.0.0.0:8000/
   $ docker compose -f docker-compose-dev.yml down -v

The ``Dockerfile`` builds in several stages. Everything that needs a compiler
or development headers -- Boost.Python, the gfal2 Python bindings, the
virtualenv and the webpack bundles -- is built in a ``builder`` stage that is
then discarded; the image that ships is plain Debian with only the runtime
libraries, and Python and the build products copied in from the builder.
``docker-compose-dev.yml`` builds the ``dev`` target, which adds Node, pnpm,
``uv`` and the webpack build tree on top, so that the webpack commands keep
working inside the container. Plain ``docker compose build`` builds the slim
``production`` target, which has none of those.

Both halves of the "live editing" need a watcher that compares the
modification times of the files, because the file events of inotify do not
cross the bind mount of the sources: inside the container the watches are
created, but a change made on the host delivers no event, so nothing is ever
detected. The web server is therefore started by ``cernopendata rundev`` (see
``scripts/start-server-debug.sh``), which runs werkzeug with the reloader that
stats the sources, rather than the one of watchdog that ``cernopendata run
--reload`` picks by itself. The JavaScript and the CSS are watched by the
``assets`` service, for the same reason and with ``WATCHPACK_POLLING``; see
`Working with UI packages`_.

If you want to simulate production-like deployment conditions locally, please
use the ``docker-compose.yml`` configuration. This is useful for tuning overall
system performance such as reverse proxy caching. The source code directory
will not be mounted in the container in this case. A usage example:

.. code-block:: console

   $ ./scripts/generate-localhost-certificate.sh
   $ docker compose build
   $ docker compose up -d
   $ docker exec -i -t cernopendata-portal-web-1 /code/scripts/populate-instance.sh
   $ firefox http://0.0.0.0/
   $ docker compose down -v

Install with Podman
-------------------

Another possibility to develop the CERN Open Data instance locally is to use
the Podman container technology. This has an advantage that your containers
will be running in the regular user space, not requiring any superuser access.

If you are using Linux operating system with SELinux, and would like to use the
developer-oriented installation method with the live code-reload feature, then
please configure your SELinux to use either "permissive", "minimal" or
"disabled" policy. You can use the ``getsebool`` command to show your current
SELinux policy level.

An example of a Podman development session:

.. code-block:: console

   $ ./scripts/generate-localhost-certificate.sh
   $ podman-compose -f docker-compose-dev.yml --podman-build-args='--format docker' build
   $ podman-compose -f docker-compose-dev.yml up
   $ podman exec -i -t cernopendata-portal_web_1 \
       ./scripts/populate-instance.sh --skip-docs --skip-glossary
   $ podman exec -i -t cernopendata-portal_web_1 \
       cernopendata fixtures records --mode insert -f /content/data/records/cms-primary-datasets.json
   $ firefox http://0.0.0.0:8000/
   $ podman-compose -f docker-compose-dev.yml down -v

Note that if you would like to test production-like conditions with Podman, you
will have to allow the regular user processes to listen to privileged
HTTP/HTTPS ports, for example by allowing all ports from 80 up:

.. code-block:: console

   $ echo 80 | sudo tee /proc/sys/net/ipv4/ip_unprivileged_port_start

Then, when you are done with the testing, you can return back to the default
operating system configuration allowing only ports 1024 and up:

.. code-block:: console

   $ echo 1024 | sudo tee /proc/sys/net/ipv4/ip_unprivileged_port_start

Development tips
================

Working with database migrations
--------------------------------

Database schema changes are managed with Alembic via ``invenio-db``.
The revisions of this repository live in ``cernopendata/alembic/`` and belong to the ``cernopendata`` branch.

When you change a model:

1. Create a revision, before rebuilding your local instance.
   It is generated from the difference between the models and your local database:

   .. code-block:: console

      $ docker exec -i -t cernopendata-portal-web-1 cernopendata alembic revision "<message>" -b cernopendata

2. Review the generated file in ``cernopendata/alembic/``:

   * Remove operations on tables that do not belong to this repository.
   * Rewrite renames, which are generated as a drop followed by an add.
   * Add new enum values by hand, as they are not detected.

3. Apply it, then test its downgrade and upgrade.

   .. code-block:: console

      $ docker exec -i -t cernopendata-portal-web-1 cernopendata alembic upgrade cernopendata@head
      $ docker exec -i -t cernopendata-portal-web-1 cernopendata alembic downgrade cernopendata@<previous revision>

4. Commit the revision together with the model change.

After a release with a new revision has rolled out, run this in the web pod of each instance:

.. code-block:: console

   $ cernopendata alembic upgrade cernopendata@head

Always upgrade ``cernopendata@head``, never ``heads``, which would also run Invenio's own migrations.
On deployed instances, never downgrade below ``c17474edeffe``, the baseline.

To inspect the state of the database, use ``cernopendata alembic current``, ``heads`` or ``branches``.

Running tests
-------------

Run the test suite inside the ``web`` container, either fully or for a single file or test:

.. code-block:: console

   $ docker exec -i -t cernopendata-portal-web-1 pytest
   $ docker exec -i -t cernopendata-portal-web-1 pytest tests/test_insert.py
   $ docker exec -i -t cernopendata-portal-web-1 pytest tests/test_insert.py::test_insert_twice

To run the tests the same way as the CI pipeline, which also reinstalls the package with its test dependencies, use:

.. code-block:: console

   $ docker exec -i -t cernopendata-portal-web-1 ./run-tests.sh --check-pytest

Working with Markdown
---------------------

The portal uses `Python-markdown <https://python-markdown.github.io/>`_ for
Markdown rendering. There are `some differences
<https://python-markdown.github.io/#differences>`_ between this implementation
and the `syntax rules <https://daringfireball.net/projects/markdown/syntax>`_,
mainly concerning lists:

* You must always use 4 spaces (or a tab) for indentation and the same
  character (-, \*, +, numbers) for items list.
* To add a Table Of Contents to a document place the identifier ``[TOC]``
  where you want it to be.

The following extensions are enabled:

* `markdown.extensions.attr_list <https://python-markdown.github.io/extensions/attr_list/>`_
* `markdown.extensions.tables <https://python-markdown.github.io/extensions/tables/>`_
* `markdown.extensions.toc <https://python-markdown.github.io/extensions/toc/>`_
* `pymdownx.magiclink <https://facelessuser.github.io/pymdown-extensions/extensions/magiclink/>`_
* `pymdownx.betterem <https://facelessuser.github.io/pymdown-extensions/extensions/betterem/>`_
* `pymdownx.tilde <https://facelessuser.github.io/pymdown-extensions/extensions/tilde/>`_
* `pymdownx.emoji <https://facelessuser.github.io/pymdown-extensions/extensions/emoji/>`_
* `pymdownx.tasklist <https://facelessuser.github.io/pymdown-extensions/extensions/tasklist/>`_
* `pymdownx.superfences <https://facelessuser.github.io/pymdown-extensions/extensions/superfences/>`_
* `mdx_math <https://pypi.org/project/python-markdown-math/>`_

Working with LaTeX
------------------

LaTeX is enabled with the `mdx_math` extension. Inline equations are between
single ``$``, e.g. ``$E = m c^2$``. For standalone math, use ``\[...\]``.

Working with docs
-----------------

If you are working with docs, for example ``/docs/cms-simulated-dataset-names``,
and you edit the fixtures under ``/content/data/docs``, you
will need to re-upload the docs fixtures to see your changes. For example, you
can re-upload all the docs by cleaning the instance first:

.. code-block:: console

   $ docker exec -i -t cernopendata-portal-web-1 /code/scripts/clean-instance.sh
   $ docker exec -i -t cernopendata-portal-web-1 /code/scripts/populate-instance.sh

Working with records
--------------------

If you are working with certain records only, for example OPERA datasets and
events, you can edit the fixtures under
``/content/data/records`` and upload only the files you
wish by doing:

.. code-block:: console

   $ docker exec -i -t cernopendata-portal-web-1 /code/scripts/populate-instance.sh
   $ docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-author-list-multiplicity.json --mode insert
   $ docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-author-list-tau.json --mode insert
   $ docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-detector-events-multiplicity.json --mode insert
   $ docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-detector-events-tau.json --mode insert
   $ docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-ecc-datasets.json --mode insert
   $ docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-ed-datasets.json --mode insert

If you alter one of the fixture files, you can upload your changes by using the
``replace`` mode:

.. code-block:: console

   $ docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-ed-datasets.json --mode replace

Working with proxy
------------------

If you are working in a production environment and you need to delete the proxy
cache content, you can run:

.. code-block:: console

   $ docker exec cernopendata-portal-nginx-1 find /var/cache/nginx -type f -delete

Working with UI packages
------------------------

The JavaScript and the CSS of the UI packages are watched by the ``assets``
service, which comes up with the rest of the development stack, so their "live
editing" needs no command of your own. It needs the JavaScript tool-chain, so
like ``web`` it is built from the ``dev`` target. Its output is worth keeping
on a terminal of its own, since it is where a failed build is reported:

.. code-block:: console

   $ docker compose -f docker-compose.yml -f docker-compose-dev.yml logs -f assets

An edit is rebuilt in a few seconds and a reload of the page shows it. Neither
``invenio collect`` nor a restart of the web server is needed: webpack writes
into the ``static`` volume that ``web`` serves, and the manifest is read again
on every render.

On start the service collects the sources of the bundles into the webpack
project again. While ``DEBUG`` is set they are collected as links into
``/code``, which is what lets webpack watch the sources themselves, but the
collection never replaces a file that already exists, and the image was built
with copies. The service therefore removes the collected directories first and
leaves ``node_modules`` alone, so its start costs seconds rather than a full
install.

Keep in mind that the ``package.json`` of the project has to be written again
when adding or removing dependencies, which the watcher does not do:

.. code-block:: console

   $ docker exec -i -t cernopendata-portal-assets-1 cernopendata webpack create install
   $ docker compose -f docker-compose.yml -f docker-compose-dev.yml restart assets

Working with iSpy visualizer
----------------------------

CSS dependencies which are needed for iSpy CMS visualizer are sandboxed in order
to make it compatible with ``Semantic UI``. This was achieved by:

* Wrapping all the ``Bootstrap`` html with a ``<div class="bootstrap-ispy">``
* Prefixing all the css classes of ``Bootstrap`` framework and custom ispy css file with ``bootstrap-ispy`` class.
* As a result ``Bootstrap`` css can be used inside a div with ``bootstrap-ispy`` class without any conflicts with ``Semantic UI``.

Procedure to prefix css files with ``bootstrap-ispy`` class:

* Download unminified version (CMS visualizer currently uses Bootstrap v3.3.1) of the ``Bootstrap`` framework from the official website (usually it's bootstrap.css file)
* Install LESS preprocessor locally: ``npm install -g less``
* Create a file ``prefix-bootstrap.less`` which contains the following:

.. code-block:: console

   .bootstrap-ispy {
      @import (less) 'bootstrap.css';
   }

* Preprocess css file with LESS to generate a new prefixed file (it will create ``bootstrap-prefixed.css`` file):

.. code-block:: console

   lessc prefix-bootstrap.less bootstrap-prefixed.css

* Place this file in ``/static/assets/`` to serve it
* Same exact procedure needs to be done for custom `ispy.css file <https://github.com/cms-outreach/ispy-webgl/blob/master/css/ispy.css>`_

Working with cold storage
-------------------------

By default ``populate-instance.sh`` registers the cold storage location on EOS and CTA with FTS transfers.
To use local locations for easier local testing, populate the instance with ``--local-cold-storage``:

.. code-block:: console

   $ docker exec -i -t cernopendata-portal-web-1 /code/scripts/populate-instance.sh --local-cold-storage

This registers two local directories instead, with ``cp`` transfers, so the
whole archive, clear-hot and stage pipeline runs offline. With
``docker-compose-dev.yml`` they are stored in ``data/cold/``.

The fixture records point at EOS, so they cannot be used with the local
locations. Create a record whose files live under the local hot path instead:

.. code-block:: console

   $ docker exec -i -t cernopendata-portal-web-1 cernopendata shell scripts/create-cold-test-record.py

To move the files of the record to the local cold storage, use the commands:

.. code-block:: console

   $ docker exec -i -t cernopendata-portal-web-1 cernopendata cold archive 900000 --register
   $ docker exec -i -t cernopendata-portal-web-1 cernopendata cold process-transfers
   $ docker exec -i -t cernopendata-portal-web-1 cernopendata cold clear-hot 900000
   $ docker exec -i -t cernopendata-portal-web-1 cernopendata cold list 900000

The record can be staged back by requesting it on its record page, and then running:

.. code-block:: console

   $ docker exec -i -t cernopendata-portal-web-1 cernopendata cold process-requests
   $ docker exec -i -t cernopendata-portal-web-1 cernopendata cold process-transfers
   $ docker exec -i -t cernopendata-portal-web-1 cernopendata cold process-requests

The first command will set the request as started, the second one will make the transfers, and the final command will complete the request.

Modify ``scripts/create-cold-test-record.py`` to create different records if needed.

Switching between PROD and DEV contexts
---------------------------------------

If you need to switch between testing a feature is the development environment
context (using ``docker-compose-dev.yml``) and the production environment
context (using ``docker-compose.yml``), you can use a helper script joining the
above tips together to quickly initialise your working environment.

For switching from any mode to the production mode working on OPERA records, you
can do:

.. code-block:: shell

   docker compose down -v
   docker compose -f docker-compose-dev.yml down -v
   docker compose build
   docker compose up -d
   sleep 20
   docker exec -i -t cernopendata-portal-web-1 /code/scripts/populate-instance.sh
   docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-author-list-multiplicity.json --mode insert
   docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-author-list-tau.json --mode insert
   docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-detector-events-multiplicity.json --mode insert
   docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-detector-events-tau.json --mode insert
   docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-ecc-datasets.json --mode insert
   docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-ed-datasets.json --mode insert

For switching from any mode to the development mode working on OPERA records,
you can do:

.. code-block:: shell

   docker compose down -v
   docker compose -f docker-compose-dev.yml down -v
   docker compose -f docker-compose-dev.yml build
   docker compose -f docker-compose-dev.yml up -d
   sleep 20
   docker exec -i -t cernopendata-portal-web-1 /code/scripts/populate-instance.sh
   docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/cms-derived-csv-Run2011A.json --mode insert
   docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-author-list-multiplicity.json --mode insert
   docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-author-list-tau.json --mode insert
   docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-detector-events-multiplicity.json --mode insert
   docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-detector-events-tau.json --mode insert
   docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-ecc-datasets.json --mode insert
   docker exec -i -t cernopendata-portal-web-1 cernopendata fixtures records -f /content/data/records/opera-ed-datasets.json --mode insert

Beware when switching between production and development or between different
version of Python, since this may necessitate to delete all `*.pyc` and similar
files created during development. The best is to make sure that you don't have
any non-committed changes to the source code in your workspace and then to
clean your workspace fully by running:

.. code-block:: shell

   sudo git clean -d -ff -x

Appendix: Git workflow
======================

Here is detailed example of our `GitHub flow
<https://guides.github.com/introduction/flow/index.html>`_.

Setting up repository
---------------------

Let's assume your GitHub account name is ``johndoe``.

Firstly, fork `opendata.cern.ch repository
<https://github.com/cernopendata/opendata.cern.ch/>`_ by using the
"Fork" button on the top right.  This will give you your personal
repository:

.. code-block:: console

   http://github.com/johndoe/opendata.cern.ch

Secondly, clone this repository onto your laptop and set up remotes so
that ``origin`` would point to your repository and ``upstream`` would
point to the canonical location:

.. code-block:: console

   $ cd ~/private/src
   $ git clone git@github.com:johndoe/opendata.cern.ch
   $ cd opendata.cern.ch
   $ git remote add upstream git@github.com:cernopendata/opendata.cern.ch

Optionally, if you are also going to integrate work of others, you may
want to set up `special PR branches
<http://simko.home.cern.ch/simko/github-local-handling-of-pull-requests.html>`_
like this:

.. code-block:: console

   $ vim .git/config
   $ cat .git/config
   [remote "upstream"]
       url = git@github.com:cernopendata/opendata.cern.ch
       fetch = +refs/heads/*:refs/remotes/upstream/*
       fetch = +refs/pull/*/head:refs/remotes/upstream/pr/*

Understanding repository branches
---------------------------------

We use a single official base branch, ``main``, into which all reviewed pull
requests are merged. Deployments to our servers are driven by version tags
(e.g. ``v0.1.0``) cut from ``main``.

The life-cycle of a typical new feature is therefore: (1) development
starts on a personal laptop in a new topical branch stemming from the
``main`` branch; (2) when the feature is ready, the developer issues a
pull request, which is reviewed by the system integrator and merged
into ``main``.

The following sections document the development life cycle in fuller
detail.

Working on topical branches
---------------------------

You are now ready to work on something.  You should always create
separate topical branches for separate issues, starting from the
``main`` branch (for both bug fixes and new developments).

Here is example:

.. code-block:: console

   $ git checkout main
   $ git checkout -b improve-event-display-icons
   $ $EDITOR some_file.py
   $ git commit -a -m 'some improvement'
   $ $EDITOR some_other_file.py
   $ git commit -a -m 'some other improvement'

When everything is ready, you may want to rebase your topical branch
to get rid of unnecessary commits:

.. code-block:: console

   $ git checkout improve-event-display-icons
   $ git rebase main -i # squash commits here

Making pull requests
--------------------

You are now ready to issue a pull request: just push your branch in
your personal repository:

.. code-block:: console

   $ git push origin improve-event-display-icons

and use GitHub's "Pull request" button to make the pull request.

Watch GitHub Actions build status report to see whether your pull request
is OK or whether there are some troubles.

Updating pull requests
----------------------

Consider the integrator had some remarks about your branch and you
have to update your pull request.

Firstly, update to latest upstream "main" branch, in case it may
have changed in the meantime:

.. code-block:: console

   $ git checkout main
   $ git fetch upstream
   $ git merge upstream/main --ff-only

Secondly, make any required changes on your topical branch:

.. code-block:: console

   $ git checkout improve-event-display-icons
   $ $EDITOR some_file.py
   $ git commit -a -m 'amends something'

Thirdly, when done, interactively rebase your topical branch into
nicely organised commits:

.. code-block:: console

   $ git rebase main -i # squash commits here

Finally, re-push your topical branch with a force option in order to
update your pull request:

.. code-block:: console

   $ git push origin improve-event-display-icons -f

Finishing pull requests
-----------------------

If your pull request has been merged upstream, you should update your
local sources:

.. code-block:: console

   $ git checkout main
   $ git fetch upstream
   $ git merge upstream/main --ff-only

You can now delete your topical branch locally:

.. code-block:: console

   $ git branch -d improve-event-display-icons

and remove it from your repository as well:

.. code-block:: console

   $ git push origin main
   $ git push origin :improve-event-display-icons

This would conclude your work on ``improve-event-display-icons``.
