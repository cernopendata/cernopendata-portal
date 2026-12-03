Changes
=======

Version 1.4.1 (released 2026-12-03)
----------------------------
- fix(migration): remove unnecessary query

Version 1.4.0 (released 2026-12-02)
----------------------------
- build(python): Moving to python3.14
- build(greenlet, pytest, xrootd): upgrade version
- build(local): add local cold storage setup for testing
- feat(alembic): set up database migrations
- feat(releases): add button for deleting entries from a release
- fix(mappings): map file_indices in the record index
- fix(releases): omit undefined recid in edit record modal title
- fix(fixtures): Create a new fields for file_indices, instead of using the files,
    keep cold storage tags when updating records
- fix(releases): improve validation error messages, revalidate the release after automatic fixes,
    ensure directory expansion causes no errors
- fix(oai-pmh): ensure valid identifier element is included
- fix(cold): check files before creating a request, handle failures to connect to FTS and storage,
    ensure requests are not completed if files are not transferred,
    ensure no duplicate transfer requests, improve transfer completion email body
- fix(ui): improve record filter in the transfer requests table, add loading spinner to files and indexes section
- perf(cold): improve resiliency of cold storage pipeline
- perf(migration): optimise cold transfer status fix
- refactor(cold): remove unused FileObjectCold class

Version 1.3.0 (released 2026-10-13)
----------------------------
- feat(curation): add new experiment OPAL and MCNet
- feat(cold): improve verbosity options for cold storage commands
- fix(cold): ensure staging requests are allowed; fix information displayed and the sorting in the transfer requests table
- fix(releases): ensure editor does not add empty fields
- fix(oai-pmh): ensure next results can be viewed without causing errors
- fix(news): add CORS headers to news endpoint
- build(nginx): upgrade to nginx version 1.30 and use a redirect to eospublic, instead of reading from the fuse mount point
- build: update xrootd version
- docs: update contribution guidelines and add an AI policy

Version 1.2.1 (released 2026-08-11)
----------------------------
- fix(mappings): map methodology.steps.note as an object
- fix(datacite): fall back to the collaboration when authors is empty
- fix(releases): strip the derived fields from records on import and export
- fix(fixtures): keep the record files when updating with skip_files
- fix(releases): stop long release names overflowing the releases table

Version 1.2.0 (released 2026-08-10)
----------------------------
- feat(releases): redesign the releases page; update release details view, including displaying validation feedback; redesign the form editor and add it for documents
- feat(releases): allow retrying registering dois on published releases
- perf(releases): move rolling back a release into a celery task
- fix(releases): ensure file checksums have a prefix
- refactor(releases): improve display of error messages
- fix(theme): center footer content and pin it to the bottom
- fix(cold): send transfer notifications individually
- fix(schema): fix the links object inside a note
- fix(facets): increase the number of entries for the file type to 100
- fix(template): render methodology steps correctly

Version 1.1.0 (released 2026-07-02)
----------------------------
- feat(datacite): Add more fields to the datacite exporter: keywords, usage, methodology and language
- fix(releases): ensure export json feature works for creating release
- fix(schema): add filename
- fix(releases): include release metadata in download and creation
- fix(releases): staging and publishing a release into a celery task
- build: update xrootd and rabbitmq version
- fix(releases): ensure recid can be edited via the edit record modal
- fix(releases): Add margin to the button. Add information messages to the validation.
- fix(record): Print all the date_created of a record
- feat(releases): ensure backwards compability for new format of recids
- feat(releases): add DOI validation

Version 1.0.2 (releaesd 2026-06-22)
----------------------------
- fix(oidc): Get the name of the OIDC from an environmental variable

Version 1.0.1 (released 2026-06-22)
----------------------------
- fix(ui): Remove the column of error of the releases. Add icons to distinguish between draft/staged/published. Adding margins to elements.
- fix(releases): add validator to ensure files are provided
- fix(releases): ensure json export works for records in a release

Version 1.0.0 (released 2026-06-18)
----------------------------
- feature: interface for curators to upload release metadata
- schema: add linter for javascript and json

Version 0.14.0 (released 2026-04-14)
----------------------------
- ui: more improvements to accessibility
- mappings: add new property to the stripping
- dependencies: lock dependencies on passlib
- files: create daily celery task to process latest eos dump
- dependencies: upgrade xrootd
- schema: ensuring that the records do not add any additional properties
- fix: improve lighthouse scoring

Version 0.13.0 (released 2026-01-22)
----------------------------
- ui: improve accessibility
- fix: oai2d interface ensure that the author field has name before using it

Version 0.12.0 (released 2026-01-19)
----------------------------
- fix: ensure invalid emails or empty strings are not added as subscribers
- test: improve tests for cold storage
- fix: checking if the field distribution exists before using it

Version 0.11.0 (released 2025-12-17)
----------------------------
- build(docker): upgrade XRootD to 5.9.1
- ci(codecov): fix Codecov and update GitHub Actions to latest versions
- build(docker): change local development server to port 8000
- ci(pytest): fix code coverage reporting
- ci(codecov): configure a threshold for code coverage reporting

Version 0.10.2 (released 2025-11-26)
----------------------------
- bug: add casting to string to fix mismatching types in a query

