# Windows Library PC One-Click Deploy

Copy the entire repo to the Windows 10/11 library PC and open PowerShell in that folder. Use these two commands:

```powershell
.\setup_windows.ps1
.\start_windows.ps1
```

Run **setup once**. It checks Python 3.11+, installs SumatraPDF and cloudflared through WinGet, creates the Windows virtual environment, installs dependencies, and runs the test suite with printing disabled. If Python is missing, it prints the install command to run before retrying. WinGet requires Microsoft's App Installer; Windows may show an installer permission prompt.

Run **start every morning** and keep its window open. It discovers SumatraPDF, opens the tunnel, sets the public URL, and runs Uvicorn. Open the printed local kiosk URL on the library PC (F11 for fullscreen). Open `/admin` to set the receiving UPI ID and payee name. Printing uses the PC's configured default Windows printer.

The terminal also prints the public student, kiosk, admin, and MacroDroid webhook URLs. The temporary Cloudflare URL changes each run: update the MacroDroid HTTP action to the newly printed webhook URL and use the live kiosk QR for student uploads. Use `X-Secret` with the configured `WEBHOOK_SECRET` (default `instant_xerox_2026`). The default admin password is `admin123`; an `ADMIN_PASS` environment variable overrides it.

If PowerShell blocks downloaded scripts, unblock these two files and, if needed, allow scripts **for the current PowerShell session only**:

```powershell
Unblock-File .\setup_windows.ps1, .\start_windows.ps1
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Then run the two deployment commands above. No virtual-environment activation or AI agent is required. Press Ctrl+C when closing for the day; the script stops its tunnel too. Python backend files are unchanged.

## Ubuntu Hackathon Startup (From Scratch)

Use Ubuntu 24.04+ with Python 3.11 or newer. In a terminal on the demo laptop, install Python tools, CUPS, and the PDF printer:

```bash
cd '/path/to/instant xerox'
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip cups cups-client printer-driver-cups-pdf curl ca-certificates
sudo systemctl enable --now cups
lpstat -p
python3 --version
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
```

`lpstat -p` should list a `PDF` or `CUPS-PDF` queue. The backend automatically selects either when there is no system default printer. If the queue is absent, check Ubuntu's Printers settings before the live demo. To use another installed queue, set `PRINTER_NAME` to its exact name from `lpstat -p`.

Install cloudflared using [Cloudflare's official Debian/Ubuntu package repository](https://pkg.cloudflare.com/index.html):

```bash
sudo mkdir -p --mode=0755 /usr/share/keyrings
curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
echo 'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main' | sudo tee /etc/apt/sources.list.d/cloudflared.list
sudo apt-get update
sudo apt-get install -y cloudflared
cloudflared tunnel --url http://localhost:8000
```

Leave that terminal running. Copy the displayed `https://...trycloudflare.com` URL. In a **second terminal**, start the backend with that exact URL (no trailing slash):

```bash
cd '/path/to/instant xerox'
unset PRINT_DRY_RUN
PUBLIC_BASE_URL='https://REPLACE-WITH-YOUR-TUNNEL.trycloudflare.com' \
WEBHOOK_SECRET='instant_xerox_2026' \
ADMIN_PASS='admin123' \
.venv/bin/python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

The two example credentials match the backend defaults; if you choose different values, use them in MacroDroid and the admin sign-in too. Open `http://localhost:8000/kiosk` on the PC, press F11, and scan its desk QR with a phone. Keep both terminals open. Each new tunnel URL must also be copied into the next backend startup and the MacroDroid HTTP action.

## URLs & API Reference

Paths below are verified against the route decorators and request models in `main.py`. On the PC, prefix them with `http://localhost:8000`. On phones/MacroDroid, use the current public HTTPS tunnel URL.

| Method | Path | Purpose / input |
| --- | --- | --- |
| GET | `/` | Student PDF upload, payment QR, and release PIN |
| GET | `/kiosk` | PC desk QR and PIN keypad |
| GET | `/admin` | Attendant dashboard; password saved in browser `sessionStorage` |
| GET | `/docs` | Interactive FastAPI API documentation |
| POST | `/api/upload` | Multipart form: `file` (PDF), `copies` (default 1), `page_range` (default `all`), `duplex` (default false). Returns `job_id`, `job_code`, `selected_pages`, exact `amount`, `verification_mode`, `upi_uri`. |
| GET | `/api/qr/{job_id}` | Payment QR PNG using current receiving UPI settings; only for WAITING_PAYMENT jobs |
| GET | `/api/status/{job_id}` | `status`, `amount`, `job_code`, `paid_at`, `pin`; PIN is null unless PAID |
| POST | `/api/webhook/macrodroid` | Header `X-Secret`; JSON `{"message":"Received Rs. 10.01 UTR 123456789012"}`. Matches exact amount and returns `pin`, `job_code`. |
| POST | `/api/kiosk/release` | JSON `{"pin":"0123"}`. Submits the print and deletes the uploaded file; returns PRINTED details. Reused printed PIN: 409. |
| GET | `/api/kiosk/qr` | Desk QR PNG pointing to `PUBLIC_BASE_URL` (or request base URL) |
| GET | `/api/admin/jobs` | Header `X-Admin-Pass`; all jobs, today's revenue/pages, `verification_mode`, `upi_vpa`, `upi_name` |
| POST | `/api/admin/mode` | Header `X-Admin-Pass`; JSON `{"mode":"MACRODROID"}` or `{"mode":"MANUAL"}` |
| POST | `/api/admin/upi` | Header `X-Admin-Pass`; JSON `{"upi_vpa":"library@bank","upi_name":"Library Name"}`. Trims and saves both fields. Empty fields or missing `@`: 400. |
| POST | `/api/admin/approve/{job_id}` | Header `X-Admin-Pass`; optional JSON `{"utr":null,"print_now":false}`. Unlocks PIN; `print_now:true` also prints and deletes the PDF. |

