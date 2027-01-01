import contextlib
import os
import re
import sqlite3
import subprocess
import time
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import Error, connection
from django.db.migrations.recorder import MigrationRecorder
from django.utils import timezone

SUFFIX = {"postgresql": ".dump", "sqlite": ".sqlite3"}


def file_name():
    now = timezone.localtime()
    return f"office-{now:%Y%m%d-%H%M%S}{SUFFIX[connection.vendor]}"


def is_ready():
    return bool(MigrationRecorder(connection).applied_migrations())


def sqlite_is_whole(db, file):
    # SQLite itself does not notice when only a part of the last page is missing.
    (size,) = db.execute(
        "SELECT page_count * page_size FROM pragma_page_count(), pragma_page_size()"
    ).fetchone()
    checked = db.execute("PRAGMA integrity_check").fetchone()
    return checked == ("ok",) and size == Path(file).stat().st_size


def run_postgres(*command, database):
    """Runs a PostgreSQL program. The password is not visible in the process list."""
    db = connection.settings_dict
    env = os.environ | {
        "PGHOST": db["HOST"],
        "PGPORT": str(db["PORT"]),
        "PGUSER": db["USER"],
        "PGPASSWORD": db["PASSWORD"],
        "PGDATABASE": database,
    }
    try:
        return subprocess.run(command, env=env, capture_output=True, text=True)
    except FileNotFoundError:
        raise CommandError(
            f"{command[0]} was not found. Install the PostgreSQL client programs."
        ) from None


def too_new(program):
    """What to do when a PostgreSQL program is newer than the server, or "".

    A newer pg_dump writes settings into the file that an older server refuses.
    """
    said = run_postgres(program, "--version", database="").stdout
    found, server = re.search(r"\) (\d+)", said), connection.pg_version // 10000
    if not found or int(found[1]) <= server:
        return ""
    return (
        f"{program} is version {found[1]}, but the PostgreSQL server is version {server}. "
        f"Install the client programs of version {server}, then make a new backup."
    )


class Command(BaseCommand):
    help = "Saves the whole database as one dated file, and removes the oldest ones."

    def add_arguments(self, parser):
        parser.add_argument("folder", type=Path)
        parser.add_argument(
            "--keep", type=int, default=30, help="how many backups to keep (30)"
        )

    def handle(self, folder, keep, **options):
        if keep < 1:
            raise CommandError("--keep must be 1 or more.")
        folder = Path(folder)
        try:
            file = self.save(folder)
        except (OSError, Error, sqlite3.Error) as error:
            raise CommandError(f"No backup was made: {error}") from error
        self.stdout.write(f"Saved {file} ({file.stat().st_size:,} bytes)")
        # Such a file is better than none, so this does not stop the backup.
        if connection.vendor == "postgresql" and (problem := too_new("pg_dump")):
            self.stderr.write(f"It cannot be restored on this server yet: {problem}")
        try:
            self.tidy(folder, keep)
        except OSError as error:
            raise CommandError(
                f"The backup was saved, but an old one could not be removed: {error}"
            ) from error

    def save(self, folder):
        if not is_ready():
            raise CommandError(
                "No backup was made: this database has no office data. "
                "Check the APP_DB settings."
            )
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        file = folder / file_name()
        partial = folder / f".{file.name}.partial"
        try:
            # Only the owner can read it, from the first moment.
            os.close(os.open(partial, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            raise CommandError("Another backup is running now.") from None
        try:
            if file.exists():
                raise CommandError(f"{file} already exists.")
            self.write(partial)
            self.verify(partial)
            with open(partial, "rb+") as saved:
                os.fsync(saved.fileno())
            partial.rename(file)
        finally:
            partial.unlink(missing_ok=True)
        if os.name == "posix":  # so that the new name survives a power cut
            handle = os.open(folder, os.O_RDONLY)
            try:
                os.fsync(handle)
            finally:
                os.close(handle)
        return file

    def write(self, partial):
        if connection.vendor == "sqlite":
            with contextlib.closing(sqlite3.connect(partial)) as copy:
                connection.ensure_connection()
                connection.connection.backup(copy)
                # Nobody may be signed in with what a backup holds. VACUUM also
                # overwrites what was deleted.
                copy.execute("DELETE FROM django_session")
                copy.commit()
                copy.execute("VACUUM")
            return
        done = run_postgres(
            "pg_dump",
            "--format=custom",
            "--no-owner",
            "--no-privileges",
            "--no-password",
            "--exclude-table-data=public.django_session",  # nobody's open sign-in
            f"--file={partial}",
            database=connection.settings_dict["NAME"],
        )
        if done.returncode:
            raise CommandError(f"No backup was made. {done.stderr.strip()}")

    def verify(self, partial):
        """Reads the whole new file back. restore_check does the full test."""
        if connection.vendor == "sqlite":
            with contextlib.closing(sqlite3.connect(partial)) as copy:
                good = sqlite_is_whole(copy, partial)
        else:
            # The list alone does not notice missing rows, and reading alone accepts a
            # file without any tables.
            tables = run_postgres("pg_restore", "--list", str(partial), database="")
            whole = run_postgres(
                "pg_restore", f"--file={os.devnull}", str(partial), database=""
            )
            good = (
                not (tables.returncode or whole.returncode)
                and "TABLE DATA public offices_user " in tables.stdout
            )
        if not good:
            raise CommandError("No backup was made: the new file could not be read.")

    def tidy(self, folder, keep):
        name = re.compile(r"office-\d{8}-\d{6}" + re.escape(SUFFIX[connection.vendor]))
        saved = sorted(p for p in folder.iterdir() if name.fullmatch(p.name))
        for old in saved[:-keep]:
            old.unlink()
        # A backup that was killed can leave its unfinished file.
        for partial in folder.glob(".office-*.partial*"):
            if partial.stat().st_mtime < time.time() - 86400:
                partial.unlink()
