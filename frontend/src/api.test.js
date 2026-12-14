import { afterEach, describe, expect, it, vi } from "vitest";
import {
  buildExportUrl,
  fetchExpenses,
  fetchFilterOptions,
  fetchSummary,
  uploadFile,
  fetchCategories,
  updateExpenseCategory,
  addCategory,
  removeCategory,
  renameCategory,
} from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("frontend API client", () => {
  it("posts the selected expense file as multipart form data", async () => {
    const file = new File(["date,amount"], "expenses.csv", {
      type: "text/csv",
    });
    const fetchMock = vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => ({ row_count: 1 }) });
    vi.stubGlobal("fetch", fetchMock);

    await uploadFile(file);

    expect(fetchMock).toHaveBeenCalledWith("/upload", {
      method: "POST",
      body: expect.any(FormData),
    });
    expect(fetchMock.mock.calls[0][1].body.get("file")).toBe(file);
  });

  it("sends repeated and scalar filters to the historical expense endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ items: [], total_count: 0 }),
    });
    vi.stubGlobal("fetch", fetchMock);
    const filters = {
      categories: ["Food", "Travel"],
      who: ["Ava"],
      dateFrom: "2026-01-01",
      dateTo: "2026-01-31",
      year: 2026,
      month: 1,
      limit: 25,
      offset: 50,
    };

    await fetchExpenses(filters);

    const [url] = fetchMock.mock.calls[0];
    const query = new URL(url, "http://localhost").searchParams;
    expect(url).toContain("/expenses?");
    expect(query.getAll("category")).toEqual(["Food", "Travel"]);
    expect(query.getAll("who")).toEqual(["Ava"]);
    expect(query.get("date_from")).toBe("2026-01-01");
    expect(query.get("date_to")).toBe("2026-01-31");
    expect(query.get("year")).toBe("2026");
    expect(query.get("month")).toBe("1");
    expect(query.get("limit")).toBe("25");
    expect(query.get("offset")).toBe("50");
  });

  it("requests history filter options and summary without a dataset id", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ categories: [], who: [], years: [] }),
    });
    vi.stubGlobal("fetch", fetchMock);
    const filters = {
      categories: ["Food"],
      who: ["Ava"],
      dateFrom: "",
      dateTo: "",
      year: "",
      month: "",
    };

    await fetchFilterOptions();
    await fetchSummary(filters);

    expect(fetchMock.mock.calls[0][0]).toBe("/expenses/filter-options");
    expect(fetchMock.mock.calls[1][0]).toContain("/expenses/summary?");
    expect(
      new URL(
        fetchMock.mock.calls[1][0],
        "http://localhost",
      ).searchParams.getAll("category"),
    ).toEqual(["Food"]);
  });

  it("builds a filtered history export URL", () => {
    const url = buildExportUrl({
      categories: ["Food"],
      who: ["Ava"],
      dateFrom: "2026-01-01",
      dateTo: "",
      year: "",
      month: "",
    });
    const query = new URL(url, "http://localhost").searchParams;
    expect(url).toContain("/expenses/export?");
    expect(query.getAll("category")).toEqual(["Food"]);
    expect(query.getAll("who")).toEqual(["Ava"]);
    expect(query.get("date_from")).toBe("2026-01-01");
  });

  it("loads the categories an expense can be given", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ categories: ["Food"] }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchCategories()).resolves.toEqual({ categories: ["Food"] });
    expect(fetchMock.mock.calls[0][0]).toBe("/categories");
  });

  it("adds a category", async () => {
    const catalog = { categories: ["Pets"], fallback_category: "Other" };
    const fetchMock = vi
      .fn()
      .mockResolvedValue({ ok: true, status: 201, json: async () => catalog });
    vi.stubGlobal("fetch", fetchMock);

    await expect(addCategory("Pets")).resolves.toEqual(catalog);
    expect(fetchMock).toHaveBeenCalledWith("/categories", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: "Pets" }),
    });
  });

  it("removes a category whose name has URL characters", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => ({ categories: [] }) });
    vi.stubGlobal("fetch", fetchMock);

    await removeCategory("Home / DIY & more #1");

    const [url, options] = fetchMock.mock.calls[0];
    const parsed = new URL(url, "http://localhost");
    expect(parsed.pathname).toBe("/categories");
    expect(parsed.searchParams.get("name")).toBe("Home / DIY & more #1");
    expect(options).toEqual({ method: "DELETE" });
  });

  it("renames a category whose name has URL characters", async () => {
    const catalog = { categories: ["Home"], fallback_category: "Other" };
    const fetchMock = vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => catalog });
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      renameCategory("Home / DIY & more #1", "Home"),
    ).resolves.toEqual(catalog);

    const [url, options] = fetchMock.mock.calls[0];
    const parsed = new URL(url, "http://localhost");
    expect(parsed.pathname).toBe("/categories");
    expect(parsed.searchParams.get("name")).toBe("Home / DIY & more #1");
    expect(options).toEqual({
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: "Home" }),
    });
  });

  it.each([
    ["adding", () => addCategory("Food"), "This category already exists."],
    ["removing", () => removeCategory("Gone"), "Category not found."],
    [
      "renaming",
      () => renameCategory("Food", "travel"),
      "Another category already has this name.",
    ],
  ])(
    "reports the server's reason for %s failing",
    async (_name, call, detail) => {
      vi.stubGlobal(
        "fetch",
        vi
          .fn()
          .mockResolvedValue({ ok: false, json: async () => ({ detail }) }),
      );

      await expect(call()).rejects.toThrow(detail);
    },
  );

  it("changes the category of one expense", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ expense_id: 7, category: "Food" }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await updateExpenseCategory(7, "Food");

    expect(fetchMock).toHaveBeenCalledWith("/expenses/7", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ category: "Food" }),
    });
  });

  it.each([
    [async () => ({ detail: "Invalid category." }), "Invalid category."],
    [
      async () => {
        throw new SyntaxError("Unexpected token");
      },
      "Unable to change the category.",
    ],
  ])("reports a rejected category change", async (json, message) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, json }));

    await expect(updateExpenseCategory(7, "Food")).rejects.toThrow(message);
  });
});

