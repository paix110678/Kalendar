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

The adult family inbox is available through `GET /api/messages` and
`POST /api/messages/{id}/acknowledge`. Contents are encrypted at rest and
acknowledgements are per account. Exercise completions, corrections and reward
claims create messages in the same family-database transaction. Existing
events are not backfilled. Reward claims require a UUID `command_id`; older
clients without it receive HTTP 422 and must update.

Each family calendar database keeps a revision counter that SQLite triggers
advance when shared calendar data changes. Authenticated clients can check
`GET /api/sync/version`; the frontend polls this endpoint every five seconds
while visible and reloads shared data when the revision changes. This is a
change signal, not a per-client event queue, so clients that reconnect simply
reload the current family data.

New family members are stored in the signed-in account's family database.
After creation, the frontend reloads the member list and ignores older
responses that arrive later. Account permissions and personal calendar
visibility preferences determine what is shown.
Member settings display the current family name from `GET /api/auth/family`;
this display does not transfer a member to another family.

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

Calendar visibility is stored per login account in the authentication database.
Previously hidden profiles remain hidden by default until the account saves its
own choice. Changing visibility never changes a profile or account, and does
not grant access. Restricted roles can choose only among profiles they can
already access. Legacy account blocks are preserved until an administrator
explicitly releases them.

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

In account details, an adult can also invite an adult account from another
family by email without granting access to calendar entries. For new invitations,
the recipient explicitly agrees that both participating accounts see all
member names in the other family. Older invitations
retain their original scope; a new invitation is required to share additional
names. After accepting, either participating account can
request read access separately for each member under Einstellungen → Mitglieder.
The request sends an email to the linked verified account, or to verified adults
when the member has no account. SMTP must be configured; if sending fails after
the request was saved, the requester can resend it. A member with a linked account
decides for their own calendar; an adult in the source family decides for a
member without an account. Each decision can be revoked. A registered owner
changing or an approver losing access prevents the previous approval from granting access.
Previously hidden profiles in older shares remain protected until a new explicit
calendar approval is given. Family databases and account
membership are not changed. The members tree lists each accessible family
separately. After approval, visibility and color can be configured individually
for the receiving account without changing the source profile. A calendar
restore also revokes mutual name connections where the restored family was
the recipient, as well as its outgoing shares.

The following existing Patchwork sharing flow remains available separately:

Adults can share selected family profiles with a verified adult account
in another family, either read-only or with permission to add, change and
delete ordinary weekly calendar entries. Every active adult account in the
source family must approve, and the recipient must accept after approval.
Adding another active adult suspends access until they approve as well. Either
side can revoke the share. The recipient can hide a share in their calendar
without changing access. The family databases remain separate; sharing does
not transfer account membership or grant access to school, sport, shopping,
recipes or settings. Plan-generated, person-event-type and locked entries
cannot be changed through the share.

Only event categories used in visible entries of shared profiles are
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
authorization on every shared-calendar request. Within a single share-list
request, active profiles for the same source family are read once and reused
for its other shares; failures are not cached, and the next request reads
the family again. Authorization and database locks remain unchanged.

## Database initialization and migration

At startup the backend initializes the default calendar database, the auth
database, and existing family databases. Creating a family initializes its
own calendar database. Each calendar initialization runs its legacy checks,
data migrations and versioned migrations in one SQLite transaction. It uses
`BEGIN IMMEDIATE`, serializing concurrent initializations and potentially
delaying other writers. Auth initialization has its own schema checks and
migrations; there is no transaction spanning auth and calendar databases.

New calendar schema changes use an ordered migration registry and the
`kalendar_schema_migrations` table, rather than interpreting SQLite
`user_version` as a schema version. The first migration adds an index for
notes by family member; the second adds family AI agent settings and the third
adds vocabulary lessons and words; the fourth adds teacher selections and the
fifth adds training attempts, the sixth adds photo references and AI reviews,
the seventh adds confirmed practice-focus scores and events, and the eighth
adds learning levels and completion events. The ninth records corrections. Each
pending migration and its recorded version run
in a single transaction; unknown versions, incompatible metadata or an
unexpected index definition stop initialization before the legacy initializer
changes the database. Existing calendars and old backups without the table
are initialized through the existing legacy checks before the new migration.
New backups include the migration table; startup validation does not rewrite
old backups. The legacy checks and conversions are not individually
versioned, but run in the same transaction as the versioned migrations.

