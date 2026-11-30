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
