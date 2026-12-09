"""Real HTTP smoke tests using disposable SQLite storage and generated PDFs."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urlparse
from urllib.request import Request, urlopen
from uuid import uuid4

import fitz
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import database
import main


class BackendTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.directory = Path(cls.temp.name)
        cls.original_db, cls.original_prints = database.DB_PATH, main.PRINT_DIR
        database.DB_PATH = cls.directory / "jobs.db"
        main.PRINT_DIR = cls.directory / "tmp_prints"
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        cls.base = f"http://127.0.0.1:{port}"
        cls.log = (cls.directory / "server.log").open("w+")
        script = (
            "from pathlib import Path; import database, main, uvicorn; "
            f"database.DB_PATH = Path({str(database.DB_PATH)!r}); "
            f"main.PRINT_DIR = Path({str(main.PRINT_DIR)!r}); "
            f"uvicorn.run(main.app, host='127.0.0.1', port={port}, log_level='warning')"
        )
        cls.server = subprocess.Popen(
            [sys.executable, "-c", script], cwd=ROOT, stdout=cls.log, stderr=cls.log,
            env={**os.environ, "WEBHOOK_SECRET": "test-webhook-secret", "ADMIN_PASS": "test-admin-pass",
                 "UPI_VPA": "COLLEGE_UPI@bank", "UPI_NAME": "PVPSIT_Library", "PRINT_DRY_RUN": "1"},
        )
        try:
            for _ in range(100):
                try:
                    with urlopen(cls.base + "/openapi.json", timeout=1):
                        return
                except (URLError, TimeoutError):
                    if cls.server.poll() is not None:
                        break
                    time.sleep(0.1)
            cls.log.seek(0)
            raise RuntimeError("Test server failed to start: " + cls.log.read())
        except BaseException:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.server.terminate()
        cls.server.wait(timeout=10)
        cls.log.close()
        database.DB_PATH, main.PRINT_DIR = cls.original_db, cls.original_prints
        cls.temp.cleanup()

    def request(self, path, data=None, headers=None):
        request = Request(self.base + path, data=data, headers=headers or {})
        try:
            response = urlopen(request, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.read(), response.headers

    def setUp(self):
        with database.connect() as connection:
            connection.execute("DELETE FROM used_utrs")
            connection.execute("DELETE FROM jobs")
            connection.execute("UPDATE settings SET value = 'MACRODROID' WHERE key = 'verification_mode'")
            connection.execute("UPDATE settings SET value = 'COLLEGE_UPI@bank' WHERE key = 'upi_vpa'")
            connection.execute("UPDATE settings SET value = 'PVPSIT_Library' WHERE key = 'upi_name'")

    def post_json(self, path, payload, headers=None):
        code, body, _ = self.request(path, json.dumps(payload).encode(),
                                     {"Content-Type": "application/json", **(headers or {})})
        return code, json.loads(body)

    def webhook(self, message):
        return self.post_json("/api/webhook/macrodroid", {"message": message},
                              {"X-Secret": "test-webhook-secret"})

    def approve(self, job, payload=None):
        return self.post_json("/api/admin/approve/" + job["job_id"], payload,
                              {"X-Admin-Pass": "test-admin-pass"})

    def upload(self, pages=5, content=None, **fields):
        if content is None:
            with fitz.open() as document:
                for _ in range(pages):
                    document.new_page()
                content = document.tobytes()
        boundary = uuid4().hex
        body = bytearray()
        for name, value in fields.items():
            body.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
                         f'\r\n\r\n{value}\r\n').encode())
        body.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                     'filename="sample.pdf"\r\nContent-Type: application/pdf\r\n\r\n').encode())
        body.extend(content)
        body.extend(f"\r\n--{boundary}--\r\n".encode())
        status, payload, _ = self.request(
            "/api/upload", bytes(body), {"Content-Type": f"multipart/form-data; boundary={boundary}"}
        )
        return status, json.loads(payload)

    def test_page_counts_collision_and_qr(self):
        code, first = self.upload(total_pages=999, amount=0.01)
        self.assertEqual(code, 200)
        code, second = self.upload()
        self.assertEqual(code, 200)
        self.assertEqual([first["amount"], second["amount"]], [10.0, 10.01])
        self.assertEqual(first["selected_pages"], 5)
        self.assertRegex(first["job_code"], r"^[0-9]{4}$")
        self.assertEqual(first["verification_mode"], "MACRODROID")
        uri = urlparse(second["upi_uri"])
        self.assertEqual((uri.scheme, uri.netloc), ("upi", "pay"))
        query = parse_qs(uri.query)
        self.assertEqual(query["am"], ["10.01"])
        self.assertEqual(query["pa"], ["COLLEGE_UPI@bank"])
        self.assertEqual(query["tn"], ["Print-" + second["job_code"]])
        code, png, headers = self.request("/api/qr/" + first["job_id"])
        self.assertEqual((code, headers.get_content_type()), (200, "image/png"))
        with Image.open(BytesIO(png)) as image:
            image.verify()
        with database.connect() as connection:
            job = connection.execute("SELECT * FROM jobs WHERE id = ?", (first["job_id"],)).fetchone()
            self.assertEqual(job["total_pages"], 5)
            self.assertTrue(Path(job["file_path"]).is_file())
            self.assertEqual(connection.execute("PRAGMA journal_mode").fetchone()[0], "wal")

    def test_custom_range_duplex_and_overlap(self):
        code, result = self.upload(pages=8, page_range="1,3,5-8", copies=2, duplex="true")
        self.assertEqual(code, 200)
        self.assertEqual((result["selected_pages"], result["amount"]), (6, 24.0))
        code, result = self.upload(pages=8, page_range="1-3,2-4,4", copies=1)
        self.assertEqual(code, 200)
        self.assertEqual((result["selected_pages"], result["amount"]), (4, 8.0))

    def test_concurrent_amount_allocation(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.upload(pages=7, copies=3), range(8)))
        self.assertTrue(all(code == 200 for code, _ in results))
        self.assertEqual(sorted(result["amount"] for _, result in results),
                         [42.0, 42.01, 42.02, 42.03, 42.04, 42.05, 42.06, 42.07])
        self.assertEqual(len({result["job_code"] for _, result in results}), 8)

    def test_invalid_uploads_leave_no_files(self):
        before = set(main.PRINT_DIR.iterdir())
        for page_range in ("", "0", "6", "3-1", "1,", "one", "1--2", "1-6"):
            with self.subTest(page_range=page_range):
                self.assertEqual(self.upload(page_range=page_range)[0], 400)
        for content in (b"", b"This is not a PDF"):
            self.assertEqual(self.upload(content=content)[0], 400)
        self.assertEqual(self.upload(copies=0)[0], 422)
        self.assertEqual(set(main.PRINT_DIR.iterdir()), before)

    def test_pin_visibility_and_cleanup(self):
        _, job = self.upload(pages=2)
        job_id = job["job_id"]
        for state in ("WAITING_PAYMENT", "PAID", "PRINTED", "EXPIRED"):
            with database.connect() as connection:
                connection.execute("UPDATE jobs SET status = ?, pin = '1234' WHERE id = ?", (state, job_id))
            code, payload, _ = self.request("/api/status/" + job_id)
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(payload)["pin"], "1234" if state == "PAID" else None)
        self.assertEqual(self.request("/api/qr/" + job_id)[0], 409)

        _, waiting = self.upload(pages=3)
        _, paid = self.upload(pages=3)
        with database.connect() as connection:
            connection.execute("UPDATE jobs SET created_at = datetime('now', '-16 minutes') WHERE id IN (?, ?)",
                               (waiting["job_id"], paid["job_id"]))
            connection.execute("UPDATE jobs SET status = 'PAID' WHERE id = ?", (paid["job_id"],))
        main.expire_waiting_jobs()
        with database.connect() as connection:
            old = connection.execute("SELECT * FROM jobs WHERE id = ?", (waiting["job_id"],)).fetchone()
            protected = connection.execute("SELECT * FROM jobs WHERE id = ?", (paid["job_id"],)).fetchone()
        self.assertEqual(old["status"], "EXPIRED")
        self.assertFalse(Path(old["file_path"]).exists())
        self.assertEqual(protected["status"], "PAID")
        self.assertTrue(Path(protected["file_path"]).exists())

    def test_settings_utr_and_missing_jobs(self):
        self.assertEqual(self.request("/api/status/" + str(uuid4()))[0], 404)
        self.assertEqual(self.request("/api/qr/" + str(uuid4()))[0], 404)
        with self.assertRaises(sqlite3.IntegrityError), database.connect() as connection:
            connection.execute("UPDATE settings SET value = 'OTHER' WHERE key = 'verification_mode'")
        with database.connect() as connection:
            connection.execute("UPDATE settings SET value = 'MANUAL' WHERE key = 'verification_mode'")
        try:
            code, job = self.upload(pages=1)
            self.assertEqual((code, job["verification_mode"]), (200, "MANUAL"))
            with database.connect() as connection:
                connection.execute("INSERT INTO used_utrs(utr, job_id) VALUES (?, ?)", ("123456789012", job["job_id"]))
            with self.assertRaises(sqlite3.IntegrityError), database.connect() as connection:
                connection.execute("INSERT INTO used_utrs(utr, job_id) VALUES (?, ?)", ("123456789012", job["job_id"]))
        finally:
            with database.connect() as connection:
                connection.execute("UPDATE settings SET value = 'MACRODROID' WHERE key = 'verification_mode'")

    def test_macrodroid_paise_match_and_replay(self):
        _, first = self.upload()
        _, second = self.upload()
        code, unlocked = self.webhook("Received Rs. 10.01. Ref: 987654321012")
        self.assertEqual(code, 200)
        self.assertEqual(unlocked["job_code"], second["job_code"])
        self.assertRegex(unlocked["pin"], r"^[0-9]{4}$")
        _, body, _ = self.request("/api/status/" + second["job_id"])
        status = json.loads(body)
        self.assertEqual((status["status"], status["pin"]), ("PAID", unlocked["pin"]))
        self.assertIsNotNone(status["paid_at"])
        _, body, _ = self.request("/api/status/" + first["job_id"])
        self.assertEqual(json.loads(body)["status"], "WAITING_PAYMENT")
        # The newly available 10.01 amount must not allow the same UTR to pay twice.
        _, third = self.upload()
        self.assertEqual(third["amount"], 10.01)
        code, replay = self.webhook("Received ₹10.01 UTR 987654321012")
        self.assertEqual((code, replay["detail"]), (409, "Payment/UTR already used"))
        _, body, _ = self.request("/api/status/" + third["job_id"])
        self.assertEqual(json.loads(body)["status"], "WAITING_PAYMENT")
        self.assertIsNone(json.loads(body)["pin"])

    def test_macrodroid_formats_auth_and_bad_messages(self):
        for message in ("Received ₹10", "Received Rs. 10.00", "Received INR 10.00", "Received Rs 10"):
            with self.subTest(message=message):
                _, job = self.upload()
                code, result = self.webhook(message)
                self.assertEqual((code, result["job_code"]), (200, job["job_code"]))
        for headers in ({}, {"X-Secret": "incorrect"}):
            self.assertEqual(self.post_json("/api/webhook/macrodroid", {"message": "₹10"}, headers)[0], 401)
        for message in ("No credit here", "Received Rs. 10.001"):
            self.assertEqual(self.webhook(message)[0], 400)
        self.assertEqual(self.webhook("Received ₹999.99")[0], 404)

    def test_manual_approval_and_duplicate_utr(self):
        _, first = self.upload(pages=2)
        _, second = self.upload(pages=2)
        code, unlocked = self.approve(first, {"utr": " 112233445566 "})
        self.assertEqual((code, unlocked["job_code"]), (200, first["job_code"]))
        with database.connect() as connection:
            job = connection.execute("SELECT * FROM jobs WHERE id = ?", (first["job_id"],)).fetchone()
            self.assertEqual((job["status"], job["utr"]), ("PAID", "112233445566"))
            self.assertIsNotNone(job["paid_at"])
        self.assertEqual(self.approve(first)[0], 409)
        code, duplicate = self.approve(second, {"utr": "112233445566"})
        self.assertEqual((code, duplicate["detail"]), (409, "Payment/UTR already used"))
        code, next_unlocked = self.approve(second)
        self.assertEqual(code, 200)
        self.assertNotEqual(next_unlocked["pin"], unlocked["pin"])
        # The database also enforces active PIN uniqueness independently of allocation.
        with self.assertRaises(sqlite3.IntegrityError), database.connect() as connection:
            connection.execute("UPDATE jobs SET pin = ? WHERE id = ?", (unlocked["pin"], second["job_id"]))
        # References remain blocked after their original job has printed.
        with database.connect() as connection:
            connection.execute("UPDATE jobs SET status = 'PRINTED' WHERE id = ?", (first["job_id"],))
        _, third = self.upload(pages=2)
        self.assertEqual(self.approve(third, {"utr": "112233445566"})[0], 409)
        self.assertEqual(self.approve({"job_id": str(uuid4())})[0], 404)

    def test_admin_auth_and_mode_switching(self):
        _, job = self.upload()
        for headers in ({}, {"X-Admin-Pass": "incorrect"}):
            self.assertEqual(self.request("/api/admin/jobs", headers=headers)[0], 401)
            self.assertEqual(self.post_json("/api/admin/mode", {"mode": "MANUAL"}, headers)[0], 401)
            self.assertEqual(self.post_json("/api/admin/approve/" + job["job_id"], {}, headers)[0], 401)
        headers = {"X-Admin-Pass": "test-admin-pass"}
        for mode in ("MANUAL", "MACRODROID"):
            code, result = self.post_json("/api/admin/mode", {"mode": mode}, headers)
            self.assertEqual((code, result["verification_mode"]), (200, mode))
            _, upload = self.upload(pages=1)
            self.assertEqual(upload["verification_mode"], mode)
        self.assertEqual(self.post_json("/api/admin/mode", {"mode": "INVALID"}, headers)[0], 422)

    def test_admin_jobs_totals_and_order(self):
        _, paid = self.upload(pages=2, copies=2)
        _, printed = self.upload(pages=3, copies=2)
        _, old = self.upload(pages=4)
        _, waiting = self.upload(pages=1)
        for job in (paid, printed, old):
            self.assertEqual(self.approve(job, {"utr": None})[0], 200)
        with database.connect() as connection:
            connection.execute("UPDATE jobs SET status = 'PRINTED' WHERE id = ?", (printed["job_id"],))
            connection.execute("UPDATE jobs SET created_at = datetime('now', '-1 day') WHERE id = ?", (old["job_id"],))
        code, body, headers = self.request("/api/admin/jobs", headers={"X-Admin-Pass": "test-admin-pass"})
        result = json.loads(body)
        self.assertEqual(code, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(result["today_revenue"], paid["amount"] + printed["amount"])
        self.assertEqual(result["today_pages"], 6)
        self.assertEqual(result["verification_mode"], "MACRODROID")
        self.assertEqual(len(result["jobs"]), 4)
        self.assertEqual(result["jobs"][-1]["id"], old["job_id"])

    def test_concurrent_manual_approvals(self):
        jobs = [self.upload(pages=1)[1] for _ in range(8)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(self.approve, jobs))
        self.assertTrue(all(code == 200 for code, _ in results))
        self.assertEqual(len({result["pin"] for _, result in results}), 8)

    def test_upi_environment(self):
        with patch.dict(os.environ, {"UPI_VPA": "library@bank", "UPI_NAME": "College & Library"}):
            database.init_db()  # Explicit environment overrides are applied at startup.
            uri = main.upi_uri({"amount": 10.01, "job_code": "0123"})
        query = parse_qs(urlparse(uri).query)
        self.assertEqual(query["pa"], ["library@bank"])
        self.assertEqual(query["pn"], ["College & Library"])

    def test_upi_spaces_use_percent_encoding(self):
        with patch.dict(os.environ, {"UPI_NAME": "Library Payee"}):
            database.init_db()
        uri = main.upi_uri({"amount": 10.01, "job_code": "0123"})
        self.assertIn("pn=Library%20Payee", uri)
        self.assertNotIn("+", uri)

    def test_live_upi_settings_for_uploads_and_qr(self):
        headers = {"X-Admin-Pass": "test-admin-pass"}
        _, existing = self.upload()
        settings = {"upi_vpa": "library.new@bank", "upi_name": "Library Payee"}
        for auth in ({}, {"X-Admin-Pass": "incorrect"}):
            self.assertEqual(self.post_json("/api/admin/upi", settings, auth)[0], 401)
        code, saved = self.post_json("/api/admin/upi", settings, headers)
        self.assertEqual((code, saved), (200, settings))
        _, body, _ = self.request("/api/admin/jobs", headers=headers)
        admin = json.loads(body)
        self.assertEqual({key: admin[key] for key in settings}, settings)
        _, uploaded = self.upload()
        query = parse_qs(urlparse(uploaded["upi_uri"]).query)
        self.assertEqual((query["pa"], query["pn"]), ([settings["upi_vpa"]], [settings["upi_name"]]))
        self.assertIn("pn=Library%20Payee", uploaded["upi_uri"])
        self.assertNotIn("+", uploaded["upi_uri"])
        # Compare the actual endpoint PNG with a QR built from the expected URI.
        # An older waiting job must also pick up the live receiving configuration.
        for job in (existing, uploaded):
            expected_uri = "upi://pay?" + urlencode({
                "pa": settings["upi_vpa"], "pn": settings["upi_name"],
                "am": f"{job['amount']:.2f}", "cu": "INR", "tn": f"Print-{job['job_code']}",
            }, safe="@", quote_via=quote)
            png = BytesIO()
            main.qrcode.make(expected_uri).save(png, format="PNG")
            code, body, _ = self.request("/api/qr/" + job["job_id"])
            self.assertEqual(code, 200)
            self.assertEqual(body, png.getvalue())

    def test_upi_settings_validation(self):
        headers = {"X-Admin-Pass": "test-admin-pass"}
        for settings in ({"upi_vpa": "invalid", "upi_name": "Library"},
                         {"upi_vpa": "   ", "upi_name": "Library"},
                         {"upi_vpa": "library@bank", "upi_name": "   "}):
            with self.subTest(settings=settings):
                self.assertEqual(self.post_json("/api/admin/upi", settings, headers)[0], 400)
        _, body, _ = self.request("/api/admin/jobs", headers=headers)
        self.assertEqual(json.loads(body)["upi_vpa"], "COLLEGE_UPI@bank")
        code, result = self.post_json("/api/admin/upi", {"upi_vpa": " library@bank ", "upi_name": " Library Name "}, headers)
        self.assertEqual((code, result), (200, {"upi_vpa": "library@bank", "upi_name": "Library Name"}))

    def test_upi_startup_defaults_persistence_and_cli_overrides(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(database, "DB_PATH", Path(directory) / "settings.db"), patch.dict(os.environ, {}, clear=True):
            database.init_db()
            with database.connect() as connection:
                self.assertEqual(main.get_upi_settings(connection), {"upi_vpa": "COLLEGE_UPI@bank", "upi_name": "PVPSIT_Library"})
                connection.execute("UPDATE settings SET value = 'saved@bank' WHERE key = 'upi_vpa'")
                connection.execute("UPDATE settings SET value = 'Saved Name' WHERE key = 'upi_name'")
            database.init_db()
            with database.connect() as connection:
                self.assertEqual(main.get_upi_settings(connection), {"upi_vpa": "saved@bank", "upi_name": "Saved Name"})
            with patch.dict(os.environ, {"UPI_NAME": "CLI Name"}):
                database.init_db()
            with database.connect() as connection:
                self.assertEqual(main.get_upi_settings(connection), {"upi_vpa": "saved@bank", "upi_name": "CLI Name"})

    def test_kiosk_release_prints_deletes_and_blocks_replay(self):
        _, job = self.upload(pages=4, copies=2, page_range="1-3", duplex="true")
        _, unlocked = self.approve(job)
        with database.connect() as connection:
            path = Path(connection.execute("SELECT file_path FROM jobs WHERE id = ?", (job["job_id"],)).fetchone()[0])
        self.assertTrue(path.exists())
        code, result = self.post_json("/api/kiosk/release", {"pin": unlocked["pin"]})
        self.assertEqual(code, 200)
        self.assertEqual(result, {"status": "PRINTED", "job_code": job["job_code"],
                                  "filename": "sample.pdf", "selected_pages": 3, "copies": 2})
        self.assertFalse(path.exists())
        _, body, _ = self.request("/api/status/" + job["job_id"])
        self.assertEqual((json.loads(body)["status"], json.loads(body)["pin"]), ("PRINTED", None))
        code, error = self.post_json("/api/kiosk/release", {"pin": unlocked["pin"]})
        self.assertEqual((code, error["detail"]), (409, "PIN already used — replay blocked"))

    def test_admin_approve_print_now_wipes_file(self):
        _, job = self.upload(pages=3)
        with database.connect() as connection:
            path = Path(connection.execute("SELECT file_path FROM jobs WHERE id = ?", (job["job_id"],)).fetchone()[0])
        code, result = self.approve(job, {"utr": "998877665544", "print_now": True})
        self.assertEqual(code, 200)
        self.assertEqual(result["status"], "PRINTED")
        self.assertEqual(result["job_code"], job["job_code"])
        self.assertFalse(path.exists())
        with database.connect() as connection:
            self.assertEqual(connection.execute("SELECT status FROM jobs WHERE id = ?", (job["job_id"],)).fetchone()[0], "PRINTED")
            self.assertEqual(connection.execute("SELECT job_id FROM used_utrs WHERE utr = '998877665544'").fetchone()[0], job["job_id"])

    def test_pages_assets_and_kiosk_qr(self):
        for path, script in (("/", "student.js"), ("/kiosk", "kiosk.js"), ("/admin", "admin.js")):
            with self.subTest(path=path):
                code, body, headers = self.request(path)
                self.assertEqual((code, headers.get_content_type()), (200, "text/html"))
                self.assertIn(f'/assets/{script}'.encode(), body)
                self.assertEqual(self.request(f"/assets/{script}")[0], 200)
        code, body, headers = self.request("/api/kiosk/qr")
        self.assertEqual((code, headers.get_content_type()), (200, "image/png"))
        with Image.open(BytesIO(body)) as image:
            image.verify()

    def test_kiosk_invalid_unpaid_and_concurrent_releases(self):
        self.assertEqual(self.post_json("/api/kiosk/release", {"pin": "0000"})[0], 404)
        _, job = self.upload(pages=2)
        with database.connect() as connection:
            connection.execute("UPDATE jobs SET pin = '1234' WHERE id = ?", (job["job_id"],))
        self.assertEqual(self.post_json("/api/kiosk/release", {"pin": "1234"})[0], 400)
        _, unlocked = self.approve(job)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.post_json("/api/kiosk/release", {"pin": unlocked["pin"]}), range(2)))
        self.assertEqual(sorted(code for code, _ in results), [200, 409])

    def test_kiosk_prioritizes_active_paid_pin(self):
        _, old = self.upload(pages=1)
        _, active = self.upload(pages=1)
        with database.connect() as connection:
            connection.execute("UPDATE jobs SET pin = '0123', status = 'PRINTED', paid_at = '2030-01-01' WHERE id = ?", (old["job_id"],))
            connection.execute("UPDATE jobs SET pin = '0123', status = 'PAID', paid_at = CURRENT_TIMESTAMP WHERE id = ?", (active["job_id"],))
        code, result = self.post_json("/api/kiosk/release", {"pin": "0123"})
        self.assertEqual((code, result["job_code"]), (200, active["job_code"]))


    def upload_many(self, items, **fields):
        """V2 repeated-file form helper; legacy upload helper stays unchanged."""
        boundary = uuid4().hex
        body = bytearray()
        for name, value in fields.items():
            body.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
                         f'\r\n\r\n{value}\r\n').encode())
        for filename, content, content_type in items:
            body.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="files"; '
                         f'filename="{filename}"\r\nContent-Type: {content_type}\r\n\r\n').encode())
            body.extend(content)
            body.extend(b"\r\n")
        body.extend(f"--{boundary}--\r\n".encode())
        code, payload, _ = self.request("/api/upload", bytes(body),
                                       {"Content-Type": f"multipart/form-data; boundary={boundary}"})
        return code, json.loads(payload)

    @staticmethod
    def labeled_pdf(labels):
        with fitz.open() as document:
            for label in labels:
                document.new_page().insert_text((72, 72), label)
            return document.tobytes()

    def test_v2_multiple_pdfs_merge_in_order_and_bill_once(self):
        items = [("first.pdf", self.labeled_pdf(["A1", "A2"]), "application/pdf"),
                 ("second.pdf", self.labeled_pdf(["B1", "B2", "B3"]), "application/pdf")]
        code, result = self.upload_many(items, copies=2)
        self.assertEqual(code, 200)
        self.assertEqual((result["file_count"], result["selected_pages"], result["amount"]), (2, 5, 20.0))
        self.assertEqual(result["original_filenames"], ["first.pdf", "second.pdf"])
        self.assertEqual(result["merged_filename"], "combined-print.pdf")
        with database.connect() as connection:
            job = connection.execute("SELECT * FROM jobs WHERE id = ?", (result["job_id"],)).fetchone()
            self.assertEqual((job["total_pages"], job["copies"]), (5, 2))
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 1)
        with fitz.open(job["file_path"]) as document:
            self.assertEqual([page.get_text().strip() for page in document], ["A1", "A2", "B1", "B2", "B3"])
        self.assertEqual(self.request("/api/qr/" + result["job_id"])[0], 200)
        code, second = self.upload_many(items, copies=2)
        self.assertEqual((code, second["amount"]), (200, 20.01))

    def test_v2_mixed_pdf_and_images_use_a4_and_combined_ranges(self):
        items = [("notes.pdf", self.labeled_pdf(["Page 1", "Page 2"]), "application/pdf")]
        for name, size, format_name, mime in (("wide.png", (800, 200), "PNG", "image/png"),
                                             ("portrait.jpg", (200, 700), "JPEG", "image/jpeg"),
                                             ("photo.webp", (400, 300), "WEBP", "image/webp")):
            content = BytesIO()
            with Image.new("RGB", size, "blue") as image:
                image.save(content, format=format_name)
            items.append((name, content.getvalue(), mime))
        code, result = self.upload_many(items, copies=2, page_range="2-5", duplex="true")
        self.assertEqual(code, 200)
        self.assertEqual((result["file_count"], result["selected_pages"], result["amount"]), (4, 4, 16.0))
        with database.connect() as connection:
            job = connection.execute("SELECT * FROM jobs WHERE id = ?", (result["job_id"],)).fetchone()
        self.assertEqual(job["total_pages"], 5)
        with fitz.open(job["file_path"]) as document:
            self.assertEqual(document.page_count, 5)
            for page, ratio in zip(list(document)[2:], (4.0, 200 / 700, 400 / 300)):
                self.assertAlmostEqual(page.rect.width, 595.276, places=2)
                self.assertAlmostEqual(page.rect.height, 841.89, places=2)
                images = page.get_images()
                self.assertEqual(len(images), 1)
                rect = page.get_image_rects(images[0][0])[0]
                self.assertGreaterEqual(rect.x0, 35.9)
                self.assertGreaterEqual(rect.y0, 35.9)
                self.assertLessEqual(rect.x1, page.rect.width - 35.9)
                self.assertLessEqual(rect.y1, page.rect.height - 35.9)
                self.assertAlmostEqual(rect.width / rect.height, ratio, places=3)

    def test_v2_invalid_batch_is_rejected_without_orphans(self):
        before = set(main.PRINT_DIR.iterdir())
        valid = ("good.pdf", self.labeled_pdf(["Valid"]), "application/pdf")
        for bad in (("unsupported.txt", b"text", "text/plain"),
                    ("broken.png", b"corrupt image", "image/png"),
                    ("broken.jpg", b"corrupt image", "image/jpeg"),
                    ("broken.pdf", b"not a PDF", "application/pdf")):
            with self.subTest(filename=bad[0]):
                self.assertEqual(self.upload_many([valid, bad])[0], 400)
        self.assertEqual(set(main.PRINT_DIR.iterdir()), before)
        with database.connect() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
