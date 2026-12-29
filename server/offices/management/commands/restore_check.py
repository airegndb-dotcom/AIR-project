import contextlib
import secrets
import shutil
import sqlite3
import tempfile
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.migrations.loader import MigrationLoader

from .backup import run_postgres, sqlite_is_whole, too_new

STARTS_WITH = {"postgresql": b"PGDMP", "sqlite": b"SQLite format 3\0"}


def new_name():
    return f"ops_restore_check_{secrets.token_hex(8)}"


def known_migrations():
    return set(MigrationLoader(None).disk_migrations)


@contextlib.contextmanager
def restored_sqlite(file):
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "check.sqlite3"
        shutil.copyfile(file, copy)
        with contextlib.closing(sqlite3.connect(copy)) as db:
            if not sqlite_is_whole(db, copy):
                raise CommandError("The backup is damaged.")
            yield db


@contextlib.contextmanager
def restored_postgres(file):
    import psycopg

    if problem := too_new("pg_restore"):
        raise CommandError(problem)
    live, name = connection.settings_dict, new_name()

    def connect(database):
        return psycopg.connect(
            host=live["HOST"],
            port=live["PORT"],
            user=live["USER"],
            password=live["PASSWORD"],
            dbname=database,
            autocommit=True,
            client_encoding="UTF8",
        )

    with connect("postgres") as server:
        # This fails if the name exists, so only our own database is ever removed.
        server.execute(
            f'CREATE DATABASE "{name}" TEMPLATE template0'
            " ENCODING 'UTF8' LOCALE 'C'"  # Tamil text needs UTF8 on every server
        )
        try:
            done = run_postgres(
                "pg_restore",
                "--exit-on-error",
                "--no-owner",
                "--no-privileges",
                "--no-password",
                f"--dbname={name}",
                str(file),
                database=name,
            )
            if done.returncode:
                # The program's own message can quote a row, so it is not shown.
                raise CommandError("The backup is damaged: pg_restore stopped.")
            with connect(name) as db:
                yield db
        finally:
            server.execute(f'DROP DATABASE "{name}" WITH (FORCE)')


class Command(BaseCommand):
    help = "Restores a backup into a new temporary database, checks it, removes it."

    def add_arguments(self, parser):
        parser.add_argument("file", type=Path)

    def handle(self, file, **options):
        vendor = connection.vendor
        try:
            with open(file, "rb") as start:
                known = start.read(16).startswith(STARTS_WITH[vendor])
        except OSError as error:
            raise CommandError(f"The file could not be opened: {error}") from error
        if not known:
            raise CommandError(f"This is not a {connection.display_name} backup.")
        restored = restored_sqlite if vendor == "sqlite" else restored_postgres
        try:
            with restored(file) as db:
                self.verify(db)
        except connection.Database.Error as error:
            raise CommandError(f"The check failed: {error}") from error
        self.stdout.write(self.style.SUCCESS("This backup can be restored."))

    def verify(self, db):
        tables = [
            name
            for (name,) in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
                " AND name NOT LIKE 'sqlite_%' ORDER BY name"
                if connection.vendor == "sqlite"
                else "SELECT tablename FROM pg_tables"
                " WHERE schemaname = 'public' ORDER BY tablename"
            )
        ]
        if "django_migrations" not in tables:
            raise CommandError("This is not a backup of the office server.")
        done = set(db.execute("SELECT app, name FROM django_migrations").fetchall())
        known = known_migrations()
        if done - known:
            raise CommandError(
                "The backup was made by a newer version of the program. Missing here: "
                + self.names(done - known)
            )
        rows = {}
        for table in tables:
            (rows[table],) = db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()
            self.stdout.write(f"{table:40} {rows[table]:>9}")
        if not rows.get("offices_user"):
            raise CommandError("The backup has no logins, so it is not complete.")
        if known - done:
            self.stdout.write(
                "Older than this program. After a real restore, run migrate for: "
                + self.names(known - done)
            )

    def names(self, migrations):
        return ", ".join(sorted(f"{app} {name}" for app, name in migrations))
