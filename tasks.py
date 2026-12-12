"""Development tasks, run with `uv run invoke <task>`.

uv run invoke lint          # check formatting + lint, no changes
uv run invoke format        # fix formatting + lint autofixables
uv run invoke test          # pytest (tests that touch the DB need postgres running)
uv run invoke check         # django system checks
uv run invoke check-migrations  # the migrations match the models?
uv run invoke makemigrations
uv run invoke migrate
uv run invoke superuser
uv run invoke shell
uv run invoke runserver
"""

from invoke import task

# Anything the site needs at runtime is a dependency; anything that is a tool is a dev extra.
# `uv run` syncs the runtime dependencies only, so the extras have to arrive from
# `uv sync --all-extras` before any task below can run.


@task
def lint(context):
    """Verify formatting and lint rules without modifying any files."""
    context.run("ruff check .", echo=True)
    context.run("ruff format --check .", echo=True)


@task
def format(context):
    """Apply ruff formatting and any safe import/lint fixes."""
    context.run("ruff check --fix .", echo=True)
    context.run("ruff format .", echo=True)


@task
def test(context):
    """Run the whole test suite.

    For a targeted run, skip invoke and go straight to pytest:

        uv run pytest items/tests/test_models.py -k availability
    """
    context.run("pytest", echo=True)


@task
def check(context):
    """Run Django's system checks (catches things pytest won't)."""
    context.run("python manage.py check", echo=True)


@task
def check_migrations(context):
    """Report whether the migrations match the models without writing any, exit 1 if they don't.

    The gate a model change has to pass. `makemigrations` is the thing that closes it.
    """
    context.run("python manage.py makemigrations --check --dry-run", echo=True)


@task
def makemigrations(context):
    """Create migrations for all apps. Commit the files alongside the model change.

    For a single app label, go straight to Django:

        uv run python manage.py makemigrations items
    """
    context.run("python manage.py makemigrations", echo=True)


@task
def migrate(context):
    """Apply migrations to the development database."""
    context.run("python manage.py migrate", echo=True)


@task
def superuser(context):
    """Create a sign-in that can reach the admin, by email address."""
    context.run("python manage.py createsuperuser", echo=True, pty=True)


@task
def shell(context):
    """A Django shell against the development database."""
    context.run("python manage.py shell", echo=True, pty=True)


@task
def runserver(context):
    """Run the development server."""
    context.run("python manage.py runserver", echo=True, pty=True)
