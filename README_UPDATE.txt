MyFinance transaction-management update

Files to replace:
  app.py
  templates/index.html
Files unchanged:
  statement_parser.py
  requirements.txt

New features:
- Sort recent and all transactions by clicking any column header; newest date first by default.
- Batch add up to 100 transactions using one Google Sheets append request.
- Edit existing transactions by stable ID, preserving ID, fingerprint and created_at.
- Edit and Delete actions on transaction tables.
- Kotak remains the default account for new entries.
- Batch form retains entered rows when the save request returns an error.

Before deployment:
1. Back up the Transactions, Accounts and Budgets tabs in Google Sheets.
2. Back up your existing app.py and templates/index.html.
3. Keep .env, service-account keys, and credentials out of Git.
4. Activate your virtual environment and run: python -m pip install -r requirements.txt
5. Run: python -m py_compile app.py
6. Run: python app.py
7. Test sorting, batch save, retry, edit and delete with dummy entries.
8. Only then commit and push the two changed files.

Notes:
- Batch submission is one Sheets append call, not a database transaction. Google Sheets does not provide database-style rollback.
- Concurrent edits/deletes from multiple devices are not fully protected by row-version locking. Avoid simultaneous edits to the same transaction.
- This package has passed Python, JavaScript syntax and Jinja template parsing checks, but live Google Sheets and browser end-to-end tests were not available here.