Calendar backups contain their schema and SQLite `user_version`. Restoration
reconstructs a temporary database, initializes and checks it, creates a
recovery backup, then replaces the live calendar database. Startup also
checks existing backup files by reconstructing them in temporary databases;
it no longer rewrites the original backups. Restoration applies initialization
to the temporary database instead, so downloading a backup retains its
original contents and schema. Initialization only updates task-linked event
types and calendar entries when their values differ, avoiding spurious
revision changes. The legacy weather-location table
rebuild runs within a savepoint, preserves its AUTOINCREMENT sequence and
does not reuse or delete an existing intermediate table. If it fails, that
step rolls back without committing or rolling back an enclosing transaction;
calendar initialization rolls back the enclosing transaction if it fails.
The existing migration still
removes the legacy `name`, `weather_service` and `api_key` columns.
Tests cover a legacy backup without the current profile columns, encrypted
notes, recovery backups, repeated
migration and unreadable backup files. Future versioned migrations must
continue to preserve these paths and be tested against older databases and
backup restoration.

Backup creation and uploads write through an exclusively created temporary
file. If replacement fails, an existing target remains available and the
failure is reported. Startup validation does not reuse or delete pre-existing
`.json.migrating` files; failures are reported without changing the original
backups. Tests also cover preserving nonzero `user_version` and
`application_id` values in constructed
legacy backups. The backup code copies these values from the source database
and reapplies them on restore; they are not a reliable schema-version map by
themselves. This does not establish compatibility with every historical
schema. Additional tests use selected plan, profile, assignment and calendar
table definitions from commits `e0119c2` and `e590b93` with synthetic data,
including repeat initialization and backup restoration. They are partial
historical schemas, not copies of actual deployments.

An additional isolated audit ran the complete historical `database.py`
initializers from `e0119c2`, `e590b93`, `332d12d` and `a913fb7`, then the
current initializer twice. Each resulting database passed integrity and
foreign-key checks; JSON backups made from those historical schemas restored
successfully into separate temporary databases. These are code-generated
historical schemas with synthetic profiles, not actual archived databases or
production backups.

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

Certificate photos are previewed in the browser, then resized to at most
1800 pixels on the longest edge and JPEG-compressed at 90% quality before upload.
The backend normalizes the longest edge to 1600 pixels, applies LAB/CLAHE
contrast enhancement, background division and a small erosion, then stores a
lossless PNG before PaddleOCR runs. Recognition
is submitted as a short `202 Accepted` request; the client polls a protected
job-status endpoint while the local model runs. The backend first converts the
photo to text with PaddleOCR and exposes that OCR text for review. Only after
the user explicitly starts the KI step does the backend send the text to the
local Ollama model. A failed KI step keeps the OCR text available so the user
can update the prompt and retry. The extracted fields are returned for review
and are not saved until the user separately saves the report.
Adult sport entries belong to an account. Administrators and adults in the same family
can also view and edit entries of child profiles, even without a child account,
but not those of other adult accounts. A linked child or teen account can
access its own profile. Existing child-account sport data moves to its linked
profile when that profile is opened. Guests cannot use the sport area. Deleting
a child profile removes its sport data; deleting an account removes its
account-owned sport data. Family backups include the encrypted entries.

