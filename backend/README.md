# Backend administration

## Platform statistics

The platform statistics page is available only to accounts with
`accounts.is_platform_admin = 1` in the authentication database. The backend
adds this column automatically when it starts; existing accounts default to
`0`.

To grant platform-admin access to an existing account, run this statement
against the authentication database:

```sql
UPDATE accounts
SET is_platform_admin = 1
WHERE email = 'admin@example.com';
```

In the Docker Compose setup, the database is `/data/auth.sqlite3` inside the
backend container and is persisted in the `backend-data` volume. After changing
the role, reload the application so the account's permissions are refreshed.

The statistics contain aggregate counts for calendars, login accounts, family
profiles, time blocks, and tasks; they do not return account or calendar
contents.

## Family data synchronization

Each family calendar database keeps a revision counter that SQLite triggers
advance when shared calendar data changes. Authenticated clients can check
`GET /api/sync/version`; the frontend polls this endpoint every five seconds
while visible and reloads shared data when the revision changes. This is a
change signal, not a per-client event queue, so clients that reconnect simply
reload the current family data.

The frontend signals login and logout to other tabs of the same origin using
`localStorage`, without storing account data or credentials in the signal.
The other tabs clear private pages, cancel account-bound API requests and
recheck the session. If browser storage is unavailable, the application
displays a warning.

For account-bound requests, the current frontend also sends
`X-Expected-Account`. If it does not match the authenticated session, the
backend rejects the request before reading or writing family data and the
frontend rechecks its session. This header is a consistency check, not an
authentication credential; it is optional for older and external API clients.
Cancelling an already sent request does not undo a change already processed
by the server.

The default visibility of family profiles in the calendar is stored per login
account in the authentication database. Changing it does not activate or
deactivate a profile or account. It is an appearance preference, not an access
restriction.

Error reports are stored in the central `auth.sqlite3` database so reports
about the application are not tied to an individual family's calendar. On
startup, reports from older family databases are moved into the central
database.

Platform admins can remove another login account from the statistics page.
This also removes its linked family profile and personal time blocks, plan
assignment, event types, and task participation. Tasks assigned only to the
deleted profile are removed; shared tasks, plans, categories, and other
profiles remain. The signed-in platform-admin account and the last platform
admin cannot be removed this way.

## Patchwork calendar sharing

Adults can share selected active family profiles with a verified adult account
in another family, either read-only or with permission to add, change and
delete ordinary weekly calendar entries. Every active adult account in the
source family must approve, and the recipient must accept after approval.
Adding another active adult suspends access until they approve as well. Either
side can revoke the share. The recipient can hide a share in their calendar
without changing access. The family databases remain separate; sharing does
not transfer account membership or grant access to school, sport, shopping,
recipes or settings. Plan-generated, person-event-type and locked entries
cannot be changed through the share.

Only event categories used in visible entries of shared active profiles are
available to the recipient. If none are available, the source family must first
create such an entry before the recipient can add one. Restoring a family's
calendar backup revokes its outgoing shares because restored profile IDs can
refer to different people. Shares and approvals are stored in the central auth
database, which is not part of a calendar-only backup.

If the invited adult has no account yet, an email invites them to register a
separate family. The invitation expires after seven days and can be revoked;
after the recipient verifies their email and signs in, it becomes a share
request, subject to the same approvals and acceptance. Existing verified
adult accounts receive the request in the application. New adult or guest accounts
cannot be created via the older same-family invitation flow, including old
unaccepted adult or guest invitations. Child and teen accounts can still be
invited into their own family through that separate flow.
The application does not model parent-child relationships, so consent from
all active adult accounts in the source family is required rather than
inferring individual guardianship. Existing within-family permissions are
unchanged.

While the tab is visible, the client refreshes the share list every ten
seconds and requests each approved, accepted incoming calendar separately.
When the tab is hidden, polling stops, in-flight requests are cancelled, and
the shared calendars are cleared. On returning to the tab, the client checks
the share list immediately and reloads the calendars. A failed calendar is
removed from the display and reported without hiding other calendars. If the
share list itself cannot be verified, all shared calendars are cleared.
Changes and revocations become visible after the next successful refresh;
network delays or errors can extend this interval. The backend checks
authorization on every shared-calendar request.

