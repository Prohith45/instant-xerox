"""OS command contracts and failure rollback, with no physical printing."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException

import database
import main
import printer


class PrinterTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "sample document.pdf"
        self.path.write_bytes(b"PDF fixture")
        self.environment = patch.dict(os.environ, {}, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_dry_run_never_calls_spooler(self):
        with patch.dict(os.environ, {"PRINT_DRY_RUN": "1"}), patch("printer.subprocess.run") as run:
            self.assertTrue(printer.execute_silent_print(self.path, 2, "all", False)["dry_run"])
        run.assert_not_called()
        self.assertTrue(self.path.exists())

    def test_linux_explicit_printer_and_ranges(self):
        result = subprocess.CompletedProcess([], 0, "request id is Library-12", "")
        with patch.dict(os.environ, {"PRINTER_NAME": "Library"}), patch("printer.platform.system", return_value="Linux"), patch("printer.subprocess.run", return_value=result) as run:
            output = printer.execute_silent_print(self.path, 3, "1,3-5", True)
        run.assert_called_once_with(["lp", "-n", "3", "-d", "Library", "-P", "1,3-5",
                                     "-o", "sides=two-sided-long-edge", str(self.path)],
                                    check=True, capture_output=True, text=True, timeout=60)
        self.assertIn("Library-12", output["output"])
        self.assertTrue(self.path.exists())  # Deletion belongs to the transaction owner.

    def test_linux_default_and_pdf_fallback(self):
        for default, listing, target in (("system default destination: Office", "", None),
                                         ("no system default destination", "printer PDF is idle", "PDF"),
                                         ("", "printer CUPS-PDF is idle", "CUPS-PDF")):
            with self.subTest(target=target), patch("printer.platform.system", return_value="Linux"):
                responses = [subprocess.CompletedProcess([], 0, default, "")]
                if target:
                    responses.append(subprocess.CompletedProcess([], 0, listing, ""))
                responses.append(subprocess.CompletedProcess([], 0, "spooled", ""))
                with patch("printer.subprocess.run", side_effect=responses) as run:
                    printer.execute_silent_print(self.path, 1, "ALL", False)
                command = run.call_args.args[0]
                self.assertNotIn("-P", command)
                self.assertIn("sides=one-sided", command)
                if target:
                    self.assertEqual(command[command.index("-d") + 1], target)
                else:
                    self.assertNotIn("-d", command)

    def test_linux_fallback_when_lpstat_default_exits_nonzero(self):
        responses = [subprocess.CalledProcessError(1, ["lpstat", "-d"]),
                     subprocess.CompletedProcess([], 0, "printer PDF is idle", ""),
                     subprocess.CompletedProcess([], 0, "spooled", "")]
        with patch("printer.platform.system", return_value="Linux"), patch("printer.subprocess.run", side_effect=responses) as run:
            printer.execute_silent_print(self.path, 1, "all", False)
        self.assertIn("PDF", run.call_args.args[0])

    def test_windows_sumatra_settings(self):
        for page_range, duplex, expected in (("all", False, "2x,simplex"), ("1,3-5", True, "2x,1,3-5,duplex")):
            with self.subTest(page_range=page_range), patch("printer.platform.system", return_value="Windows"), patch("printer.subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
                printer.execute_silent_print(self.path, 2, page_range, duplex)
            self.assertEqual(run.call_args.args[0], ["SumatraPDF.exe", "-print-to-default", "-print-settings", expected, str(self.path)])

    def test_spooler_failure_preserves_pdf(self):
        failure = subprocess.CalledProcessError(1, ["lp"], stderr="Printer is offline")
        with patch.dict(os.environ, {"PRINTER_NAME": "Library"}), patch("printer.platform.system", return_value="Linux"), patch("printer.subprocess.run", side_effect=failure):
            with self.assertRaises(HTTPException) as raised:
                printer.execute_silent_print(self.path, 1, "all", False)
        self.assertEqual(raised.exception.status_code, 500)
        self.assertIn("Printer is offline", raised.exception.detail)
        self.assertTrue(self.path.exists())

    def test_failed_release_and_approve_roll_back(self):
        with patch.object(database, "DB_PATH", Path(self.temp.name) / "jobs.db"):
            database.init_db()
            job_id = str(uuid4())
            with database.connect() as connection:
                connection.execute("""
                    INSERT INTO jobs(id, job_code, filename, file_path, total_pages,
                        selected_pages, page_range, copies, duplex, amount, status, pin)
                    VALUES (?, '0001', 'sample.pdf', ?, 1, 1, 'all', 1, 0, 2, 'PAID', '0123')
                """, (job_id, str(self.path)))
            with patch("main.execute_silent_print", side_effect=HTTPException(500, "Printer offline")):
                with self.assertRaises(HTTPException):
                    main.kiosk_release(main.KioskRelease(pin="0123"))
                with database.connect() as connection:
                    self.assertEqual(connection.execute("SELECT status FROM jobs").fetchone()[0], "PAID")
                    connection.execute("UPDATE jobs SET status = 'WAITING_PAYMENT', pin = NULL")
                with self.assertRaises(HTTPException):
                    main.admin_approve(job_id, main.ManualApproval(utr="112233445566", print_now=True))
            with database.connect() as connection:
                job = connection.execute("SELECT * FROM jobs").fetchone()
                self.assertEqual(job["status"], "WAITING_PAYMENT")
                self.assertIsNone(job["pin"])
                self.assertIsNone(job["paid_at"])
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM used_utrs").fetchone()[0], 0)
            self.assertTrue(self.path.exists())


if __name__ == "__main__":
    unittest.main()