describe("frontend API failures", () => {
  const htmlResponse = (ok) => ({
    ok,
    json: async () => {
      throw new SyntaxError("Unexpected token '<'");
    },
  });
  const calls = [
    ["upload", () => uploadFile(new File([""], "a.csv")), "Upload failed."],
    ["load", () => fetchExpenses({}), "Unable to load expenses."],
    [
      "save",
      () => updateExpenseCategory(1, "Food"),
      "Unable to change the category.",
    ],
    ["add", () => addCategory("Pets"), "Unable to add the category."],
    ["remove", () => removeCategory("Pets"), "Unable to remove the category."],
    [
      "rename",
      () => renameCategory("Pets", "Animals"),
      "Unable to rename the category.",
    ],
  ];

  it.each(calls)(
    "explains a non-JSON error response to %s",
    async (_name, call, message) => {
      vi.stubGlobal("fetch", vi.fn().mockResolvedValue(htmlResponse(false)));

      await expect(call()).rejects.toThrow(message);
    },
  );

  it.each(calls)(
    "rejects an unreadable success response to %s",
    async (_name, call, message) => {
      vi.stubGlobal("fetch", vi.fn().mockResolvedValue(htmlResponse(true)));

      await expect(call()).rejects.toThrow(message);
    },
  );

  it.each(calls)(
    "does not show structured validation details to %s",
    async (_name, call, message) => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue({
          ok: false,
          json: async () => ({ detail: [{ msg: "Field required" }] }),
        }),
      );

      await expect(call()).rejects.toThrow(message);
    },
  );

  it.each(calls)(
    "explains an unreachable server to %s",
    async (_name, call) => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockRejectedValue(new TypeError("Failed to fetch")),
      );

      await expect(call()).rejects.toThrow("Cannot reach the server.");
    },
  );

  it("leaves a cancelled request recognizable", async () => {
    const aborted = new DOMException("Aborted", "AbortError");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(aborted));

    await expect(fetchSummary({})).rejects.toBe(aborted);
  });
});