## Database initialization and migration

At startup the backend initializes the default calendar database, the auth
database, and existing family databases. Creating a family initializes its
own calendar database. Calendar initialization includes idempotent schema
checks and data migrations, but currently has multiple commits and is not one
atomic migration. Auth initialization has its own schema checks and migrations.

Calendar backups contain their schema and SQLite `user_version`. Restoration
reconstructs a temporary database, initializes and checks it, creates a
recovery backup, then replaces the live calendar database. Startup also
migrates existing backup files through temporary databases and may replace
those files. Initialization only updates task-linked event types and calendar
entries when their values differ, avoiding spurious revision changes and
rewrites of otherwise unchanged backups. Tests cover a legacy backup without
the current profile columns, encrypted notes, recovery backups, repeated
migration and unreadable backup files. Introducing versioned migrations
requires preserving these paths and testing additional older databases and
backup restoration first.

Backup migration writes an updated backup through an exclusively created
temporary file before replacing the original. It does not reuse or delete
pre-existing `.json.migrating` files. If replacement fails, the original
backup remains available and the failure is reported. Tests also cover
preserving nonzero `user_version` and `application_id` values in constructed
legacy backups; this does not establish compatibility with every historical
schema. Additional tests use selected plan, profile, assignment and calendar
table definitions from commits `e0119c2` and `e590b93` with synthetic data,
including repeat initialization and backup restoration. They are partial
historical schemas, not copies of actual deployments.

If restoring the previous calendar database fails after a replacement error,
the backend retains its temporary `.database-*.sqlite3` recovery snapshot
and logs its path at critical level. Stop writes and preserve both the live
database and that snapshot before investigating; the auth database and
calendar database may need coordinated recovery. Do not delete the snapshot
until the recovery has been verified.

## Running tests

Install the development dependencies and run the backend test suite from this
directory:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

## Recipes and shopping

Recipes are stored in the family database and visible to all authenticated
accounts in that family, like the shopping list. Selected recipe ingredients
are added as new, unchecked shopping-list entries; they are not merged with
existing entries. The selection is checked against the current recipe before
being added in one transaction. Recipe photos use the local OCR described
below; recognized text and ingredient suggestions must be reviewed and
explicitly transferred to the recipe.

Shopping-list marks are saved immediately and can be reversed. Saving the list
removes only the selected entries that are still marked on the server; entries
restored in the meantime remain in the list.

## School reports and sport data

