## Monthly import and expense history

The workflow is:

1. **Upload**: send a CSV, XLS, or XLSX file to `POST /upload`. It must contain
   date, amount, and description columns. ABN AMRO headers `Transactiedatum`,
   `Transactiebedrag`, and `Omschrijving` map to those fields.
2. **Import once**: the server normalizes expenses, resolves who made each
   expense, categorizes only records not already in the ledger, and stores the
   result in the configured database. Identical files are recognized by their
   content hash; overlapping exports are checked record by record.
3. **Browse history**: the dashboard combines records from every import. Filter
   by category, person, date range, or quick month/year selection. Export the
   filtered results or the full history.
4. **Correct a category**: click a category in the transaction table and pick
   another one. It is saved at once, and totals, chart, filters and exports
   follow. Escape or clicking elsewhere cancels.
5. **Manage categories**: add a category, rename one, or remove one that is no
   longer wanted. Later uploads and corrections use the new list. Renaming also
   renames the category on expenses already saved; removing leaves them with the
   removed category.

Uploads are limited to 5 MiB, 20,000 rows, and 100 columns. The route reads at most 5 MiB plus one byte before
service validation rejects oversized files with HTTP 413. Multipart parsing may
spool incoming files to temporary storage; private deployments should also set
a request body limit at their proxy to bound temporary disk usage.