All admin API routes require `X-Admin-Pass` matching `ADMIN_PASS`. The webhook requires `X-Secret` matching `WEBHOOK_SECRET`; invalid credentials return 401. Students and the kiosk do not log in. API timestamps and dashboard day totals use UTC. The `/assets/` mount serves the local UI scripts and CSS.

## Live UPI & MacroDroid Setup

### Receiving account

Open `/admin`, sign in using `ADMIN_PASS`, and use **Receiving UPI Settings** to save the library's **Merchant UPI ID** and **Payee Name**. Changes apply without restarting Uvicorn; subsequent uploads and newly generated payment QRs use the saved values. Explicit `UPI_VPA`/`UPI_NAME` environment variables override their corresponding saved values at the next startup.

Use an enabled merchant VPA for web intents. Personal IDs, including personal `@upi` IDs, can fail app/web payment intents even when manually entered transfers work. The suffix alone does not establish merchant eligibility. [Google's integration requirements](https://developers.google.com/pay/india/api/web/getting-started) specify a merchant VPA with push payments enabled. Test the library's actual merchant ID on the intended receiving/payment apps before the demo.

Select **MacroDroid Auto-Verify** on the dashboard. Install MacroDroid on the **receiving account's Android phone**, not the student's phone. Enable the notification/SMS permissions needed for the chosen trigger and allow unrestricted background battery use.

### Option A: UPI app credit notifications

Create a macro with these settings:

1. **Trigger:** Notification Received. Select only the receiving UPI/business app. Filter for that app's actual **incoming payment** phrase, such as `received` (case-insensitive); exclude sent/debited and promotional notifications. Grant MacroDroid notification access when Android requests it.
2. **Action:** HTTP Request. Method **POST**. URL: `https://YOUR-CURRENT-TUNNEL.trycloudflare.com/api/webhook/macrodroid`.
3. **Headers:** `Content-Type: application/json` and `X-Secret: instant_xerox_2026` (or the exact `WEBHOOK_SECRET` used to start Uvicorn).
4. **Body / content type:** JSON (`application/json`). Use the Magic Text picker for Notification Title and Notification Text so the body template is:

```json
{"message": "[not_title] [notification]"}
```

### Option B: Bank credit SMS

Create an alternative macro with these settings:

1. **Trigger:** SMS Received. Restrict the sender to the receiving bank's SMS sender and filter for its actual credit phrase (for example, `credited`); do not forward debits, OTPs, balance enquiries, or unrelated messages. Grant the required Android SMS permission.
2. **Action:** HTTP Request. Method **POST**. URL: `https://YOUR-CURRENT-TUNNEL.trycloudflare.com/api/webhook/macrodroid`.
3. **Headers:** `Content-Type: application/json` and `X-Secret: instant_xerox_2026` (or your configured secret).
4. **Body:** use the SMS Message Magic Text token:

```json
{"message": "[sms_message]"}
```

Use one notification source per incoming payment so the same credit is not sent twice. Inspect a real received alert and test the macro's HTTP response: it should be 200 with `pin` and `job_code`. The expanded body must remain valid JSON; escape quotes/newlines if they occur in the alert. Supported amount examples are `₹10.01`, `Rs. 10.01`, `INR 10.01`, and `Rs 10`; optional standalone 12-digit references are recorded as UTRs and permanently rejected on reuse. Messages with multiple currency amounts use the **first matched amount**, so forward the credited amount before any balance text.

The webhook trusts its authenticated incoming message; it does not query a bank. Keep filtering on the receiving phone specific to actual credit alerts. The exact payable amount includes paise offsets (e.g. ₹10.00 vs ₹10.01); do not round it. MANUAL mode remains available for an attendant to check the incoming payment and approve the job.

## Verification Cheat Sheet

Run the complete automated suite from the repo directory (its print tests use dry-run mode):

```bash
.venv/bin/python -m unittest discover -s tests -v
```

For a **demo-only webhook test**, first upload a PDF through `/`, note the exact locked total, and leave it WAITING_PAYMENT. In a third terminal, substitute that amount below and a fresh 12-digit reference:

```bash
curl --fail-with-body -X POST 'http://localhost:8000/api/webhook/macrodroid' \
  -H 'Content-Type: application/json' \
  -H 'X-Secret: instant_xerox_2026' \
  --data '{"message":"Received Rs. 10.01 UTR 123456789012"}'
```

Use your configured secret if different. This command simulates a bank alert and **marks the matching job paid without transferring money**. For an end-to-end phone check, replace localhost with the current public HTTPS URL. A 404 means no waiting job matches that exact amount; 409 means that UTR was already used; 401 means the secret differs; 400 means the message has no supported amount. The student page should show the release PIN within the next two-second poll.

Enter the PIN at `/kiosk`. After success, inspect both locations:

```bash
ls ~/PDF
ls tmp_prints
```

For the Ubuntu PDF printer, `~/PDF` normally contains the generated output PDF (check the CUPS-PDF queue configuration if it uses another directory). The released job's UUID input PDF must disappear from `tmp_prints`; other pending jobs may still be present. Trying the same printed PIN again returns 409. PRINTED means the OS spooler accepted the job, not that physical paper has finished printing. Dry-run mode also deletes inputs but does not produce a PDF/printer output.
