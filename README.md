# Distributed Library

Software for a neighborhood [library of things](https://libraryeconomy.nyc) whose items are held in common
by members and kept in members' homes rather than in a centralized location. Members browse the collection,
ask to borrow something, and arrange the handoff with whoever is holding it. Nothing is stored in one place;
the library is the network.

**Status: pre-1.0 prototype.** It is not actively in use yet, and many bare minimum features still need implementation.

## Requirements

- **Python 3.12**: `pyproject.toml` pins `>=3.12,<3.13`.
- **[uv](https://docs.astral.sh/uv/)** for dependencies and the virtualenv.
- **Docker**, or any other way to run Postgres 16.

## Quickstart

```bash
git clone https://github.com/LibraryEconomy/Distributed-Library.git
cd Distributed-Library

cp .env.example .env          # defaults work as-is; edit only if you need to

uv sync --all-extras          # installs Python 3.12 deps + the dev tools
docker compose up -d          # Postgres 16 on 127.0.0.1:5432
uv run invoke migrate
uv run invoke superuser       # prompts for an email address, then a password
uv run invoke runserver
```

Then open **<http://127.0.0.1:8000/items/inventory/>**.

There is no page at `/` yet. `/items/` is a landing page — a heading, a search box and a link,
but no list of items — and `/items/inventory/` is the catalog; add `?q=chair` to search it.
`/admin/` is the admin site, which the superuser you just created can sign into.

The collection starts empty. For a couple of items, create an `ItemType` and an `Item` in the admin and
reload the catalog. For the whole collection at once, use the **collection review sheet**:

```bash
uv run python manage.py export_collection collection.csv   # the CSV you edit

# open collection.csv in any spreadsheet application and fill it in
uv run python manage.py import_collection collection.csv --dry-run
uv run python manage.py import_collection collection.csv
```

The export writes the columns and the instructions inside them, so edit the sheet it wrote rather than
writing one by hand — the `id` column is how a row finds the item it describes. Nothing is written to the database
unless every row is sound, and `--dry-run` reports what would happen without writing it. Deleting a row from the
sheet deletes nothing: `keep=no` sets an item as `retired` and is how an item leaves the collection.

## Configuration

Settings are read from the environment, and `.env` is loaded if present. A deployment should set the same
names in its own environment instead of a file. See `.env.example` for the full list and its defaults.
Here are the ones that matter most:

| Variable | Notes |
|---|---|
| `DJANGO_SECRET_KEY` | optional in development, **required when `DEBUG=False`** — the app refuses to start otherwise |
| `DEBUG` | defaults to `True`. Set it to `False` explicitly when deploying |
| `ALLOWED_HOSTS` | comma-separated; set it once `DEBUG=False` |
| `TIME_ZONE` | defaults to `America/New_York`. Availability is compared against "today" in this zone, so a library in another city must set it |
| `DISTRIBUTED_LIBRARY_DB_*` | name, user, password, host, port. The defaults match `compose.yaml` |
| `EMAIL_BACKEND` | defaults to the SMTP backend. Set it to `django.core.mail.backends.console.EmailBackend` in development to read mail in the terminal |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` | the relay mail goes through. Defaults: `localhost`, `587`, no credentials, TLS on |
| `DEFAULT_FROM_EMAIL` | defaults to `librarian@libraryeconomy.nyc`. Django's own default, `webmaster@localhost`, gets bounced |
| `SITE_URL` | the base of the links in outgoing mail. Defaults to `http://127.0.0.1:8000`; set the public address before inviting anybody for real |
| `INVITE_VALID_DAYS` | how long an invitation link stays open, in days. Defaults to `14`. It is a number the monthly meeting decides, so it lives in the environment rather than in a view |

## The tasks

Development tasks run through `uv run invoke <task>`. Operational commands like the collection review
above run through `uv run python manage.py`. Those tools are dev extras, installed by the
`uv sync --all-extras` above — `uv run` on its own only keeps the runtime dependencies in sync:

| Task | Does |
|---|---|
| `lint` | `ruff check` plus `ruff format --check`, no files touched |
| `format` | applies ruff formatting and safe fixes |
| `test` | the whole suite. **Needs a running Postgres** — it creates and drops a `test_distributed_library` database |
| `check` | Django system checks |
| `makemigrations` | for all apps. Commit the migration in the same commit as the model change |
| `migrate` | apply migrations |
| `superuser` | `createsuperuser`, interactive |
| `shell` | Django shell |
| `runserver` | the development server |

`ruff format` is authoritative on whitespace and quote style. Hand-adjusted formatting gets reverted the
next time anyone runs `invoke format`.

## Layout

```
distributed_library/   settings, root urls, wsgi/asgi
items/                 Item and ItemType, the catalog views
loans/                 Loan, the request form, the loans manager
users/                 the custom User (and a Librarian proxy), and the invitations that bring members in
compose.yaml           Postgres for local development only; the app runs under runserver
tasks.py               the invoke tasks above
```

## License

CC0 1.0 — see [LICENSE](LICENSE). Public domain as far as that is possible.