Certificate OCR runs locally with PaddleOCR and German recognition. It uses
`det_limit_side_len=1920` and low DBNet thresholds for isolated grades and
dashes. If a detected subject line has no grade beside it, the backend crops
the right 16% of the detected column and runs recognition-only OCR
(`det=False, rec=True`). The crop uses background division with a 31×31 blur,
then soft CLAHE 2.0 with 4×4 tiles and no binary threshold. It has a ±3 px
Y-buffer and does not use the eroded detector image. Recognizer results are read from both flat and boxed PaddleOCR formats.
Frame artifacts and dash variants are cleaned before validation; nonempty
unknown text is logged as raw debug output. Empty results are not converted
to a grade. A detected grade is accepted only from the same column, to the
right of the subject, at the same Y-height and with a valid grade value.
Fallback candidates are mixed-case text lines of 3–30 characters
without digits or colons and with at most three words. Text blocks are split
by the detected subject-start gap and emitted left column first, then right
column. Each subject is formatted as `Fach: Note` when a valid grade exists.
The backend Docker image installs PaddleOCR and PaddlePaddle.
Sport and recipe OCR
use Tesseract with the German language data (`deu`); the backend Docker image
installs both. For a non-Docker setup install the matching OCR dependencies and
make `tesseract` available on the backend's PATH. Photos are processed in memory
and are not intentionally saved. The
included frontend proxy disables request and response buffering for school, sport,
and recipe requests; any additional reverse proxy must also be configured not to write
these requests or responses to disk. Sport screenshots from different providers are read as
plain text; simple value suggestions must be explicitly accepted and checked,
and other values can be transferred manually. No provider account is connected
and no medical interpretation is performed.

## Configurable AI agents

Adults can create, edit and delete family-specific AI agents under
Einstellungen → KI. Each agent has a name and a description that is intended
as its system prompt. The descriptions are stored as ordinary text in the
family database and included in calendar backups, so they should not contain
personal or sensitive information. Other families cannot access them.

These settings do not yet connect agents to the homework, nutrition or sport
features and do not send prompts to Ollama. Existing AI behavior remains
unchanged until an agent is explicitly connected to a feature.

## Vocabulary trainer foundation

The vocabulary backend supports family- and child-scoped lessons and manual
word-pair management through `/api/vocabulary`. Adults create lessons,
create or edit words, archive words and choose a configured AI agent for each child and language; the
linked child or teen can read their own data and teacher's name. Deleting the
agent switches its selections to the standard teacher. The chosen teacher
influences solution-photo evaluation, but not exercise generation. Words start in box 1 and are
due on the current calendar date in `Europe/Berlin`. A manual five-word
exercise records self-assessment, history, box transitions and next-day
repeat locks. Edited or archived words are not updated by an older snapshot.
Adults can upload a book photo for a temporary, schema-validated Ollama word
proposal; only explicitly confirmed pairs are stored. Book photos are parsed
in bounded memory (JPEG/PNG, at most 2 MiB) and not permanently stored.
Homework, book scans and solution-photo evaluation share one inference gate.
The evaluation returns a strictly validated proposal which must be reviewed
before completion. After successful evaluation, the reduced solution photo is
encrypted and stored until at most 24 hours after upload; authorized adults
can retrieve it with a short-lived single-use header token. The parent inbox
is not implemented yet.

Completion can include up to two explicitly selected error categories per
`fast` or `falsch` result. Scores and word associations update atomically
with the exercise; correct answers reduce previously associated categories
for unchanged word versions. An active focus stays active until its score
reaches zero. The next exercise prioritizes up to two matching due words,
then fills with other distinct due words. Old exercises are not retroactively
classified. Category names, scores, word IDs and score-change events are
stored unencrypted in the family database and calendar backups; exercise
content and selected categories in the results remain encrypted.

The learning level starts at 5 per profile, language and teacher and is
adjusted within 1–10 using the latest three completed rounds, provided each
has at least one assessable answer. The current level is shown in progress
and passed as guidance for explanations in photo evaluation; it does not
change word selection. Older exercise templates without an unambiguous
teacher identity, including their repetitions, are excluded. Level values,
teacher identifiers and level events are unencrypted in the family database
and backups; individual results remain encrypted.

A completed answer can be corrected once to `korrekt` with a version and
idempotency key. The correction records the original status, categories,
time and account in encrypted data. The affected word's box and the profile's
focus and level for the language are rebuilt atomically in completion order;
the original completion date and repeat lock remain unchanged. The replay
reads the entire language history and can take longer as it grows. Attempt
and position identifiers for corrections are unencrypted metadata. A parent
inbox notification for the correction is not implemented yet.

