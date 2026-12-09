# Instant Xerox

A zero-login library printing kiosk built with Python and FastAPI. Students upload a PDF, pay the exact server-calculated UPI amount, and receive a four-digit PIN to release their print at the library PC. Supports Windows and Linux without a paid payment gateway.

## Features

- Server-side PDF page counting, page ranges, copies, and duplex settings.
- QR payment by downloading the generated PNG or scanning it with another phone.
- Unique paise offsets for pending jobs so payment notifications match the exact upload.
- MacroDroid payment verification or manual attendant approval, with permanent UTR reuse protection.
- Live receiving UPI configuration and an authenticated admin dashboard.
- PIN release, replay protection, silent OS printing, and immediate uploaded-file deletion after spool acceptance.
- Expiration and cleanup of unpaid jobs older than 15 minutes.

## Architecture

| Component | Responsibility |
| --- | --- |
| `main.py` | FastAPI routes, payment verification, kiosk release, and cleanup |
| `database.py` | SQLite WAL storage for jobs, used UTRs, and settings |
| `billing.py` | PyMuPDF page validation and authoritative pricing |
| `printer.py` | Linux CUPS / Windows SumatraPDF spool submission and dry-run support |
| `stitch_instant_xerox_printing_system/` | Student, kiosk, and admin screens with vanilla JavaScript |
| cloudflared | Public HTTPS tunnel to the library PC |

Flow: PDF upload → locked UPI amount and QR → download or scan QR → verified payment → release PIN → OS spool submission → delete uploaded PDF and mark PRINTED.

SQLite amount/PIN allocation and release use write transactions. PRINTED means the spooler accepted the job; physical printer completion is not tracked. Spool submission and SQLite cannot be one atomic operation. MacroDroid trusts authenticated receiving-phone alerts rather than querying the bank. The UI retains its original Tailwind CDN and Google Fonts dependencies.

## Get started

See the [complete startup guide](START_GUIDE.md) for Ubuntu setup, Windows deployment, payment configuration, MacroDroid templates, and the API reference.

On Windows, open PowerShell in the repo folder:

```powershell
.\setup_windows.ps1
.\start_windows.ps1
```

Run [setup_windows.ps1](setup_windows.ps1) once to install dependencies and verify the installation. Run [start_windows.ps1](start_windows.ps1) each morning to open the tunnel and start the server. Python 3.11+ and WinGet are required; setup prints instructions if a prerequisite is missing.

For local development with simulated printing:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
PRINT_DRY_RUN=1 .venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Open `/` for student upload, `/kiosk` for PIN release, `/admin` for the attendant dashboard, and `/docs` for interactive API documentation. Dry-run release still deletes the uploaded PDF and marks the job PRINTED; it never sends a real printer job.

## Student QR payment flow

After upload, the payment card shows the job code, the exact locked payable amount (for example, ₹2.00 or ₹2.01), and the generated payment QR.

1. Tap **Download QR Image** to save `instant-xerox-pay.png`, or scan the displayed QR using another phone.
2. Open **PhonePe, GPay, or BHIM**, choose **Scan QR**, then **Upload from Gallery**, and select the downloaded QR. The downloaded file's location depends on the browser and device; app labels may vary.
3. Pay the **exact amount** shown on the payment card, including any paise offset. Keep the student page open while the attendant verifies the payment in `/admin` or MacroDroid forwards the receiving-phone credit alert.

The page polls `GET /api/status/{job_id}` every two seconds and automatically reveals the four-digit release PIN and paid timestamp when the job becomes PAID. Downloading the QR or completing a payment in the UPI app alone does not unlock the job; backend verification must succeed.

The download button and displayed QR both use `GET /api/qr/{job_id}`. The student screen no longer launches a browser `upi://pay` deep link. The backend still returns `upi_uri` in the upload response for API compatibility and QR generation.

## Configuration

| Variable | Purpose |
| --- | --- |
| `PUBLIC_BASE_URL` | Public HTTPS URL encoded in the kiosk's desk QR; the Windows launcher sets it automatically |
| `WEBHOOK_SECRET` | MacroDroid `X-Secret` header; built-in demo default: `instant_xerox_2026` |
| `ADMIN_PASS` | Admin `X-Admin-Pass` header; built-in demo default: `admin123` |
| `UPI_VPA`, `UPI_NAME` | Initial receiving account settings; explicit startup values override saved settings |
| `PRINTER_NAME` | Optional Linux CUPS destination |
| `SUMATRA_PDF_PATH` | Optional Windows SumatraPDF executable path; the Windows launcher discovers it |
| `PRINT_DRY_RUN` | Set to `1` to simulate spool submission |

Set your own admin password and webhook secret before exposing a live installation. Configure a real merchant UPI ID and payee name in `/admin`; repository values such as `library@bank` and `COLLEGE_UPI@bank` are placeholders. Live UPI changes are saved in SQLite without restarting the server.

Local databases, uploaded documents, virtual environments, `.env`, and logs are excluded by `.gitignore`. No real account or payment data is required to run the automated tests. The original hackathon build plan is historical planning material; implemented routes and supported payment modes are documented in [START_GUIDE.md](START_GUIDE.md).

## Tests

```sh
.venv/bin/python -m unittest discover -s tests -v
```

The 29 tests use generated PDFs, disposable storage, dry-run printing, and mocked OS commands. They cover billing, concurrent allocation and release, payment authentication, UTR reuse, live UPI settings, QR codes, UI routes, print failure rollback, and file cleanup.
