# Personal Finance Tracker (starter)

A private Flask web app with Google sign-in, manual income/expense entry, standardized CSV import, and Google Sheets storage. This is an MVP, not a full banking/accounting system. No real bank data should be uploaded until login and storage permissions are verified.

## 1. Google Sheet
Create a Google spreadsheet named `Personal_Finance_Database`. Rename its first tab **Transactions**. Put this exact header in row 1:

`id,date,type,category,description,amount,account,fingerprint,created_at`

Copy its spreadsheet ID from the URL (between `/d/` and `/edit`).

## 2. Google Cloud setup
Create a project and enable **Google Sheets API**. Create a **service account** and generate a JSON key. Share only the spreadsheet with the service-account email as **Editor**. Keep the key private. Copy the entire JSON key content into the Render environment variable `GOOGLE_SERVICE_ACCOUNT_JSON` (one-line JSON is fine). Do not commit the JSON file to GitHub.

Configure Google OAuth consent screen (External, Testing is fine initially; add your own Gmail as a test user). Create OAuth client credentials of type **Web application**. Add authorized redirect URI `https://YOUR-RENDER-URL.onrender.com/auth/callback`. For local testing add `http://localhost:5000/auth/callback`. If Google requires publishing/verification for ongoing use, review the consent-screen requirements before proceeding.

## 3. Deploy on Render
Push this project's contents to your **private** GitHub repository. In Render create a **Blueprint** from the repo using `render.yaml`, or create a Python Web Service manually with build command `pip install -r requirements.txt` and start command `gunicorn --bind 0.0.0.0:$PORT app:app`. Choose the **Free** instance.

Set Render environment variables:
- `FLASK_SECRET_KEY`: long random secret (Render blueprint can generate it)
- `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`: from Google OAuth web client
- `ALLOWED_EMAIL`: your personal Gmail, lowercase
- `GOOGLE_SERVICE_ACCOUNT_JSON`: full service account JSON key (secret)
- `SPREADSHEET_ID`: Google spreadsheet ID
- `BASE_URL`: exact HTTPS Render URL, no trailing slash
- `COOKIE_SECURE=true`

Deploy. Sign in only with your allowed Google account. First test with a fake transaction. **Do not** put credentials in the repository or in the sheet.

## 4. Local test (optional)
Create a Python virtual environment; `pip install -r requirements.txt`. Set variables from `.env.example` in your shell (the app does not auto-load `.env`). Use `BASE_URL=http://localhost:5000` and `COOKIE_SECURE=false`. Run `python app.py`.

## CSV example
```csv
date,type,category,description,amount,account
2026-12-02,Expense,Food,Lunch,250,SBI
2026-12-02,Income,Salary,Monthly salary,50000,SBI
```

## Limitations / next milestones
- Only standardized CSV is supported in this starter, not direct bank-specific Excel/CSV mapping yet.
- No preview or edit/delete workflow yet. Duplicate matching may skip genuinely distinct identical transactions; review imports.
- Income minus expenses is net cash flow, **not** bank balance. Transfers and opening balances are not yet implemented.
- Google Sheets is not a transactional database; concurrent edits/imports can race. Keep periodic backups.
- Render free instances sleep when idle and have ephemeral disks; no data is stored locally by this app.
- Review OAuth testing-mode limitations, free-tier quotas, and Google Cloud billing settings before using real financial data.