The photo directory defaults to `vocabulary-photos` beside `KALENDAR_DB_PATH`
(`/data/vocabulary-photos` in Docker), or can be set with
`KALENDAR_VOCAB_PHOTO_DIR`. It contains encrypted files and a separate SQLite
registry. Images are limited to 2 MiB, with 100 MiB per family and 1 GiB
overall for encrypted files, rounded up to 4 KiB per file. Quotas are checked
atomically before storing the result; a full store leaves the exercise open.
Both databases must be on the same filesystem and use SQLite's `delete`
journal mode with full synchronization for atomic commits.
Expired photos are inaccessible immediately and cleaned every minute and on
startup; when the server is off, physical deletion waits until it starts.
Clock rollback causes fail-closed access and photo deletion. Profile deletion
and backup restoration invalidate photo references; cleanup removes the files.
Calendar backups exclude images. Exclude the photo directory from separate
volume and device backups too, and protect the notes encryption key. Ensure
the Pi has synchronized time (NTP or a correctly set RTC) before starting
the backend: an undetected, stale but forward-moving clock can otherwise
violate the 24-hour limit. The directory must be private to the service on
POSIX systems.

Lesson titles, word pairs, exercise snapshots and assessments use the notes encryption
key and are included encrypted in calendar backups. Back up the key separately.
`rotate_notes_copy.py` rotates only notes, not vocabulary or homework data;
do not remove a previous key while any such data or backups still require it.
Removing a child profile also removes its vocabulary data.

## Homework assistance

The **Hausaufgabenhilfe** accepts a JPEG or PNG and the subject, mode and
optional learner hint as multipart form data. The browser resizes the photo to
at most 1600 pixels on its longest edge before upload. The backend checks the
actual image format, an 8 MiB file limit, a 20 megapixel limit and profile
permissions. Photos and recognized solution text are not written to
the application database or logs. A child family profile and the usual profile
permissions are required, but no school report or school encryption key is needed.

The feature uses PaddleOCR with German recognition and streams a German
learning-oriented response from local Ollama. PaddleOCR is loaded once during
backend startup. The existing Tesseract flow for school, sport and recipes is
unchanged. The active mode can explain a task, solve it step by step or
summarize its text. Model answers can be wrong and should be checked.
The practice workflow first streams a newly generated exercise without a photo.
On a separate request it uses OCR on the uploaded solution and sends the
recognized text together with that exercise to Ollama for feedback. Handwriting
may not be recognized correctly; the model's evaluation is not authoritative.
Both requests share the same inference gate. Completed exercises and individual
evaluations (percentage or “not reliably assessable”, weaknesses, tips and
explanation) are encrypted and saved per child profile; they can be reopened,
repeated or deleted with all their evaluations. Adults in the same family and
the linked child or teen account have access. Removing a child profile also
removes its exercises and evaluations. Family database backups include them.
They use the same persistent encryption key and key rotation settings as
personal notes (`NOTES_ENCRYPTION_KEY`, optionally
`NOTES_PREVIOUS_ENCRYPTION_KEY`, or the `.notes_key` file). Back up that key
separately from the database; without it the saved data cannot be read. This
does not require `KALENDAR_SCHOOL_ENCRYPTION_KEY`. A missing or invalid model
evaluation is reported rather than saved as a successful score. Scores are
estimates, not school grades; OCR and the model can both make mistakes.

The backend image installs the CPU packages in `requirements-homework.txt`.
PaddlePaddle 2.6.2 provides a CPython 3.11 Linux ARM64 CPU wheel through the
official Paddle package index. The first enabled startup downloads PaddleOCR
model files into `/data/.paddleocr`; this is part of the persistent
`backend-data` volume. That initial model download needs internet access, but
image contents and prompts are sent only to the local PaddleOCR and Ollama
processes. OCR initialization errors are logged and the rest of the
application remains available; the feature returns 503 until OCR is ready.
Pi memory use, OCR latency and full ARM64 image startup still need validation
on the target Raspberry Pi.

