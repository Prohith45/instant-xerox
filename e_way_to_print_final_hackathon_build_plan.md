# E-Way to Print: Smart Library Print Bridge (Hackathon Build Plan)

**Event:** PVPSIT Central Library Innovation Hackathon – 2026 (Dec 10, 9:00 AM – 1:00 PM)

**Core Pitch:** Upgrade any existing wired library Xerox machine into a zero-login, scam-proof, self-service smart printer for **₹0 hardware cost**—eliminating WhatsApp Web logins, pendrive viruses, and fake UPI screenshot scams.

## 1. The 3 Selectable Payment Verification Modes

Your `/admin` dashboard includes a **Verification Mode Switch**, allowing college management to choose the exact trade-off between **0% fees**, **full automation**, and **zero-app setup**:

| Mode | How It Works | Fee per ₹10 Xerox | Settlement | Best For | 
| ----- | ----- | ----- | ----- | ----- | 
| **Mode 1: Counter Verify (Manual)** | Student pays Principal's official UPI -> gets 4-digit Job Code -> Attendant checks Soundbox/payment & clicks **Approve** (optional last-4 UTR lock prevents reuse). | **₹0.00 (0%)** | Instant | Immediate college deployment when Principal won't install apps or pay gateway fees. | 
| **Mode 2: MacroDroid Auto-PIN** | Student pays via UPI deep link -> MacroDroid on receiving phone forwards bank/UPI credit alert to FastAPI -> **4-digit PIN unlocks automatically in 2s**. | **₹0.00 (0%)** | Instant | **Best for Hackathon Live Demo** and dedicated library payment phones. | 
| **Mode 3: Razorpay Gateway** | Official Razorpay Checkout modal -> Razorpay fires signed `payment.captured` webhook -> **4-digit PIN unlocks automatically**. | **₹0.24 (2% + 18% GST = 2.36%)** | T+2 Days | Enterprise-grade, 100% bank-reconciled automation with zero phone dependency. | 

### Razorpay Fee Breakdown (Exact Numbers for Judges)

* **Standard Rate:** **2% platform fee + 18% GST = 2.36% total** per successful domestic UPI transaction (bank MDR is ₹0 by RBI mandate, but Razorpay charges a 2% technology/platform fee).

* **On a ₹2 print (1 page):** Razorpay deducts **\~₹0.05** (library gets ₹1.95).

* **On a ₹10 print (5 pages):** Razorpay deducts **₹0.24** (library gets ₹9.76).

* **On ₹10,000 monthly library printing:** Razorpay deducts **₹236**.

* *Pitch Tip:* Tell the judges, *"Management can switch between 0% fee (Counter/MacroDroid) and 2.36% fully automated Razorpay with one click in the Admin panel."*

## 2. System Architecture & Tech Stack

* **Backend:** Python 3 + **FastAPI** + **SQLite** (`jobs.db`) + **PyMuPDF (`fitz`)** for server-side page counting.

* **Frontend:** Lightweight HTML + CSS + Vanilla JS (3 clean routes: `/`, `/kiosk`, `/admin`).

* **Network Bridge:** **Cloudflare Tunnel (`cloudflared`)** — exposes the library PC's port `8000` over HTTPS so students stay on their own 4G/5G without connecting to college Wi-Fi.

* **Silent Print Engine:**

  * **Windows (Library PC):** `SumatraPDF.exe -print-to-default -print-settings "..." file.pdf`

  * **Linux (Demo Laptop):** `lp -n <copies> -P <range> -o sides=<mode> file.pdf` (use `printer-driver-cups-pdf` to simulate a real printer if no physical Xerox is at your table).

## 3. Step-by-Step Build Plan (4-Hour Execution)

### Phase 1: Project Setup & Database (30 mins)

1. Install dependencies:

   ```
   pip install fastapi uvicorn python-multipart pymupdf qrcode
   
   ```

2. Create `jobs.db` (SQLite) with two tables:

   * `jobs`: `id` (UUID), `filename`, `file_path`, `pages`, `copies`, `page_range`, `duplex` (bool), `amount` (float), `pin` (4-digit string, `NULL` until paid), `status` (`WAITING_PAYMENT` | `PAID` | `PRINTED` | `EXPIRED`), `mode`, `created_at`.

   * `used_utrs`: `utr_suffix` (TEXT PRIMARY KEY), `job_id`, `used_at` — permanently blocks students from reusing old transaction IDs.

3. Add a global setting `ACTIVE_MODE` (`COUNTER` | `MACRODROID` | `RAZORPAY`) stored in SQLite or memory, toggleable from `/admin`.

### Phase 2: Backend API & Server-Side Pricing (45 mins)

Build these 5 endpoints in `main.py`:

1. **`POST /upload`**

   * Saves uploaded PDF to `./tmp_prints/{uuid}.pdf`.

   * Reads exact page count server-side using `pymupdf` (`len(fitz.open(path))`).

   * Calculates locked price: `base_price = selected_pages * copies * 2` (₹2/page; switch to ₹1/page for live hackathon demo).

   * If `ACTIVE_MODE == "MACRODROID"`, checks active `WAITING_PAYMENT` jobs for price collisions and adds a unique paise offset (`₹10.01`, `₹10.02`) so incoming alerts match the exact student.

   * Returns `job_id`, `amount`, `upi_uri` (`upi://pay?pa=MERCHANT_VPA&pn=PVPSIT_Library&am=...&cu=INR`), and `active_mode`.

2. **`GET /status/{job_id}`**

   * Polled every 2 seconds by the student's phone.

   * Returns `status` and, **only when `status == "PAID"`**, returns the 4-digit `pin`.