School reports, sport entries and their goals are encrypted before they are stored. Set
`KALENDAR_SCHOOL_ENCRYPTION_KEY` to a persistent Fernet key in the backend
environment before using this feature. Generate one once with
`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
and store it securely outside the repository. Docker Compose passes this
environment variable to the backend. For the GitHub Actions deployment, set the
same persistent key as the repository secret `KALENDAR_SCHOOL_ENCRYPTION_KEY`
before deploying; without it school and sport data cannot be accessed or saved.

Keep a separate secure backup of the key: database backups contain encrypted
data but not the key. Losing or changing the key makes existing reports
unreadable; restoring a backup on another installation requires the same key.
Server operators who can access the key and database can decrypt the data.
The API limits access to family administrators/adults and the child or teen
account linked to the report's child profile; guests cannot access it.
Adult sport entries belong to an account. Administrators and adults in the same family
can also view and edit entries of child profiles, even without a child account,
but not those of other adult accounts. A linked child or teen account can
access its own profile. Existing child-account sport data moves to its linked
profile when that profile is opened. Guests cannot use the sport area. Deleting
a child profile removes its sport data; deleting an account removes its
account-owned sport data. Family backups include the encrypted entries.

OCR runs locally with Tesseract and the German language data (`deu`). The
backend Docker image installs both. For a non-Docker setup install Tesseract
with German language data and make `tesseract` available on the backend's
PATH. Photos are processed in memory and are not intentionally saved. The
included frontend proxy disables request and response buffering for school, sport,
and recipe requests; any additional reverse proxy must also be configured not to write
these requests or responses to disk. Sport screenshots from different providers are read as
plain text; simple value suggestions must be explicitly accepted and checked,
and other values can be transferred manually. No provider account is connected
and no medical interpretation is performed.

## Personal notes

Notes belong to the family profile linked to the signed-in account; other
accounts cannot read, change or delete them. The title and content are stored
encrypted. The backend uses `NOTES_ENCRYPTION_KEY` if set; otherwise it reads
or creates `.notes_key` next to the default calendar database. All family
databases use that same key.

Back up this key securely outside the calendar database: a calendar backup
does not include it. Do not remove, replace or regenerate an existing key
without first decrypting and re-encrypting the notes and verifying a restore.
An invalid or unreadable key now stops initialization instead of silently
generating a replacement. A key file is currently tracked in the repository;
ignoring the filename does not untrack it or remove it from Git history.
Its safe rotation and removal are tracked in [VERBESSERUNGEN.md](../VERBESSERUNGEN.md).

For a staged key transition, this version can read one previous key via
`NOTES_PREVIOUS_ENCRYPTION_KEY` while writing new and edited notes with
`NOTES_ENCRYPTION_KEY`. The previous key requires an explicit primary key;
invalid keys stop startup. Reads alone do not re-encrypt old notes.

Deploy this compatible version first without changing the existing key.
Before activating a transition, securely back up and test restoration of all
family databases, historical backups, and the keys they require. Verify the
old key against those copies and retain it securely; database backups do not
contain keys. Then configure both environment variables together and restart
all backend instances in a controlled maintenance window. Never place keys in
the repository, command-line arguments, logs, or issue reports. This Compose
configuration and its deployment workflow do not pass these variables: an
operator must explicitly provide them to the backend container through a
secure deployment configuration. Setting host variables alone has no effect.

Existing data and old backups remain encrypted with the previous key until
explicitly migrated; removing it prematurely makes them unreadable. A backup
can contain notes encrypted with either key. If older backups require more
than one previous key, they need a separate tested recovery procedure: this
configuration supports only one previous key. Rolling back to an older
application image that lacks this support can also make new or old notes
unreadable; plan and test coordinated key, database, and application recovery.
This compatibility mechanism does not itself rotate stored data or authorize
removing the tracked key.

`rotate_notes_copy.py` prepares a separate SQLite or JSON backup copy whose notes
use the new key. Run it from the backend source directory in an isolated environment with
the backend dependencies installed; it is not included in the container image.
Use only a consistent, offline **copy** of one family database, with all
writers stopped and the old and new key files stored securely:

```text
python rotate_notes_copy.py SOURCE.sqlite3 CONVERTED.sqlite3 --old-key-file OLD.key --new-key-file NEW.key
python rotate_notes_copy.py SOURCE.json CONVERTED.json --format backup --old-key-file OLD.key --new-key-file NEW.key
```

The destination must not exist; for SQLite copies its sidecar files must not
exist either. Its directory must be private and not concurrently accessed by
other processes. The tool opens the source read-only, supports notes encrypted
with either supplied key, and rejects unreadable notes and identical keys.
The SQLite mode also rejects unsupported notes-table triggers, checks SQLite
integrity and compacts the result. JSON mode validates the backup format but
does not perform a full restore or SQLite integrity check. An older JSON backup
without a notes table is copied without any notes to convert. A database or
backup with no notes cannot establish whether the old key is correct.

The tool removes incomplete output on handled failure. A sudden process or
system failure can still leave an incomplete output; treat it as untrusted
until successful completion and independent verification. `VACUUM` and SQLite
secure deletion do not guarantee erasure from filesystem snapshots, storage
media, journals or older copies.

The tool does not update live databases, auth/profile links, existing backups,
keys or configuration. Its output is a point-in-time copy: activating it
without coordinating all writes can lose newer changes. For each family and
every retained backup, maintain verified recovery copies and required keys;
test the converted copy and an actual restore in an isolated environment before
planning any production replacement. The existence of a converted copy is
not proof that all old ciphertext or keys can be retired.
