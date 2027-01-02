"""Backups, the health address, the server log and the proxy settings."""

import contextlib
import io
import logging
import os
import re
import shlex
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from unittest import mock, skipIf, skipUnless

from axes.models import AccessLog
from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.management import CommandError, call_command
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.utils import timezone
from waitress import wasyncore
from waitress.adjustments import Adjustments
from waitress.server import create_server

from config.logs import PrivateFormatter, show_error
from offices import reader
from offices.management.commands import backup, restore_check
from offices.models import HistoryEntry, Office, User

POSTGRES = connection.vendor == "postgresql"
SECRET = "Private Person Name"


def manage(*args):
    out = io.StringIO()
    call_command(*args, stdout=out)
    return out.getvalue()


def databases():
    with connection.cursor() as cursor:
        cursor.execute("SELECT datname FROM pg_database")
        return {name for (name,) in cursor.fetchall()}


@skipIf(POSTGRES and not shutil.which("pg_dump"), "needs the PostgreSQL programs")
class BackupTests(TransactionTestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        # TransactionTestCase leaves the tables empty after each test, not before.
        office = Office.objects.create(name="Office A")
        User.objects.create(username="staff", office=office, role="staff")
        for number in range(3):
            HistoryEntry.objects.create(office=office, who="x", action=str(number))

    def files(self):
        return sorted(p.name for p in self.folder.iterdir())

    def make(self, *args):
        manage("backup", str(self.folder), *args)
        return self.folder / self.files()[-1]

    def test_backup_is_dated_private_and_can_be_restored(self):
        folder = self.folder / "new"
        manage("backup", str(folder))
        (file,) = folder.iterdir()
        self.assertRegex(file.name, r"^office-\d{8}-\d{6}\.(dump|sqlite3)$")
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(file.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
        with self.no_copy_stays():
            said = manage("restore_check", str(file))
        self.assertRegex(said, r"offices_historyentry +3\b")
        self.assertRegex(said, r"offices_user +1\b")
        self.assertIn("can be restored", said)
        self.assertEqual(HistoryEntry.objects.count(), 3)

    @contextlib.contextmanager
    def no_copy_stays(self):
        """Looks only at the databases made here, because other programs make some too."""
        names, real = [], restore_check.new_name

        def new_name():
            names.append(real())
            return names[-1]

        with mock.patch.object(restore_check, "new_name", new_name):
            yield
        if POSTGRES:
            self.assertTrue(names)
            self.assertFalse(databases().intersection(names))

    def test_nobody_is_signed_in_with_a_backup(self):
        key = "open-sign-in-of-somebody"
        ends = timezone.now() + timezone.timedelta(hours=1)
        Session.objects.create(session_key=key, session_data=key, expire_date=ends)
        file = self.make()
        self.assertRegex(manage("restore_check", str(file)), r"django_session +0\b")
        text = file.read_bytes()
        if POSTGRES:  # the rows in the file are compressed
            shown = ["pg_restore", "--file=-", str(file)]
            text = subprocess.run(shown, capture_output=True, check=True).stdout
            self.assertIn(b"staff", text)
        self.assertNotIn(key.encode(), text)
        self.assertTrue(Session.objects.exists())  # it stays in the live database
        manage("mark_restored")  # an older backup can hold some
        self.assertFalse(Session.objects.exists())

    def test_only_the_newest_are_kept_and_other_files_are_left_alone(self):
        suffix = ".dump" if POSTGRES else ".sqlite3"
        old = [f"office-2020010{day}-000000{suffix}" for day in range(1, 5)]
        for name in [*old, "office-notes.txt", f"my-office-20200101-000000{suffix}"]:
            (self.folder / name).write_text("old")
        self.make("--keep", "2")
        left = self.files()
        self.assertEqual(len(left), 4)
        self.assertEqual([n for n in left if n in old], old[-1:])
        with self.assertRaises(CommandError):
            self.make("--keep", "0")

    def test_failure_leaves_nothing_behind_and_keeps_the_old_backups(self):
        old = self.make("--keep", "1")
        with (
            mock.patch.object(backup.Command, "verify", side_effect=OSError("disk")),
            mock.patch.object(backup, "file_name", return_value="office-x"),
            self.assertRaisesMessage(CommandError, "No backup was made"),
        ):
            self.make("--keep", "1")
        self.assertEqual(self.files(), [old.name])

    def pretend_failure(self, module, program):
        """Runs the real program, but reports that it failed."""
        real = module.run_postgres

        def run(*command, **options):
            done = real(*command, **options)
            if command[0] == program:
                done.returncode, done.stderr = 1, f"COPY table, line 1: {SECRET}"
            return done

        return mock.patch.object(module, "run_postgres", run)

    @skipUnless(POSTGRES, "PostgreSQL only")
    def test_a_failed_pg_dump_is_no_backup(self):
        with (
            self.pretend_failure(backup, "pg_dump"),
            self.assertRaisesMessage(CommandError, "No backup was made"),
        ):
            self.make()
        self.assertEqual(self.files(), [])

    @skipUnless(POSTGRES, "PostgreSQL only")
    def test_a_failed_pg_restore_is_no_good_backup(self):
        file = self.make()
        with (
            self.no_copy_stays(),
            self.pretend_failure(restore_check, "pg_restore"),
            self.assertRaisesMessage(CommandError, "pg_restore stopped") as caught,
        ):
            manage("restore_check", str(file))
        self.assertNotIn(SECRET, str(caught.exception))

    def test_a_new_file_that_cannot_be_read_back_is_no_backup(self):
        whole = self.make().read_bytes()
        with mock.patch.object(backup, "file_name", return_value="office-new"):
            half, end = whole[: len(whole) // 2], whole[:-50]
            for part in (half, end, whole[:16] + b"x" * 5000):
                with (
                    self.subTest(size=len(part)),
                    mock.patch.object(
                        backup.Command, "write", lambda _, file: file.write_bytes(part)
                    ),
                    self.assertRaisesMessage(CommandError, "No backup was made"),
                ):
                    self.make()
        self.assertEqual(len(self.files()), 1)

    def test_an_existing_backup_is_never_replaced(self):
        first = self.make()
        before = first.read_bytes()
        with (
            mock.patch.object(backup, "file_name", return_value=first.name),
            self.assertRaisesMessage(CommandError, "already exists"),
        ):
            self.make()
        self.assertEqual(self.files(), [first.name])
        self.assertEqual(first.read_bytes(), before)

    def test_leftover_of_a_killed_backup_is_removed_later(self):
        left = self.folder / ".office-20200101-000000.dump.partial"
        left.write_text("half")
        self.make()
        self.assertTrue(left.exists())  # it may still be running
        os.utime(left, (0, 0))
        time.sleep(1.1)
        self.make()
        self.assertFalse(left.exists())

    def test_a_database_without_the_application_is_refused(self):
        # For example, settings that were not loaded and point to a new, empty file.
        with transaction.atomic():
            MigrationRecorder.Migration.objects.all().delete()
            with self.assertRaisesMessage(CommandError, "no office data"):
                self.make()
            transaction.set_rollback(True)
        self.assertEqual(self.files(), [])

    def test_damaged_and_wrong_files_are_refused(self):
        good = self.make()
        cut, end = self.folder / "cut", self.folder / "end"
        cut.write_bytes(good.read_bytes()[: good.stat().st_size // 2])
        end.write_bytes(good.read_bytes()[:-50])
        other = self.folder / "other"
        other.write_text("not a backup")
        with self.no_copy_stays():
            for file in (cut, end, other, self.folder / "missing"):
                with self.subTest(file.name), self.assertRaises(CommandError):
                    manage("restore_check", str(file))

    def test_backup_without_the_program_or_from_a_newer_version(self):
        file = self.make()
        with (
            mock.patch.object(
                restore_check, "known_migrations", return_value={("offices", "0001")}
            ),
            self.assertRaisesMessage(CommandError, "newer version"),
        ):
            manage("restore_check", str(file))
        more = restore_check.known_migrations() | {("offices", "9999_later")}
        with mock.patch.object(restore_check, "known_migrations", return_value=more):
            self.assertIn("9999_later", manage("restore_check", str(file)))

    def test_backup_without_logins_fails_the_check(self):
        User.objects.all().delete()
        with self.assertRaisesMessage(CommandError, "no logins"):
            manage("restore_check", str(self.make()))

    @skipUnless(POSTGRES, "PostgreSQL only")
    def test_programs_newer_than_the_server_are_explained(self):
        file, server = self.make(), connection.pg_version // 10000
        real = backup.run_postgres

        def newer(*command, database):
            if command[1:] == ("--version",):
                said = f"{command[0]} (PostgreSQL) {server + 1}.1 (Ubuntu)"
                return subprocess.CompletedProcess(command, 0, said, "")
            return real(*command, database=database)

        with mock.patch.object(backup, "run_postgres", newer):
            with self.assertRaisesMessage(CommandError, f"is version {server + 1}"):
                manage("restore_check", str(file))
            said = io.StringIO()
            other = self.folder / "other"
            call_command("backup", str(other), stdout=io.StringIO(), stderr=said)
        self.assertIn(f"pg_dump is version {server + 1}", said.getvalue())
        self.assertEqual(len(list(other.iterdir())), 1)

    @skipUnless(POSTGRES, "PostgreSQL only")
    def test_missing_program_is_explained(self):
        with (
            mock.patch.dict(os.environ, {"PATH": ""}),
            self.assertRaisesMessage(CommandError, "pg_dump"),
        ):
            self.make()
        self.assertEqual(self.files(), [])

    @skipUnless(POSTGRES, "PostgreSQL only")
    def test_a_database_that_was_there_before_is_never_removed(self):
        file = self.make()
        live = connection.settings_dict["NAME"]
        with (
            mock.patch.object(restore_check, "new_name", return_value=live),
            self.assertRaises(CommandError),
        ):
            manage("restore_check", str(file))
        self.assertIn(live, databases())
        self.assertEqual(HistoryEntry.objects.count(), 3)

    @skipIf(POSTGRES, "SQLite only")
    def test_sqlite_file_is_checked_in_a_copy(self):
        file = self.make()
        before = file.read_bytes()
        manage("restore_check", str(file))
        self.assertEqual(file.read_bytes(), before)
        with contextlib.closing(sqlite3.connect(file)) as copy:
            self.assertEqual(copy.execute("PRAGMA integrity_check").fetchone(), ("ok",))


class HealthTests(TestCase):
    def test_says_only_ok_without_login_https_or_cookies(self):
        with self.settings(SECURE_SSL_REDIRECT=True, ALLOWED_HOSTS=[]):
            response = self.client.get("/health/")
        self.assertEqual((response.status_code, response.content), (200, b"ok"))
        self.assertFalse(response.cookies)

    def test_says_only_fails_when_the_database_is_away(self):
        with (
            mock.patch.object(
                connection, "cursor", side_effect=DatabaseError(f"host {SECRET}")
            ),
            self.assertLogs("config", "ERROR") as logs,
        ):
            response = self.client.get("/health/")
        self.assertEqual((response.status_code, response.content), (503, b"fails"))
        self.assertNotIn(SECRET, "".join(logs.output))

    def test_the_pages_beside_it_still_need_a_login(self):
        for url in ("/health", "/health/x", "/records/"):
            self.assertNotEqual(self.client.get(url).status_code, 200)


class LogTests(SimpleTestCase):
    def test_error_shows_where_but_not_the_data(self):
        try:
            try:
                raise ValueError(f"Key (lessor)=({SECRET}) already exists")
            except ValueError as error:
                raise RuntimeError(SECRET) from error
        except RuntimeError:
            record = logging.getLogger("x").makeRecord(
                "x", logging.ERROR, "f", 1, "Server Error: %s", ("/a/",), sys.exc_info()
            )
        text = PrivateFormatter("%(levelname)s %(message)s").format(record)
        self.assertNotIn(SECRET, text)
        for part in ("ERROR Server Error: /a/", "ValueError", "RuntimeError"):
            self.assertIn(part, text)
        self.assertIn("test_ops.py", text)

    def test_an_error_while_handling_another_shows_both(self):
        def text(hide):
            try:
                try:
                    raise KeyError(SECRET)
                except KeyError:
                    if hide:
                        raise RuntimeError(SECRET) from None
                    raise RuntimeError(SECRET)  # noqa: B904
            except RuntimeError:
                return PrivateFormatter().formatException(sys.exc_info())

        self.assertIn("KeyError", text(hide=False))
        self.assertNotIn("KeyError", text(hide=True))
        self.assertNotIn(SECRET, text(hide=False))

    def test_manage_does_not_print_the_message_of_a_database_error(self):
        def printed(error, cause=None):
            with contextlib.redirect_stderr(io.StringIO()) as out:
                try:
                    raise error from cause
                except type(error):
                    show_error(*sys.exc_info())
            return out.getvalue()

        row = IntegrityError(f"null value\nDETAIL:  Failing row contains ({SECRET}).")
        for text in (printed(row), printed(RuntimeError(f"no {SECRET}"), row)):
            self.assertIn("django.db.utils.IntegrityError", text)
            self.assertIn("test_ops.py", text)
            self.assertNotIn(SECRET, text)
        self.assertIn("no such folder", printed(OSError("no such folder")))

    def test_production_settings(self):
        code = (
            "import django; django.setup(); import logging, os\n"
            "try: raise ValueError(os.environ['PRIVATE'])\n"
            "except ValueError: logging.getLogger('django.request').exception('Broken')\n"
            "logging.getLogger('django.request').warning('Not Found: /typed')\n"
            "from django.test import Client\n"
            "print(Client().get('/login/', headers={'host': 'typed.example'}).status_code)\n"
            "logging.getLogger('axes').warning('Locking out')\n"
            "logging.getLogger('anthropic').error('Quoted question')\n"
        )
        env = {k: v for k, v in os.environ.items() if not k.startswith("APP_")}
        done = subprocess.run(
            [sys.executable, "-c", code],
            cwd=settings.BASE_DIR,
            env=env
            | {"PRIVATE": SECRET, "APP_SECRET_KEY": "x"}
            | {"DJANGO_SETTINGS_MODULE": "config.settings"},
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Broken", done.stderr)
        self.assertNotIn("Quoted question", done.stderr)
        self.assertIn("ValueError", done.stderr)
        self.assertIn("Locking out", done.stderr)
        self.assertNotIn(SECRET, done.stderr)
        self.assertNotIn("/typed", done.stderr)
        self.assertEqual(done.stdout.strip(), "400")
        self.assertNotIn("typed.example", done.stderr)


class ProxyTests(SimpleTestCase):
    """The options in deploy/airoffice.service, in a real Waitress."""

    SPOOFED = {"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Proto": "https"}

    def options(self):
        unit = (settings.BASE_DIR / "deploy/airoffice.service").read_text()
        command = re.search(r"ExecStart=((?:.*\\\n)*.*)", unit)[1].replace("\\\n", " ")
        options, (app,) = Adjustments.parse_args(shlex.split(command)[1:])
        self.assertEqual(app, "config.wsgi:application")
        return {k: v for k, v in options.items() if k not in ("call", "help")}

    @contextlib.contextmanager
    def running(self, app, **changes):
        options = self.options() | {"listen": "127.0.0.1:0"} | changes
        server = create_server(app, **options)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            yield server.effective_port
        finally:
            # Closed by its own thread, which otherwise still waits on the closed socket.
            server.trigger.pull_trigger(lambda: wasyncore.close_all(server._map))
            thread.join(5)
            server.task_dispatcher.shutdown()
            self.assertFalse(thread.is_alive())

    def ask(self, headers, **changes):
        seen = {}

        def app(environ, start_response):
            seen.update(environ)
            start_response("200 OK", [])
            return [b""]

        with self.running(app, **changes) as port:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            request = urllib.request.Request(
                f"http://127.0.0.1:{port}/", headers=headers
            )
            opener.open(request, timeout=5).close()
        return seen

    def test_the_explained_command_is_the_real_one(self):
        guide = settings.BASE_DIR.parent / "docs/HOSTING.md"
        command = re.search(r"\nwaitress-serve ((?:.*\\\n)*.*)", guide.read_text())[1]
        options, _ = Adjustments.parse_args(shlex.split(command.replace("\\\n", " ")))
        options = {k: v for k, v in options.items() if k not in ("call", "help")}
        self.assertEqual(str(options).split(), str(self.options()).split())

    def test_only_this_computer_can_reach_it(self):
        self.assertEqual(self.options()["listen"].split(), ["127.0.0.1:8000"])
        self.assertEqual(self.options()["trusted_proxy"], "127.0.0.1")

    def test_the_proxy_gives_the_real_address_and_https(self):
        seen = self.ask(self.SPOOFED)
        self.assertEqual(seen["REMOTE_ADDR"], "203.0.113.9")
        self.assertEqual(seen["wsgi.url_scheme"], "https")

    def test_only_the_last_address_counts(self):
        seen = self.ask({"X-Forwarded-For": "198.51.100.1, 203.0.113.9"})
        self.assertEqual(seen["REMOTE_ADDR"], "203.0.113.9")

    def test_a_too_large_upload_is_refused_before_it_is_sent(self):
        seen = {}
        with (
            self.running(lambda environ, start: seen.update(environ)) as port,
            socket.create_connection(("127.0.0.1", port), timeout=5) as client,
        ):
            client.sendall(
                b"POST / HTTP/1.1\r\nHost: x\r\nContent-Length: 300000000\r\n\r\n"
            )
            self.assertIn(b" 413 ", client.recv(200))
        self.assertEqual(seen, {})
        # A document of the largest allowed size still fits, with its form.
        self.assertGreater(
            int(self.options()["max_request_body_size"]), reader.MAX_BYTES + 100_000
        )

    def test_anyone_else_is_not_believed(self):
        seen = self.ask(self.SPOOFED, trusted_proxy="192.0.2.1")
        self.assertEqual(seen["REMOTE_ADDR"], "127.0.0.1")
        self.assertEqual(seen["wsgi.url_scheme"], "http")
        self.assertNotIn("HTTP_X_FORWARDED_PROTO", seen)


class ServiceTests(TestCase):
    """The other files in deploy/, and the packages."""

    DEPLOY = settings.BASE_DIR / "deploy"

    def box(self, file):
        lines = file.read_text().split("UMask=0077\n")[1].split("\n\n")[0]
        return set(lines.splitlines()) - {"ReadWritePaths=/var/backups/airoffice"}

    def test_every_service_has_the_same_restrictions(self):
        files = list(self.DEPLOY.glob("*.service"))
        self.assertEqual(len(files), 3)
        for file in files:
            box = self.box(file)
            self.assertEqual(box, self.box(files[0]), file.name)
            for line in ("IPAddressDeny=any", "LockPersonality=yes"):
                self.assertIn(line, box)
            self.assertIn("ProtectKernelTunables=yes", box)

    def test_every_timer_is_switched_on_by_the_guide(self):
        guide = (settings.BASE_DIR.parent / "docs/HOSTING.md").read_text("utf-8")
        start = re.search(r"systemctl enable --now airoffice (.*)", guide)[1]
        timers = {file.name for file in self.DEPLOY.glob("*.timer")}
        self.assertEqual(set(start.split()), timers)
        for name in timers:
            self.assertTrue((self.DEPLOY / name).with_suffix(".service").exists())

    def test_the_cleanup_removes_only_what_is_old(self):
        now, day = timezone.now(), timezone.timedelta(days=1)
        for name, days in [("older", 91), ("newer", 89)]:
            log = AccessLog.objects.create(username=name)
            AccessLog.objects.filter(pk=log.pk).update(attempt_time=now - days * day)
            ends = now + (90 - days) * day
            Session.objects.create(session_key=name, session_data="", expire_date=ends)
        unit = (self.DEPLOY / "airoffice-cleanup.service").read_text()
        for command in re.findall(r"ExecStart=\S+ manage\.py (.*)", unit):
            call_command(*shlex.split(command), stdout=io.StringIO())
        self.assertEqual(AccessLog.objects.get().username, "newer")
        self.assertEqual(Session.objects.get().session_key, "newer")

    def test_only_root_reads_the_settings_file(self):
        guide = (settings.BASE_DIR.parent / "docs/HOSTING.md").read_text("utf-8")
        lines = re.findall(r"sudo install .* /etc/airoffice.*", guide)
        self.assertEqual(len(lines), 4)
        for line in lines:
            self.assertRegex(line, r"-m (600|700) -o root -g root ")

    def test_every_package_has_one_version_and_checksums(self):
        text = (settings.BASE_DIR / "requirements.txt").read_text()
        packages = re.findall(r"(?m)^([a-z].*(?:\n    .*)*)", text)
        names = {re.split("==", package)[0] for package in packages}
        self.assertGreater(len(packages), 30)
        for package in packages:
            self.assertRegex(package, r"^[a-z0-9-]+==\S+ .*\\\n    --hash=sha256:")
        wanted = (settings.BASE_DIR / "requirements.in").read_text().lower()
        self.assertLessEqual(set(re.findall(r"(?m)^[a-z0-9-]+", wanted)), names)


class GuideTests(SimpleTestCase):
    def test_every_block_says_where_it_starts(self):
        guide = (settings.BASE_DIR.parent / "docs/HOSTING.md").read_text("utf-8")
        blocks = re.findall(r"```bash\n(.*?)```", guide, re.S)
        self.assertGreater(len(blocks), 15)
        for block in blocks:
            start = block.find("cd /opt/airoffice/app/server\n")
            before = block if start < 0 else block[:start]
            with self.subTest(block=block[:80]):
                self.assertNotRegex(before, r"(?m)(^|\s)(\.\./|deploy/|private/|manage\.py)")
