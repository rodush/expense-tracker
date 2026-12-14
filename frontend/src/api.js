// Resolves to the response payload, or rejects with a message fit for display.
async function requestJson(url, fallbackMessage, options) {
  let response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error(
      "Cannot reach the server. Check the connection and retry.",
      {
        cause: error,
      },
    );
  }
  // A proxy or a crashed server may answer with something other than JSON.
  const payload = await response.json().catch(() => null);
  if (!response.ok || payload === null) {
    const detail = payload?.detail;
    throw new Error(typeof detail === "string" ? detail : fallbackMessage);
  }
  return payload;
}

export function uploadFile(file) {
  const formData = new FormData();
  formData.append("file", file);
  return requestJson("/upload", "Upload failed.", {
    method: "POST",
    body: formData,
  });
}

function buildFilterParams(filters = {}, { paging = false } = {}) {
  const params = new URLSearchParams();
  (filters.categories ?? []).forEach((value) =>
    params.append("category", value),
  );
  (filters.who ?? []).forEach((value) => params.append("who", value));
  if (filters.dateFrom) params.set("date_from", filters.dateFrom);
  if (filters.dateTo) params.set("date_to", filters.dateTo);
  if (filters.year) params.set("year", filters.year);
  if (filters.month) params.set("month", filters.month);
  if (paging) {
    params.set("limit", filters.limit ?? 25);
    params.set("offset", filters.offset ?? 0);
    params.set("sort_by", filters.sortBy ?? "date");
    params.set("sort_direction", filters.sortDirection ?? "desc");
  }
  return params;
}

function getJson(url, fallbackMessage, signal) {
  return requestJson(url, fallbackMessage, { signal });
}

export function fetchExpenses(filters, signal) {
  return getJson(
    `/expenses?${buildFilterParams(filters, { paging: true })}`,
    "Unable to load expenses.",
    signal,
  );
}

export function fetchSummary(filters, signal) {
  return getJson(
    `/expenses/summary?${buildFilterParams(filters)}`,
    "Unable to load summary.",
    signal,
  );
}

export function fetchFilterOptions(signal) {
  return getJson(
    "/expenses/filter-options",
    "Unable to load expense filters.",
    signal,
  );
}

export function buildExportUrl(filters) {
  return `/expenses/export?${buildFilterParams(filters)}`;
}

export function fetchCategories(signal) {
  return getJson("/categories", "Unable to load categories.", signal);
}

export function addCategory(name) {
  return requestJson("/categories", "Unable to add the category.", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export function removeCategory(name) {
  return requestJson(
    `/categories?${new URLSearchParams({ name })}`,
    "Unable to remove the category.",
    { method: "DELETE" },
  );
}

export function renameCategory(name, newName) {
  return requestJson(
    `/categories?${new URLSearchParams({ name })}`,
    "Unable to rename the category.",
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: newName }),
    },
  );
}

export function updateExpenseCategory(expenseId, category) {
  return requestJson(
    `/expenses/${encodeURIComponent(expenseId)}`,
    "Unable to change the category.",
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ category }),
    },
  );
}
