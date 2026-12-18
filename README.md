<h1 align="center">Instant Xerox</h1>
<p align="center"><strong>Zero-login campus printing on the library PC you already have.</strong></p>

<p align="center">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-API-009688?style=flat-square&amp;logo=fastapi&amp;logoColor=white">
  <img alt="SQLite WAL" src="https://img.shields.io/badge/SQLite-WAL-145A83?style=flat-square&amp;logo=sqlite&amp;logoColor=white">
  <img alt="PyMuPDF" src="https://img.shields.io/badge/PyMuPDF-PDF%20engine-4F46E5?style=flat-square">
  <img alt="Razorpay integration proposed" src="https://img.shields.io/badge/Razorpay-proposed-2563EB?style=flat-square">
  <img alt="32 tests passed" src="https://img.shields.io/badge/tests-32%20passed-15803D?style=flat-square">
  <img alt="License unspecified" src="https://img.shields.io/badge/license-unspecified-64748B?style=flat-square">
</p>

<p align="center">
  <a href="docs/media/instant-xerox-demo.mp4"><img src="docs/media/instant-xerox-demo.gif" width="920" alt="Instant Xerox demo showing file preview, the proposed Razorpay flow, PIN release, file deletion and replay protection"></a>
</p>

<p align="center"><a href="docs/media/instant-xerox-demo.mp4">Watch the 25-second demo with sound</a> · <a href="START_GUIDE.md">Deployment guide</a></p>

## How it works

Scan the desk QR, queue your PDFs and images, and preview each original in the browser. Review the page range and copies, accept the responsibility notice, and upload. FastAPI merges the files and calculates the bill from the resulting PDF at a base rate of **₹2 per selected page side per copy**. Once payment is verified, the student screen reveals a **four-digit PIN**. Enter it at `/kiosk` to release the print job.

## Architecture flow

Solid arrows show the current print pipeline. The dotted payment path is the proposed Razorpay integration.

```mermaid
flowchart LR
    Phone["Student phone<br/>Scan · preview · upload"] --> Tunnel["Cloudflare Tunnel<br/>HTTPS"]
    Tunnel --> API["FastAPI + PyMuPDF<br/>Merge and price"]
    API --> DB["SQLite WAL<br/>Job and payment state"]
    API -.->|Create and link a fixed QR| Gateway["Razorpay<br/>Proposed"]
    Phone -.->|Pay the job QR| Gateway
    Gateway -.->|Signed HTTPS webhook| Verify["Verify capture<br/>Match job and amount"]
    Verify -.->|Unlock once| DB
    DB --> PIN["4-digit release PIN"]
    PIN --> Kiosk["/kiosk"]
    Kiosk --> Spool["OS spooler<br/>CUPS or SumatraPDF"]
    Spool --> Wipe["Delete uploaded PDF"]
```

### Razorpay unattended payment design

1. Create a single-use, fixed-amount Razorpay QR and store its provider ID against the print job.
2. After the student pays, verify the signature on the raw HTTPS webhook body. Reconcile QR credits via `qr_code.credited` and linked payment captures via `payment.captured`.
3. Match the captured payment and INR amount to the waiting job. Process it once, mark the job paid, and let the student page reveal the existing release PIN on its next poll.

[Razorpay QR API](https://razorpay.com/docs/api/qr-codes/create) · [QR events](https://razorpay.com/docs/webhooks/qr-codes) · [Payment events](https://razorpay.com/docs/webhooks/payments) · [Signature validation](https://razorpay.com/docs/webhooks/validate-test)

## Key features

| Feature | What you get |
| --- | --- |
| **Zero student logins** | The desk QR opens the student app directly in a browser. |
| **Multi-file PDF and image merging** | PDFs, JPEGs, PNGs, and WebP images become one ordered print job with one server-calculated bill. |
| **Pre-payment preview** | Preview files locally, remove any item, and confirm your print settings and responsibility before uploading. |
| **Razorpay webhook verification** | Proposed fixed-amount QR and signed capture flow for unattended payment. |
| **Four-digit PIN release** | A verified job waits for its code at the library kiosk. |
| **HTTP 409 replay protection** | Releasing the same printed job again is blocked. |
| **Automatic document cleanup** | The uploaded PDF is deleted after spool acceptance. Unpaid files become eligible for cleanup after 15 minutes. Job metadata stays in SQLite. |
| **Windows and Linux printing** | Silent submission through SumatraPDF on Windows or CUPS on Linux. |

## Tech stack and project structure

| Path | Role |
| --- | --- |
| [main.py](main.py) | FastAPI routes for upload, QR, verification, PIN release, and cleanup |
| [billing.py](billing.py) | PyMuPDF and Pillow validation, image conversion, merging, and pricing |
| [database.py](database.py) | SQLite WAL job state, payment references, and configuration |
| [printer.py](printer.py) | Native spooler commands and dry-run support |
| [stitch_instant_xerox_printing_system/](stitch_instant_xerox_printing_system/) | Student, kiosk, and admin interfaces in HTML, CSS, and vanilla JavaScript |
| [tests/](tests/) | Python unittest coverage for the backend and spoolers |

## Quick start

### Windows 10/11

With Python 3.11+ and WinGet installed, run these commands in PowerShell from the repo root.

```powershell
.\setup_windows.ps1
.\start_windows.ps1
```

Run [setup](setup_windows.ps1) once. [Start](start_windows.ps1) launches Uvicorn with a Cloudflare Tunnel and prints the kiosk URL. Set your deployment credentials before starting a public tunnel. See the [deployment guide](START_GUIDE.md).

### Linux and macOS development

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
PRINT_DRY_RUN=1 .venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Open [student upload](http://127.0.0.1:8000/), [kiosk](http://127.0.0.1:8000/kiosk), or [API docs](http://127.0.0.1:8000/docs). Dry-run releases simulate printing and still delete the submitted PDF. For real Linux printing, configure CUPS using the [deployment guide](START_GUIDE.md).

## Environment variables

| Variable | Use | Status |
| --- | --- | --- |
| `PUBLIC_BASE_URL` | Public HTTPS address encoded in the desk QR | Available |
| `ADMIN_PASS` | Password for protected admin requests | Available |
| `WEBHOOK_SECRET` | Shared secret for the current notification callback | Available |
| `UPI_VPA`, `UPI_NAME` | Initial receiving ID and payee name | Available |
| `PRINT_DRY_RUN` | Set to `1` for simulated printing | Available |
| `RAZORPAY_KEY_ID` | Provider API key ID for creating payment QRs | Proposed |
| `RAZORPAY_KEY_SECRET` | Server-side provider API credential | Proposed |
| `RAZORPAY_WEBHOOK_SECRET` | Server-side signing secret for Razorpay webhook verification | Proposed |

## Automated test verification

**32/32 passing.** The suite verifies ordered PDF and image merging, billing, payment state, PIN release, replay rejection, file deletion, and Windows/Linux command construction.

```sh
.venv/bin/python -m unittest discover -s tests -v
```
