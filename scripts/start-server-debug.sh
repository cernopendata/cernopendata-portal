#!/bin/bash
echo "Ready to start the web server in debug mode"
cd /code

if [ "$1"  == "worker" ]; then
  echo "Starting the celery worker"
  celery -A cernopendata.celery worker --beat --loglevel=INFO --concurrency=1
elif [ "$1" == "assets" ]; then
  echo "Starting the webpack watcher"
  # The sources of the bundles are copied into the webpack project when the
  # image is built, where DEBUG is not set. With DEBUG, invenio-assets collects
  # them with the link storage instead, so that webpack reads them straight
  # from /code and a change of the sources needs no new collection. That
  # storage never replaces a file that exists by a link, so the collected
  # directories are removed first; `node_modules` is kept, so nothing is
  # installed again.
  assets_dir="${INVENIO_INSTANCE_PATH:?}/assets"
  rm -rf "$assets_dir/js" "$assets_dir/less" "$assets_dir/scss"
  cernopendata webpack create
  # WATCHPACK_POLLING is set by the compose file: webpack watches the file
  # events of inotify, which never arrive for a change made on the host, just
  # like the reloader of the web server.
  cernopendata webpack run start
else
  echo "Starting the web server"
  export INVENIO_CERN_SYNC_KEYCLOAK_BASE_URL=https://auth.cern.ch/
  # Not `cernopendata run --reload`: that one reloads on the file events of
  # inotify, which never arrive for a change made on the host, so the sources
  # have to be watched by their modification times instead. The script says
  # why, and excludes the virtualenv and the standard library from the watch.
  python /code/scripts/run-dev-server.py
fi
echo "THE WEB SERVICE DIED!!! Let's sleep for a bit to give some time to debug"
sleep 600
