# MyFinance | Personal Finance Tracker

A private Flask-based personal finance application with Google sign-in, Google Sheets storage, transaction tracking, bank-statement imports, monthly budgets, and a responsive dashboard. Currency: INR.

## Features

- Google OAuth login restricted to addresses in `ALLOWED_EMAILS` (or legacy `ALLOWED_EMAIL`).
- Manual transactions: Income, Expense, Investment, Transfer, Investment Redemption, Refund.
- Dynamic subcategory selection and **Kotak** as the default account (editable).
- Sortable and searchable transaction tables, newest transaction date first by default.
- Edit or delete existing transactions; edit preserves the transaction ID.
- Batch entry of up to **100 transactions** per submission, with duplicate-retry protection.
- CSV, XLS, XLSX statement import with preview and duplicate checks; review classifications before confirming.
- Account opening balances with an effective date and recorded cash-movement breakdown.
- Monthly budgets stored in Google Sheets, shared across devices after refresh.
- Dashboard cash movement, investment contributions, category chart with transaction-type filter, and scrollable transaction tables (400px dashboard; 600px Transactions page).

## Project layout

| Path | Purpose |
|---|---|
| `app.py` | Flask application, authentication, validation, Google Sheets operations |
| `templates/index.html` | Dashboard and transaction-management UI |
| `templates/login.html` | Google sign-in page |
| `statement_parser.py` | CSV/Excel statement parsing |
| `requirements.txt` | Python dependencies |

## Google Sheets setup

Create a spreadsheet (for example, `Personal_Finance_Database`) and share it with the service-account email as **Editor**.

**Transactions** tab, row 1 (exact order):

`id,date,type,category,description,amount,account,fingerprint,created_at`

The app also uses these tabs and headers:

- **Accounts:** `account,opening_balance,as_of_date`
- **Budgets:** `month,amount,currency`

Back up existing sheets before changing headers or importing data. The application may create the Accounts and Budgets tabs if missing.

## Google Cloud configuration

1. Enable the Google Sheets API.
2. Create a service account, download its JSON key securely, and share only the spreadsheet with its email.
3. Configure a Google OAuth **Web application** client and an authorized consent screen.
4. Register the exact callback URLs needed for your environments:
   - Local: `http://localhost:5000/auth/callback`
   - Render: `https://myfinance-prathamesh.onrender.com/auth/callback`
5. Ensure the client ID configured in each environment matches the OAuth client containing its redirect URI.

Do not commit service-account keys, `.env`, or OAuth client secrets to Git.

## Environment variables

| Variable | Purpose |
|---|---|
| `FLASK_SECRET_KEY` | Strong, stable session-signing secret |
| `GOOGLE_CLIENT_ID` | Google OAuth web-client ID |
| `GOOGLE_CLIENT_SECRET` | Google OAuth client secret |
| `ALLOWED_EMAILS` | Comma-separated authorized Gmail addresses |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | Full JSON service-account credentials |
| `SPREADSHEET_ID` | Google spreadsheet ID |
| `BASE_URL` | `http://localhost:5000` locally or the exact Render HTTPS origin |
| `COOKIE_SECURE` | `false` locally over HTTP; `true` on Render HTTPS |

`ALLOWED_EMAIL` is supported as a legacy fallback. The current app reads environment variables directly; it does not automatically load a `.env` file.

## Local development

From the project root, activate the virtual environment and run:

```powershell
python -m pip install -r requirements.txt
python -m py_compile app.py
python app.py
```

Open `http://localhost:5000`. Configure the environment variables in the current shell before starting. Never commit secrets.

## Deploying to Render

- Connect the GitHub repository `Pratham061101/PersonalFinanceTracker`, branch `main`.
- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn --bind 0.0.0.0:$PORT app:app`
- Set all required environment variables in Render's Environment page.
- Set **Auto-Deploy: On Commit**. Ensure the Render GitHub App has access to `PersonalFinanceTracker`.
- Test locally before pushing. Confirm the new commit appears under Render Deploys and reaches **Live**.

## How to use

### Transactions

- **Add transaction:** enter date, main type, subcategory, description, amount, and account.
- **Add multiple:** add up to 100 rows and save as a batch. A failed browser request retains entered rows for correction/retry while the page stays open.
- **Sort:** click a table column header; click again to reverse the order.
- **Edit:** choose Edit on an existing row, correct fields, and save. Delete removes the selected row after confirmation.
- **Import statement:** upload a CSV/XLS/XLSX file, review the preview, and confirm only when the classification is correct.

### Accounts

An opening balance is the amount **as of the selected date**. Transactions dated on or after that date are included in the displayed calculation. Ensure the opening amount already reflects transactions before that date to avoid double-counting.

### Budgets

Monthly limits are saved in the **Budgets** worksheet rather than browser storage. Expense transactions count toward the monthly spending limit; investments are tracked separately.

### Category chart

Use the transaction-type dropdown to view all transaction categories or filter to Income, Expense, Investment, Transfer, Investment Redemption, or Refund. Selecting **All Transactions** groups categories by main type and subcategory.

## Safety, limitations, and testing

- Recorded cash movement is not necessarily an actual bank balance.
- Investment contributions are not current market values or portfolio valuations.
- Transfers do not automatically create a matching entry in the destination account.
- Google Sheets is not a transactional database. Batch append is a single API request, not a rollback-capable database transaction; simultaneous edits or imports can race.
- Back up the Transactions, Accounts, and Budgets worksheets regularly.
- Validate changes with dummy transactions before deploying to Render.
- Python/JavaScript syntax and Jinja template parsing were checked for the transaction-management update; live Google Sheets and full browser end-to-end tests still require local verification.

## Documentation maintenance

This `README.md` is the **single project README**. The older `README.txt` and `README_UPDATE.txt` were temporary instructions for earlier updates and should be removed from the repository after this file is added.