3. **`POST /webhook/macrodroid`** *(Mode 2)*

   * Checks `X-Secret` header against your hardcoded password.

   * Extracts credited rupee amount via regex: `r"(?:Rs\.?|INR|₹)\s*([0-9]+(?:\.[0-9]{1,2})?)"`.

   * Finds matching `WAITING_PAYMENT` job -> generates random unused 4-digit `pin` -> marks `PAID`.

4. **`POST /webhook/razorpay`** *(Mode 3)*

   * Verifies `X-Razorpay-Signature` (HMAC-SHA256) -> extracts `order_id` -> generates 4-digit `pin` -> marks `PAID`.

   * *(For the 4-hour hackathon, you can use Razorpay **Test Mode** keys to demo the official checkout modal cleanly without live KYC).*

5. **`POST /admin/approve`** *(Mode 1)*

   * Attendant clicks **Approve & Print** (optional last-4 UTR check against `used_utrs`).

   * Generates 4-digit `pin` -> marks `PAID` (or directly triggers print).

6. **`POST /kiosk/print`**

   * Accepts 4-digit `pin`.

   * If invalid -> returns `404 Invalid PIN`.

   * If `status == "PRINTED"` -> returns `409 PIN Already Used` (live anti-scam proof).

   * If `status == "PAID"` -> runs silent print via `subprocess.run(...)` -> immediately executes `os.remove(file_path)` -> updates `status = "PRINTED"`.

7. **Auto-Cleanup Loop:** Background `asyncio` task running every 5 minutes to delete any `WAITING_PAYMENT` PDF older than 15 minutes.

### Phase 3: Student Web App (`/`) (45 mins)

Keep it zero-login and mobile-first:

1. **Upload & Configure:** File picker (`.pdf` only), Copies (`+` / `-`), Page Range (`All` or `1-5`), and `1-Sided` / `2-Sided` toggle.

2. **Pay Screen:** Shows locked server-calculated total + big **"Pay ₹X via UPI App"** button (`href="upi://pay?..."`) + fallback QR code (or Razorpay Checkout button when Mode 3 is active).

3. **PIN Screen:** Auto-polls `/status/{job_id}`. The moment payment is verified, the screen turns green and displays the large **4-Digit Release PIN** and timestamp.

### Phase 4: Library Kiosk (`/kiosk`) & Admin Panel (`/admin`) (45 mins)

* **`/kiosk` (Fullscreen `F11` on Library PC):**

  * Clean numeric keypad (0–9, Clear, Print).

  * Shows `"Printing X pages (Y copies)... File securely deleted. Thank you!"` and auto-resets after 4 seconds.

* **`/admin` (Attendant / Management Dashboard):**

  * **Mode Switcher:** Radio buttons for `Counter Verify (0%)` | `MacroDroid Auto (0%)` | `Razorpay (2.36%)`.

  * **Live Revenue Counter:** Total pages printed today + Total ₹ collected.

  * **Live Job Queue:** Table with Job ID, Pages, Amount, Status, and a 1-click **Approve** button.

### Phase 5: MacroDroid & Cloudflare Tunnel Setup (15 mins)

1. **Tunnel:** Run `cloudflared tunnel --url http://localhost:8000` and copy the `https://xxxx.trycloudflare.com` link.

2. **Static Desk QR:** Generate a QR code pointing to `https://xxxx.trycloudflare.com` and print/display it at your hackathon table.

3. **MacroDroid (on your receiving Android phone):**

   * **Trigger:** Notification Received -> select *only* your UPI app (GPay / PhonePe Business / Paytm) -> Text Contains `"Received"`.

   * **Action:** HTTP Request (`POST`) -> `https://xxxx.trycloudflare.com/webhook/macrodroid` -> Header `X-Secret: your_secret` -> Body `{"message": "[notification]"}`.

   * **Battery:** Set MacroDroid to **Unrestricted** in Android App Settings.

## 4. Pre-Hackathon Checklist (Do This Wednesday Night, Dec 9)

* \[ \] **Submit Registration Form** before the Wednesday, Dec 9 deadline.

* \[ \] **Test `upi://pay` deep link** on Android with a Merchant VPA (Paytm/PhonePe Business)—remember GPay blocks web deep links to personal VPAs.

* \[ \] **Test 1 live ₹1 transfer** through MacroDroid so you verify the exact notification string and regex match.

* \[ \] **Test silent printing** (`lp` or `SumatraPDF.exe`) and verify the PDF deletes itself from `./tmp_prints/` immediately after printing.

* \[ \] **Set demo price to ₹1/page** so judges can test a real ₹1 UPI payment live without hesitation.

## 5. 90-Second Winning Pitch Script

1. **The Problem (15s):** *"Students currently log into personal WhatsApp Web on a shared library PC, leave private documents behind, and scam attendants with old UPI screenshots. Replacing the wired Xerox machine costs lakhs. Our software bridge upgrades the existing PC for ₹0."*

2. **Live Zero-Login Print (45s):** Hand a judge a phone -> scan desk QR -> upload a 1-page PDF -> tap Pay (₹1 live UPI) -> MacroDroid catches the credit in 2 seconds -> 4-digit PIN pops up -> judge types PIN on `/kiosk` -> prints silently and auto-wipes the file.

3. **Anti-Scam & Flexibility Proof (30s):** Type the same PIN again to show the red **`PIN Already Used`** block. Then open `/admin` to show the **3-Mode Switch** (0% Counter Verify, 0% MacroDroid Auto, and 2.36% Razorpay) plus live daily revenue tracking.