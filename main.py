"""Zero-login PDF upload and UPI payment preparation API."""

import asyncio
from contextlib import asynccontextmanager, suppress
from decimal import Decimal
from io import BytesIO
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
from typing import Literal
from urllib.parse import quote, urlencode
from uuid import UUID, uuid4

from fastapi import Body, Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import qrcode

from billing import allocate_amount, count_pdf_pages, merge_uploaded_files, parse_page_range
from database import connect, init_db
from printer import execute_silent_print


PRINT_DIR = Path(__file__).resolve().parent / "tmp_prints"
UI_DIR = Path(__file__).resolve().parent / "stitch_instant_xerox_printing_system"
logger = logging.getLogger(__name__)


def expire_waiting_jobs():
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        expired = connection.execute("""
            SELECT id, file_path FROM jobs
            WHERE status = 'WAITING_PAYMENT'
              AND julianday(created_at) < julianday('now', '-15 minutes')
        """).fetchall()
        for job in expired:
            try:
                Path(job["file_path"]).unlink(missing_ok=True)
            except OSError:
                logger.exception("Unable to delete expired PDF for job %s", job["id"])
                continue
            connection.execute(
                "UPDATE jobs SET status = 'EXPIRED' WHERE id = ?", (job["id"],)
            )


async def cleanup_loop():
    while True:
        try:
            await asyncio.to_thread(expire_waiting_jobs)
        except Exception:
            logger.exception("Print cleanup failed; retrying on the next cycle")
        await asyncio.sleep(5 * 60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    PRINT_DIR.mkdir(parents=True, exist_ok=True)
    init_db()
    task = asyncio.create_task(cleanup_loop())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Instant Xerox", lifespan=lifespan)
app.mount("/assets", StaticFiles(directory=UI_DIR / "assets"), name="assets")


@app.get("/", include_in_schema=False)
def student_page():
    return FileResponse(UI_DIR / "student_upload_pay" / "code.html")


@app.get("/kiosk", include_in_schema=False)
def kiosk_page():
    return FileResponse(UI_DIR / "library_pc_kiosk" / "code.html")


@app.get("/admin", include_in_schema=False)
def admin_page():
    return FileResponse(UI_DIR / "attendant_admin_dashboard" / "code.html")


def get_upi_settings(connection) -> dict:
    return dict(connection.execute("SELECT key, value FROM settings WHERE key IN ('upi_vpa', 'upi_name')"))


def upi_uri(job) -> str:
    with connect() as connection:
        settings = get_upi_settings(connection)
    return "upi://pay?" + urlencode({
        "pa": settings["upi_vpa"],
        "pn": settings["upi_name"],
        "am": f"{job['amount']:.2f}",
        "cu": "INR",
        "tn": f"Print-{job['job_code']}",
    }, safe="@", quote_via=quote)


def get_job(job_id: UUID):
    with connect() as connection:
        job = connection.execute("SELECT * FROM jobs WHERE id = ?", (str(job_id),)).fetchone()
    if job is None:
        raise HTTPException(404, "Print job not found.")
    return job


def allocate_job_code(connection) -> str:
    used = {row[0] for row in connection.execute("SELECT job_code FROM jobs")}
    available = [f"{number:04d}" for number in range(10000) if f"{number:04d}" not in used]
    if not available:
        raise HTTPException(503, "All four-digit job codes are allocated.")
    return secrets.choice(available)


async def page_range_form(request: Request, page_range: str = Form("all")) -> str:
    # FastAPI substitutes defaults for empty form strings; reject an explicitly
    # empty selection instead of silently billing for every page.
    if (await request.form()).get("page_range") == "":
        raise HTTPException(400, "Page range cannot be empty.")
    return page_range


@app.post("/api/upload")
def upload(
    file: UploadFile | None = File(None),
    files: list[UploadFile] | None = File(None),
    copies: int = Form(1, ge=1),
    page_range: str = Depends(page_range_form),
    duplex: bool = Form(False),
):
    job_id = str(uuid4())
    path = PRINT_DIR / f"{job_id}.pdf"
    uploads = ([file] if file is not None else []) + (files or [])
    if not uploads:
        raise HTTPException(422, "Provide at least one PDF or image in file or files.")
    try:
        filenames = merge_uploaded_files(uploads, path)
        merged_filename = filenames[0] if len(filenames) == 1 and Path(filenames[0]).suffix.lower() == ".pdf" else "combined-print.pdf"
        total_pages = count_pdf_pages(path)
        selected_pages = parse_page_range(page_range, total_pages)
        with connect() as connection:
            # Serialize the read/allocate/insert operation across threads and workers.
            connection.execute("BEGIN IMMEDIATE")
            amount = allocate_amount(connection, selected_pages, copies)
            job_code = allocate_job_code(connection)
            mode = connection.execute(
                "SELECT value FROM settings WHERE key = 'verification_mode'"
            ).fetchone()[0]
            connection.execute("""
                INSERT INTO jobs (
                    id, job_code, filename, file_path, total_pages, selected_pages,
                    page_range, copies, duplex, amount, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'WAITING_PAYMENT')
            """, (
                job_id, job_code, merged_filename, str(path),
                total_pages, selected_pages, page_range.strip(), copies, duplex, amount,
            ))
    except Exception:
        path.unlink(missing_ok=True)
        raise
    finally:
        for upload in uploads:
            upload.file.close()
    return {
        "job_id": job_id,
        "job_code": job_code,
        "file_count": len(filenames),
        "merged_filename": merged_filename,
        "original_filenames": filenames,
        "selected_pages": selected_pages,
        "amount": amount,
        "verification_mode": mode,
        "upi_uri": upi_uri({"amount": amount, "job_code": job_code}),
    }


@app.get("/api/qr/{job_id}")
def qr(job_id: UUID):
    job = get_job(job_id)
    if job["status"] != "WAITING_PAYMENT":
        raise HTTPException(409, "This job is no longer awaiting payment.")
    output = BytesIO()
    qrcode.make(upi_uri(job)).save(output, format="PNG")
    return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/status/{job_id}")
def status(job_id: UUID, response: Response):
    job = get_job(job_id)
    response.headers["Cache-Control"] = "no-store"
    return {
        "status": job["status"],
        "amount": job["amount"],
        "job_code": job["job_code"],
        "paid_at": job["paid_at"],
        "pin": job["pin"] if job["status"] == "PAID" else None,
    }


def unlock_job(connection, job_id, utr=None):
    """Allocate payment and PIN inside the caller's BEGIN IMMEDIATE transaction."""
    job = connection.execute("SELECT * FROM jobs WHERE id = ?", (str(job_id),)).fetchone()
    if job is None:
        raise HTTPException(404, "Print job not found.")
    if job["status"] != "WAITING_PAYMENT":
        raise HTTPException(409, "Job is not awaiting payment.")
    utr = (utr.strip() or None) if utr is not None else None
    if utr is not None:
        try:
            connection.execute("INSERT INTO used_utrs(utr, job_id) VALUES (?, ?)", (utr, job["id"]))
        except sqlite3.IntegrityError as error:
            raise HTTPException(409, "Payment/UTR already used") from error
    used = {row[0] for row in connection.execute("SELECT pin FROM jobs WHERE status = 'PAID'")}
    available = [f"{number:04d}" for number in range(10000) if f"{number:04d}" not in used]
    if not available:
        raise HTTPException(503, "All four-digit release PINs are allocated.")
    pin = secrets.choice(available)
    connection.execute("""
        UPDATE jobs SET status = 'PAID', pin = ?, utr = ?, paid_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (pin, utr, job["id"]))
    return {"pin": pin, "job_code": job["job_code"]}


def require_webhook_secret(x_secret: str = Header("")):
    expected = os.getenv("WEBHOOK_SECRET", "instant_xerox_2026")
    if not secrets.compare_digest(x_secret.encode(), expected.encode()):
        raise HTTPException(401, "Invalid webhook secret.")


def require_admin_pass(x_admin_pass: str = Header("")):
    expected = os.getenv("ADMIN_PASS", "admin123")
    if not secrets.compare_digest(x_admin_pass.encode(), expected.encode()):
        raise HTTPException(401, "Invalid admin password.")


class MacroDroidMessage(BaseModel):
    message: str


class VerificationMode(BaseModel):
    mode: Literal["MACRODROID", "MANUAL"]


class UPISettings(BaseModel):
    upi_vpa: str
    upi_name: str


class ManualApproval(BaseModel):
    utr: str | None = None
    print_now: bool = False


class KioskRelease(BaseModel):
    pin: str


def print_and_wipe(connection, job):
    """The caller holds a write lock from lookup through spool acceptance."""
    path = Path(job["file_path"])
    execute_silent_print(path, job["copies"], job["page_range"], bool(job["duplex"]))
    path.unlink(missing_ok=True)
    connection.execute("UPDATE jobs SET status = 'PRINTED' WHERE id = ?", (job["id"],))
    return {"status": "PRINTED", "job_code": job["job_code"], "filename": job["filename"],
            "selected_pages": job["selected_pages"], "copies": job["copies"]}


@app.post("/api/kiosk/release")
def kiosk_release(payload: KioskRelease):
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        job = connection.execute("""
            SELECT * FROM jobs WHERE pin = ?
            ORDER BY CASE WHEN status = 'PAID' THEN 0 ELSE 1 END, paid_at DESC LIMIT 1
        """, (payload.pin,)).fetchone()
        if job is None:
            raise HTTPException(404, "Invalid PIN")
        if job["status"] == "PRINTED":
            raise HTTPException(409, "PIN already used — replay blocked")
        if job["status"] != "PAID":
            raise HTTPException(400, "Payment not verified")
        result = print_and_wipe(connection, job)
    return result


@app.get("/api/kiosk/qr")
def kiosk_qr(request: Request):
    base_url = os.getenv("PUBLIC_BASE_URL") or str(request.base_url).rstrip("/")
    output = BytesIO()
    qrcode.make(base_url).save(output, format="PNG")
    return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/webhook/macrodroid", dependencies=[Depends(require_webhook_secret)])
def macrodroid(payload: MacroDroidMessage):
    amount_match = re.search(
        r"(?:₹|\bRs\.?|\bINR)\s*([0-9]+(?:\.[0-9]{1,2})?)(?![0-9]|[.,][0-9])",
        payload.message, re.IGNORECASE,
    )
    if amount_match is None:
        raise HTTPException(400, "No credited rupee amount found.")
    amount_paise = int(Decimal(amount_match[1]) * 100)
    # Exclude the monetary amount itself from the optional reference search.
    reference_text = payload.message[:amount_match.start()] + " " + payload.message[amount_match.end():]
    utr_match = re.search(r"(?<![\d.])([0-9]{12})(?![\d.])", reference_text)
    utr = utr_match[1] if utr_match else None
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        job = next((row for row in connection.execute(
            "SELECT * FROM jobs WHERE status = 'WAITING_PAYMENT'"
        ) if int(Decimal(str(row["amount"])) * 100) == amount_paise), None)
        if job is None:
            raise HTTPException(404, "No waiting job matches this amount.")
        result = unlock_job(connection, job["id"], utr)
    logger.info("MacroDroid matched job %s amount %.2f; unlocked PIN %s",
                job["job_code"], job["amount"], result["pin"])
    return result


@app.get("/api/admin/jobs", dependencies=[Depends(require_admin_pass)])
def admin_jobs(response: Response):
    with connect() as connection:
        jobs = connection.execute("SELECT * FROM jobs ORDER BY created_at DESC").fetchall()
        totals = connection.execute("""
            SELECT COALESCE(SUM(CASE WHEN status IN ('PAID', 'PRINTED') THEN amount ELSE 0 END), 0)
                       AS today_revenue,
                   COALESCE(SUM(CASE WHEN status = 'PRINTED' THEN selected_pages * copies ELSE 0 END), 0)
                       AS today_pages
            FROM jobs WHERE date(created_at) = date('now')
        """).fetchone()
        mode = connection.execute("SELECT value FROM settings WHERE key = 'verification_mode'").fetchone()[0]
        upi_settings = get_upi_settings(connection)
    response.headers["Cache-Control"] = "no-store"
    return {"jobs": [dict(job) for job in jobs], **dict(totals), "verification_mode": mode, **upi_settings}


@app.post("/api/admin/upi", dependencies=[Depends(require_admin_pass)])
def admin_upi(payload: UPISettings):
    settings = {"upi_vpa": payload.upi_vpa.strip(), "upi_name": payload.upi_name.strip()}
    if "@" not in settings["upi_vpa"] or not settings["upi_name"]:
        raise HTTPException(400, "Enter a non-empty UPI ID containing @ and a non-empty payee name.")
    with connect() as connection:
        connection.executemany("UPDATE settings SET value = ? WHERE key = ?",
                               [(value, key) for key, value in settings.items()])
    return settings


@app.post("/api/admin/mode", dependencies=[Depends(require_admin_pass)])
def admin_mode(payload: VerificationMode):
    with connect() as connection:
        connection.execute("UPDATE settings SET value = ? WHERE key = 'verification_mode'", (payload.mode,))
    return {"verification_mode": payload.mode}


@app.post("/api/admin/approve/{job_id}", dependencies=[Depends(require_admin_pass)])
def admin_approve(job_id: UUID, payload: ManualApproval | None = Body(None)):
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        result = unlock_job(connection, job_id, payload.utr if payload else None)
        if payload and payload.print_now:
            job = connection.execute("SELECT * FROM jobs WHERE id = ?", (str(job_id),)).fetchone()
            result = {**result, **print_and_wipe(connection, job)}
    return result
