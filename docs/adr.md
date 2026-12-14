- Amounts are parsed as numeric values during upload. Positive values are
  treated as card credits, and SEPA transfers whose description names
  `Savings Account` are excluded before categorization. Retained negative debit
  values are stored and reported as their absolute values. Thus the ledger
  contains expenses only, and `total_amount` is a gross spending total.
- The ledger currently assumes one currency (EUR). Currency metadata and mixed
  currency handling need to be defined before importing accounts with multiple
  currencies.
- The category list starts as `CATEGORIES` and the fallback is `FALLBACK_CATEGORY`;
  the fallback must be one of the configured categories. Once the household changes
  the list in the application, the saved list and its fallback replace both
  settings. The fallback can be renamed but not removed, so unrecognized expenses
  always have a category.
- Removing a category never rewrites saved expenses, so past spending keeps the
  meaning it had when it was recorded.
- Renaming a category keeps its meaning and gives it a new name everywhere: saved
  expenses that have it are rewritten in the same database transaction as the
  list, so history, reports, and exports never show the old name next to the
  new one. Expenses that already have the new name as a removed category end up
  under it as well. The new name may differ only in case; otherwise it must not
  match another listed category, ignoring case.
- `TRANSACTION_DATE_FORMAT` uses Python `strptime` directives and defaults to `%Y%m%d`,
  matching the ABN AMRO export's `YYYYMMDD` date values.
  For another bank format, configure its corresponding format (for example `%d-%m-%Y`).
- A valid filter that matches no rows is not an error. It returns
  `total_amount: 0`, `expense_count: 0`, and empty breakdowns.
- `/expenses/export` exports the filtered ledger. `/download/{download_id}`
  remains available for a full categorized CSV associated with one import.
- Without a stable bank transaction reference, record fingerprints cannot distinguish
  truly identical transactions across different exports.\
  Currently, hash is made of a transaction row to be used as identifier for the transaction (expense).