Version 0.10.1 (released 2025-11-24)
----------------------------
- bug: fix counting failed transfers

Version 0.10.0 (released 2025-11-20)
----------------------------
- fix: use always http protocol instead of xrootd for transfers
- fix: remove warnings from the startup
- fix: Add missing file to the record stage templates
- fix(oai-pmh): openaire uses dc description instead of datacite description
- fix: change message of datasets with a single file or event
- fix: improve querying transfer requests to prevent running out of memory
- fix: Change the templates to allow case insensitive searches
- ui: improvements to displaying dates
- cold: add information about failed transfers to the transfer requests table
- fix: update datacite to schema43

Version 0.9.1 (released 2025-10-28)
----------------------------
- dependency: update xrootd version

Version 0.9.0 (released 2025-10-28)
----------------------------
- fix: ensure latex is displayed properly in search results
- ui: display dates on record detail page
- docker: bind the port to the localhost
- fix: ensure sorting works properly for transfer requests table
- Search: Return empty set instead of dict when type keyword is unknown

Version 0.8.0 (released 2025-10-08)
----------------------------
- fixtures: Add news describing the cold storage
- kpi: Collect statistics on record staging requests
- cold: improve display of transfer requests
- cold: Ensure that requests without any transfers do not get stuck.
- bug: Fix the aggregation of file downloads (#172)

Version 0.7.0 (released 2025-10-01)
---------------------------
- cold: improve the statistics of the transfer requests

Version 0.6.0 (released 2025-09-29)
---------------------------
- cold: Add possibility to request only one dataset
- cold: keep the status of the record in REQUESTED until all files have been staged
- fix: Records without files are marked as online
- build: update dependencies to ensure building succeeds locally
- mail: added missing configuration and created test for sending email
- build: remove deprecated pytest-runner and update test setup
- oai2d: Change the percolator for DELPHI
- fixtures: add mode to delete entries
- fix: added backward compatibility for the year facet
- fix: ensure subscribing to a transfer works without errors

Version 0.5.0 (released 2025-08-18)
---------------------------
- Specifying the maximum number of transfers from the CLI
- UI: Created a new year facet (#171)
- fix: commit changes in clear-hot after all steps are completed (#191)
- ui: improve hover over links containing LaTeX formatting
- fixtures: prettify output messages
- XrootD: Automatically read version from environment/container
- test: added tests for cold storage
- fix: ignore subagg if agg is not in the request arguments
- XrootD: Bumped version from 5.8.3 to 5.8.4
- search: create parameter for search query to not return files and file indices

Version 0.4.8 (released 2025-07-10)
---------------------------
- ui: fix facet of number of events, fix templates to display the title 'Files and Indices' if there are files or indices
- cold: New option '-v' to verify files in opendata cold list
- sitemap: Split the sitemap into chunks of 500 entries
- fix: fixing false positive in cold_storage if the file exists.
- dependencies: Updating gevent dependency

Version 0.4.6 (released 2025-06-23)
---------------------------
- ui: fix link to index files and files bigger than the download warning threshold
- cold: staging and archiving requests that do not require transfers do not count for the threshold limit

Version 0.4.3 (released 2025-06-05)
----------------------------
- cold: Reduce the number of options for index files with only online files
Version 0.4.2 (released 2025-06-03)

----------------------------
- cold: Records without any files or file indices will be marked as Online

Version 0.4.1 (released 2025-05-26)
----------------------------
- Bug in the celery task for the requests

Version 0.4.0 (released 2025-05-26)
----------------------------
- First version with Cold Storage Support
- UI to request staging from tape
- New celery tasks to check for requests and the status of transfers

Version 0.3.0 (released 2025-03-31)
----------------------------
- dependencies: Moved to Flask 3
- openaire: Setting up oai2d server
- cold_data: Store multiple uri for a single file
- facets: Changing the availability toggle by a multiple option

Version 0.2.11 (released 2025-02-19)
----------------------------
- ui: fixed bug in selecting the file to download from file indices
- Requests: Add header for user/bot detection
- build(docker): remove obsoleted compose version attribute
- Authors: Updated list
- xrootd: Increase version number

Version 0.2.10 (released 2025-01-29)
----------------------------
- stats: collect stats on record views and file downloads.
- API: Added an endpoint to get the latest news articles as an RSS document
- Style: improved url highlighting
- View: Return the experiment of a record page as a custom HTTP header alongside the rendered template.

Version 0.2.9 (released 2025-01-10)
----------------------------
- template: Remove anniversary banner


Version 0.2.8 (released 2024-12-20)
----------------------------

- content: doc for the 10 year anniversary
- bug fixes: fix to download big files and keeping the original name of files within an index

Version 0.2.7 (released 2024-12-10)
----------------------------

- files: add support to keep file indices in the database
- templates: add banner for the 10th year anniversary
- experiments: add TOTEM and DELPHI. Add configuration variable to exclude experiments from templates


Version 0.1.5 (released 2024-07-09)
----------------------------

- templates: display notes for author records

Version 0.1.4 (released 2024-07-08)
----------------------------

- templates: Add DELPHI to the 'focus on' section


Version 0.1.0 (released 2024-06-26)
----------------------------

- upgrade minimum version of invenio-mail to v2.1.1
- tests: add checks to ensure npm modules are installed
