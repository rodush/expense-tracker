# Ubiquitous language

Terms used in code, documentation, and conversation about this application.

| Term | Meaning |
|---|---|
| Category | The name of a kind of spending, such as `Food`. Every expense has exactly one. |
| Category list | The categories that can be assigned to expenses now. The household shares one list. It starts as the configured `CATEGORIES`. |
| Fallback category | The category an expense gets when it cannot be categorized. It starts as `FALLBACK_CATEGORY`, is always in the category list, and can be renamed but not removed. |
| Removed category | A category taken off the category list. It can no longer be assigned, but expenses that have it keep it and can still be filtered and reported by it. |
| Rename a category | Give a listed category a new name, keeping its position in the list. Saved expenses that have it get the new name too, so history, reports, and exports show only the new one. Renaming the fallback category keeps it the fallback. |
