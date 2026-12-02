MyFinance Consolidated Update (based on your uploaded app.py and index.html)

BACK UP your code and Google Sheets before updating. Replace ONLY app.py and templates/index.html. Keep statement_parser.py, login.html, requirements.txt, and Render environment variables unchanged.

Changes:
- Main Type drives a Subcategory dropdown, with your six sets of options plus Other.
- Spending donut layout has improved legend spacing and shows amounts and percentages.
- Accounts page displays saved opening balance, date, movement and included transaction count.
- Monthly budgets are saved in the Google Sheets Budgets tab (month,amount,currency), shared across devices. Browser localStorage is no longer used.

If the Budgets tab already exists with incompatible columns, first BACK IT UP and adjust its row 1 to: month | amount | currency. Do not delete existing values blindly.

Opening balance is the balance immediately BEFORE transactions dated on or after the selected date. Example: 50,000 opening balance on 2026-12-02, and 18,000 outflows dated 2026-12-02 => 32,000 calculated balance. Earlier transactions are excluded.

Known limits: Transfers are still one-sided, investment contributions are not market valuations, and existing imported categories are not automatically changed. Budget saving uses Google Sheets, which is not a transactional database.

Test locally with dummy data before git push and Render deployment. Python and JS syntax checked; live Google Sheets not tested.