Compose reads the AI settings from the separate [ai.env](../ai.env). It enables
the feature by default and configures the Ollama model, plus
PaddleOCR and OpenMP thread counts. Keep both thread counts aligned and use
1–4 PaddleOCR threads. To preserve custom settings across GitHub deployments,
copy the file outside the runner checkout, edit the copy, and set the repository
Actions variable `KALENDAR_AI_ENV_FILE` to its absolute path on the Pi. For
manual Compose use, set the same environment variable to that path; without it
Compose reads the repository's `ai.env`. The file must exist on the host. After
editing it, recreate the backend with `docker-compose up -d backend` using the
same `KALENDAR_AI_ENV_FILE`; a running container does not reload the file.
Run `docker-compose up -d ollama-model` with the same environment after changing
the model so the new model is downloaded. The regular deployment starts this
initializer automatically.
Existing shell values for the individual AI variables are no longer picked up
by Compose: put them in the selected file instead. Direct, non-Compose backend
execution still uses those environment variables. Generation parameters such
as context size and output limit are fixed in `homework.py`.

Compose starts Ollama as a separate internal CPU service, with no published
port. The `ollama-model` initializer checks for the configured model and
downloads it if absent; model files persist in the `ollama-data` volume. No
host Ollama installation is required. The initial image and model download
require internet access and several gigabytes of free disk space. Deployment
starts the model initializer after the calendar is healthy; the calendar
remains available while the download runs. The deployment reports an error if model
preparation fails or exceeds 30 minutes. Inspect with
`docker-compose logs ollama-model` and retry using
`docker-compose up -d ollama-model`. The backend connects to
`http://ollama:11434` on the Compose network; Compose deliberately overrides
any old `OLLAMA_BASE_URL` in the AI settings file. Do not publish port 11434.
Ollama itself may be listening inside the container, but is not exposed on the
host. Pi memory use and real model initialization still require verification.

The OCR/LLM pipeline permits one active request and one waiting request per
backend process. Further requests receive 503 and can be retried. The default
Uvicorn command uses one worker; adding workers or replicas would require a
shared, process-wide queue to preserve the Raspberry Pi memory limit. The
homework and vocabulary Nginx routes disable buffering and set a 360-second
upstream read timeout. The book-photo importer uses a short `202 Accepted`
response and status polling, so no HTTP request stays open for the AI work.
Other streaming endpoints send SSE status/heartbeat events every 15 seconds;
Cloudflare and any other external reverse proxy must pass those
`text/event-stream` responses without buffering and use an idle timeout longer
than 15 seconds.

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
generating a replacement. Version 1.4.2 removes the repository's previously
tracked `.notes_key` from the Git index; the key remains in Git history. Before
updating an existing checkout to a commit that removes it, securely back up
its key: Git may delete the previously tracked file during the update even
though the filename is now ignored. Keep it for any databases or backups that
still need it. A new checkout without a key will generate a new one and cannot
read existing notes encrypted with the old key.

The Dockerfile copies an explicit list of backend files and does not copy
this key file. The backend `.dockerignore` also excludes `.notes_key` from
the Docker build context, along with `.db` and `.sqlite3` database files and
their SQLite sidecars, including in subdirectories. Docker Compose stores the
default database at `/data/kalender.db` in the persistent `backend-data` volume, so without
`NOTES_ENCRYPTION_KEY` the running container reads or creates
`/data/.notes_key`. Do not assume the tracked repository file is the key used
by a deployed container; verify the active configuration and volume on the
deployment host before rotating it. Track safe removal of the repository key
in [VERBESSERUNGEN.md](../VERBESSERUNGEN.md).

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
configuration passes these variables to the backend container. The deployment
workflow reads them from GitHub Actions secrets; configure them as repository
or organization secrets before a key transition. Unset secrets are passed as
empty values, so the backend continues to use `.notes_key`. Setting host
variables alone has no effect. Before deployment, verify that any existing
`NOTES_ENCRYPTION_KEY` secret matches the key currently in use: a set secret
takes precedence over the key file in the volume. Do not disclose the key
while checking.

Existing data and old backups remain encrypted with the previous key until
explicitly migrated; removing it prematurely makes them unreadable. A backup
can contain notes encrypted with either key. If older backups require more
than one previous key, they need a separate tested recovery procedure: this
configuration supports only one previous key. Rolling back to an older
application image that lacks this support can also make new or old notes
unreadable; plan and test coordinated key, database, and application recovery.
This compatibility mechanism does not itself rotate stored data or authorize
deleting keys still needed by existing databases or backups.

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
