# VoiceCart AI

Accessible voice shopping assistant for the local **ElectroMart** dummy store, built with **FastAPI**, **React**, optional **Gemini**, the **Web Speech API**, and **Playwright**. Browser automation is restricted to loopback URLs; no real retailer, payment gateway, or shipment is involved.

## Setup (Windows PowerShell)

1. **Configure environment variables**:
   ```powershell
   Copy-Item .env.example .env
   ```
   Generate two independent session secrets in PowerShell:
   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```
   Put separate generated values in `ADMIN_SESSION_SECRET` and `USER_SESSION_SECRET` in `.env`. Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` there as well; admin passwords must contain 12–1024 characters. The backend provisions the configured admin account with an Argon2 password hash, and changing either credential takes effect after restarting the backend and revokes existing admin sessions. Public admin registration is disabled. Do not use sample values or commit `.env`.

   Both roles use the common login at `http://localhost:5173/`. User registration asks for full name, email, and password. Admins sign in using the configured email and password; admin credentials are not embedded in the frontend. In production, set `VOICECART_ALLOWED_ORIGINS` to the exact comma-separated frontend origins and use HTTPS for secure session cookies.

   Edit `.env` and add your `GEMINI_API_KEY` (optional: without a key, the built-in rule-based NLU fallback handles search, selection, comparison, and delivery extraction).

2. **Install Python dependencies**:
   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
   ```

3. **Install Playwright Chromium (for the dedicated local ElectroMart browser)**:
   ```powershell
   .\.venv\Scripts\playwright.exe install chromium
   ```

4. **Run the FastAPI backend**:
   ```powershell
   $env:PYTHONPATH="backend"
   .\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
   ```

5. **Run ElectroMart** (in a second PowerShell terminal):
   ```powershell
   cd electromart
   npm run dev
   ```
   ElectroMart runs at `http://localhost:5174` and proxies API requests to the local backend.

6. **Run the VoiceCart React frontend** (in a third PowerShell terminal):
   ```powershell
   cd frontend
   npm run dev
   ```
   Open `http://localhost:5173` in Chrome or Edge.

   After sign-in, users reach the existing dashboard at `/shop` and admins reach the product dashboard at `/admin/dashboard`. The existing SQLite database is migrated safely to add separate `users` and `admins` accounts, revocable role-specific auth sessions, and persistent admin registration/login rate limits. Passwords are stored as Argon2 hashes. Existing username-only users can still sign in with their username; new users sign in with email. Product changes remain in the existing catalog, and uploaded images are served by the backend.

Search naturally by voice or text (for example, **“Apple Mack Book”**); similar catalog matches are shown for you to choose. After adding products, say **“Proceed to checkout”** and enter the six customer details on ElectroMart, either manually or by voice. Continue to the separate payment page, explicitly choose a simulated method such as **“Cash on Delivery”**, then say **“Place simulated order”** or use the button. Orders are saved locally and appear under **Orders Dashboard**. No real payment or shipment occurs.

## Run Tests
```powershell
$env:PYTHONPATH="backend"
.\.venv\Scripts\pytest.exe backend\tests -v
```
