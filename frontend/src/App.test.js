import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/svelte";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App.svelte";
import {
  addCategory,
  buildExportUrl,
  fetchCategories,
  fetchExpenses,
  fetchFilterOptions,
  fetchSummary,
  removeCategory,
  renameCategory,
  updateExpenseCategory,
  uploadFile,
} from "./api";
import { formatTransactionDate } from "./date-format";

vi.mock("./api", () => ({
  uploadFile: vi.fn(),
  fetchExpenses: vi.fn(),
  fetchFilterOptions: vi.fn(),
  fetchSummary: vi.fn(),
  buildExportUrl: vi.fn(() => "/expenses/export"),
  fetchCategories: vi.fn(),
  updateExpenseCategory: vi.fn(),
  addCategory: vi.fn(),
  removeCategory: vi.fn(),
  renameCategory: vi.fn(),
}));

vi.mock("./chart", () => ({
  createOrUpdateCategoryChart: vi.fn(),
  destroyCategoryChart: vi.fn(),
}));

const rows = [
  {
    expense_id: 1,
    date: "2026-01-01",
    amount: 12,
    who: "Ava",
    category: "Food",
    description: "<img src=x onerror=alert(1)>",
  },
];

function catalog(...categories) {
  return { categories, fallback_category: "Other" };
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((onResolve, onReject) => {
    resolve = onResolve;
    reject = onReject;
  });
  return { promise, resolve, reject };
}

function mockHistory({ items = rows, total_count = items.length } = {}) {
  fetchFilterOptions.mockResolvedValue({
    categories: ["Food", "Travel"],
    who: ["Ava", "Mia"],
    years: [2026, 2025],
  });
  fetchExpenses.mockResolvedValue({ items, total_count, limit: 25, offset: 0 });
  fetchCategories.mockResolvedValue(catalog("Food", "Travel", "Other"));
  fetchSummary.mockResolvedValue({
    expense_count: items.length,
    total_amount: 12,
    categories: [{ name: "Food", amount: 12, count: 1, percentage: 100 }],
    who: [{ name: "Ava", amount: 12, count: 1 }],
  });
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("historical expense dashboard", () => {
  it("shows the upload action and loads saved expenses on first visit", async () => {
    mockHistory();
    render(App);

    expect(
      screen.getByRole("heading", { name: "Make sense of your spending." }),
    ).toBeTruthy();
    expect(
      screen.getByText("Upload an expense statement").closest("summary"),
    ).toBeTruthy();
    expect(
      screen.getByText("Upload an expense statement").closest("details").open,
    ).toBe(false);
    await fireEvent.click(screen.getByText("Upload an expense statement"));
    expect(
      screen.getByRole("region", { name: "Upload an expense statement" }),
    ).toBeTruthy();
    expect(
      await screen.findByText("<img src=x onerror=alert(1)>"),
    ).toBeTruthy();
    expect(screen.getByText(formatTransactionDate(rows[0].date))).toBeTruthy();
    expect(screen.queryByText(rows[0].date)).toBeNull();
    expect(fetchFilterOptions).toHaveBeenCalledOnce();
    expect(fetchExpenses).toHaveBeenCalledWith(
      expect.objectContaining({ offset: 0, limit: 25 }),
    );
    expect(fetchSummary).toHaveBeenCalled();
  });

  it("loads filtered history for category, person, date range and quick month/year selectors", async () => {
    mockHistory();
    render(App);
    await screen.findByText("<img src=x onerror=alert(1)>");

    await fireEvent.click(screen.getByRole("checkbox", { name: "Food" }));
    await waitFor(() =>
      expect(fetchExpenses).toHaveBeenLastCalledWith(
        expect.objectContaining({ categories: ["Food"] }),
      ),
    );
    await fireEvent.change(screen.getByLabelText("From date"), {
      target: { value: "2026-01-01" },
    });
    await waitFor(() =>
      expect(fetchExpenses).toHaveBeenLastCalledWith(
        expect.objectContaining({
          dateFrom: "2026-01-01",
          year: "",
          month: "",
        }),
      ),
    );
    await fireEvent.change(screen.getByLabelText("Year"), {
      target: { value: "2026" },
    });
    await waitFor(() =>
      expect(fetchExpenses).toHaveBeenLastCalledWith(
        expect.objectContaining({ dateFrom: "", year: "2026" }),
      ),
    );
    await fireEvent.change(screen.getByLabelText("Month"), {
      target: { value: "1" },
    });
    await waitFor(() =>
      expect(fetchExpenses).toHaveBeenLastCalledWith(
        expect.objectContaining({ year: "2026", month: "1" }),
      ),
    );
  });

  it("paginates the saved history and exports with the active filters", async () => {
    mockHistory({ total_count: 40 });
    render(App);
    await screen.findByText("<img src=x onerror=alert(1)>");

    await fireEvent.click(screen.getByRole("button", { name: "Next page" }));
    await waitFor(() =>
      expect(fetchExpenses).toHaveBeenLastCalledWith(
        expect.objectContaining({ offset: 25, limit: 25 }),
      ),
    );
    expect(buildExportUrl).toHaveBeenLastCalledWith(
      expect.objectContaining({ categories: [], who: [] }),
    );
    expect(
      screen.getByRole("link", { name: /Download filtered CSV/ }),
    ).toBeTruthy();
  });

  it("keeps transaction sorting available", async () => {
    const olderRow = {
      ...rows[0],
      expense_id: 2,
      date: "2025-01-01",
      amount: 3,
      description: "Older expense",
    };
    mockHistory({ items: [rows[0], olderRow], total_count: 2 });
    render(App);
    await screen.findByText("<img src=x onerror=alert(1)>");

    const amountSortButtons = screen.getAllByRole("button", {
      name: "Sort by Amount",
    });
    await fireEvent.click(amountSortButtons[amountSortButtons.length - 1]);

    const tableRows = screen
      .getByRole("table", { name: "Expenses included in the current report" })
      .querySelectorAll("tbody tr");
    expect(fetchExpenses).toHaveBeenLastCalledWith(
      expect.objectContaining({
        sortBy: "amount",
        sortDirection: "asc",
        offset: 0,
      }),
    );
    expect(tableRows[0].textContent).toContain("<img src=x onerror=alert(1)>");
    expect(tableRows[1].textContent).toContain("Older expense");
  });

  it("shows the selected filter count when the filters are collapsed", async () => {
    mockHistory();
    render(App);
    await screen.findByText("<img src=x onerror=alert(1)>");

    await fireEvent.click(screen.getByRole("checkbox", { name: "Food" }));
    await fireEvent.click(screen.getByRole("checkbox", { name: "Ava" }));
    const filterSummary = screen
      .getByText("Filter your expenses")
      .closest("summary");
    await fireEvent.click(filterSummary);

    expect(filterSummary.closest("details").open).toBe(false);
    expect(screen.getByText("2 selected filters")).toBeTruthy();
  });

  it("leads the report with total spend", async () => {
    mockHistory();
    render(App);
    await screen.findByText("<img src=x onerror=alert(1)>");

    const totalSpend = screen.getByText("Total spend").closest(".summary-card");
    expect(totalSpend.parentElement.classList.contains("dashboard")).toBe(true);
    expect(
      screen.queryByText("Transactions", { selector: ".metric-label" }),
    ).toBeNull();
    expect(document.querySelector("#expenseCount")).toBeNull();
  });

  it("refreshes the shared history after an upload and reports duplicate counts", async () => {
    mockHistory({ items: [], total_count: 0 });
    uploadFile.mockResolvedValue({
      row_count: 5,
      new_transaction_count: 3,
      duplicate_count: 2,
    });
    const { container } = render(App);

    await fireEvent.click(screen.getByText("Upload an expense statement"));
    await fireEvent.change(container.querySelector("#fileInput"), {
      target: {
        files: [new File(["data"], "expenses.csv", { type: "text/csv" })],
      },
    });
    await fireEvent.click(
      screen.getByRole("button", { name: "Import expenses" }),
    );

    expect(
      await screen.findByText(/3 new expenses added; 2 duplicates skipped/),
    ).toBeTruthy();
    await waitFor(() =>
      expect(fetchExpenses.mock.calls.length).toBeGreaterThan(1),
    );
    expect(
      screen.queryByRole("heading", { name: "Make sense of your spending." }),
    ).toBeNull();
    expect(
      screen.getAllByRole("region", { name: "Expense history" }),
    ).toHaveLength(1);
    expect(screen.getByRole("checkbox", { name: "Food" })).toBeTruthy();
    expect(container.querySelector(".upload-accordion").open).toBe(false);
  });
});

it("clears stale totals and export after a failed refresh and allows retry", async () => {
  mockHistory();
  render(App);
  await screen.findByText("<img src=x onerror=alert(1)>");
  fetchExpenses.mockRejectedValueOnce(new Error("Could not refresh"));
  await fireEvent.click(screen.getByRole("checkbox", { name: "Food" }));
  await screen.findByText("Could not refresh");
  expect(screen.queryByText("Total spend")).toBeNull();
  expect(
    screen.queryByRole("link", { name: /Download filtered CSV/ }),
  ).toBeNull();
  await fireEvent.click(screen.getByRole("button", { name: "Retry report" }));
  await screen.findByText("<img src=x onerror=alert(1)>");
});

it("shows first-import guidance and opens upload for an empty ledger", async () => {
  mockHistory({ items: [], total_count: 0 });
  fetchFilterOptions.mockResolvedValue({ categories: [], who: [], years: [] });
  render(App);
  await screen.findByText(
    "Your ledger is empty. Import a statement to get started.",
  );
  expect(
    screen.getByText("Upload an expense statement").closest("details").open,
  ).toBe(true);
});

it("keeps filter errors independent from a successful report", async () => {
  mockHistory();
  fetchFilterOptions.mockRejectedValueOnce(new Error("Filters unavailable"));
  render(App);
  await screen.findByText("<img src=x onerror=alert(1)>");
  expect(screen.getByText("Filters unavailable")).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Retry filters" }));
  await waitFor(() =>
    expect(screen.queryByText("Filters unavailable")).toBeNull(),
  );
});

it("rejects reversed dates without requesting a misleading report", async () => {
  mockHistory();
  render(App);
  await screen.findByText("<img src=x onerror=alert(1)>");
  await fireEvent.change(screen.getByLabelText("From date"), {
    target: { value: "2026-02-01" },
  });
  const calls = fetchExpenses.mock.calls.length;
  await fireEvent.change(screen.getByLabelText("To date"), {
    target: { value: "2026-01-01" },
  });
  await screen.findByText("The start date must not be after the end date.");
  expect(fetchExpenses.mock.calls.length).toBe(calls);
  expect(
    screen.queryByRole("link", { name: /Download filtered CSV/ }),
  ).toBeNull();
});

it("ignores responses from an older filter request", async () => {
  mockHistory();
  render(App);
  await screen.findByText("<img src=x onerror=alert(1)>");
  let finish;
  fetchExpenses.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  await fireEvent.click(screen.getByRole("checkbox", { name: "Food" }));
  await fireEvent.click(screen.getByRole("checkbox", { name: "Travel" }));
  await screen.findByText("<img src=x onerror=alert(1)>");
  finish({
    items: [{ ...rows[0], description: "Stale response" }],
    total_count: 1,
  });
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(screen.queryByText("Stale response")).toBeNull();
});

describe("recategorizing an expense", () => {
  const changeButton = () =>
    screen.findByRole("button", { name: /change category for/i });
  const categorySelect = () =>
    screen.queryByRole("combobox", { name: /^Category for/ });

  async function openEditor() {
    render(App);
    await fireEvent.click(await changeButton());
    return categorySelect();
  }

  it("turns the cell into a dropdown of the configured categories", async () => {
    mockHistory();
    const select = await openEditor();

    expect([...select.options].map((option) => option.value)).toEqual([
      "Food",
      "Travel",
      "Other",
    ]);
    expect(select.value).toBe("Food");
    expect(document.activeElement).toBe(select);
    expect(updateExpenseCategory).not.toHaveBeenCalled();
  });

  it("saves the selection and refreshes the report without hiding the table", async () => {
    mockHistory();
    let finish;
    updateExpenseCategory.mockImplementation(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );
    const select = await openEditor();
    const reloads = fetchExpenses.mock.calls.length;

    await fireEvent.change(select, { target: { value: "Travel" } });

    expect(updateExpenseCategory).toHaveBeenCalledWith(1, "Travel");
    expect(select.disabled).toBe(true);
    expect(select.value).toBe("Travel");

    fetchExpenses.mockImplementation(() => new Promise(() => {}));
    finish({ ...rows[0], category: "Travel" });

    expect((await changeButton()).textContent).toContain("Travel");
    await waitFor(() =>
      expect(fetchExpenses.mock.calls.length).toBeGreaterThan(reloads),
    );
    expect(screen.queryByText("Loading report…")).toBeNull();
    expect(screen.getByRole("table", { name: /current report/ })).toBeTruthy();
  });

  it.each([
    ["Escape", (select) => fireEvent.keyDown(select, { key: "Escape" })],
    ["leaving the cell", (select) => fireEvent.blur(select)],
  ])("cancels on %s", async (_name, cancel) => {
    mockHistory();
    const select = await openEditor();

    await cancel(select);

    await waitFor(() => expect(categorySelect()).toBeNull());
    expect((await changeButton()).textContent).toContain("Food");
    expect(updateExpenseCategory).not.toHaveBeenCalled();
  });

  it("restores the old category and reports a failed save", async () => {
    mockHistory();
    updateExpenseCategory.mockRejectedValue(new Error("Ledger unavailable"));
    const select = await openEditor();

    await fireEvent.change(select, { target: { value: "Travel" } });

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Ledger unavailable",
    );
    expect((await changeButton()).textContent).toContain("Food");
  });

  it("keeps a category that is no longer configured as the current option", async () => {
    mockHistory({ items: [{ ...rows[0], category: "Retired" }] });
    const select = await openEditor();

    expect(select.value).toBe("Retired");
    expect(select.options[0].disabled).toBe(true);
  });

  it("drops a category filter that no longer matches anything in the ledger", async () => {
    mockHistory();
    updateExpenseCategory.mockResolvedValue({
      ...rows[0],
      category: "Travel",
    });
    render(App);
    await changeButton();
    await fireEvent.click(screen.getByRole("checkbox", { name: "Food" }));
    await fireEvent.click(await changeButton());
    fetchFilterOptions.mockResolvedValue({
      categories: ["Travel"],
      who: ["Ava"],
      years: [2026],
    });

    await fireEvent.change(categorySelect(), { target: { value: "Travel" } });

    await waitFor(() =>
      expect(fetchExpenses).toHaveBeenLastCalledWith(
        expect.objectContaining({ categories: [], offset: 0 }),
      ),
    );
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("steps back when the edited expense leaves the last page empty", async () => {
    mockHistory({ total_count: 26 });
    updateExpenseCategory.mockResolvedValue({
      ...rows[0],
      category: "Travel",
    });
    render(App);
    await changeButton();
    await fireEvent.click(screen.getByRole("button", { name: "Next page" }));
    await fireEvent.click(await changeButton());
    fetchExpenses.mockResolvedValueOnce({ items: [], total_count: 25 });

    await fireEvent.change(categorySelect(), { target: { value: "Travel" } });

    await waitFor(() =>
      expect(fetchExpenses).toHaveBeenLastCalledWith(
        expect.objectContaining({ offset: 0 }),
      ),
    );
  });
});

describe("managing categories", () => {
  const nameInput = () => screen.getByLabelText("New category name");
  const addButton = () => screen.getByRole("button", { name: "Add" });
  const removeButton = (name) =>
    screen.queryByRole("button", { name: `Remove ${name}` });
  const section = () => screen.queryByText("Manage categories");
  const listed = () =>
    [
      ...screen
        .getByRole("list", { name: "Categories" })
        .querySelectorAll(".category-name"),
    ].map((item) => item.textContent);

  async function openManager() {
    render(App);
    await fireEvent.click(await screen.findByText("Manage categories"));
  }

  async function enterName(name) {
    await fireEvent.input(nameInput(), { target: { value: name } });
  }

  // Pressing Enter in a form field submits the form that holds its button.
  async function submitName() {
    nameInput().focus();
    await fireEvent.submit(nameInput().closest("form"));
  }

  async function dropdownOptions() {
    await fireEvent.click(
      await screen.findByRole("button", { name: /change category for/i }),
    );
    const select = screen.getByRole("combobox", { name: /^Category for/ });
    const options = [...select.options]
      .filter((option) => !option.disabled)
      .map((option) => option.value);
    await fireEvent.keyDown(select, { key: "Escape" });
    return options;
  }

  it("appears collapsed once the categories have loaded", async () => {
    mockHistory();
    const load = deferred();
    fetchCategories.mockReturnValue(load.promise);
    render(App);
    await screen.findByText("<img src=x onerror=alert(1)>");
    expect(section()).toBeNull();

    load.resolve(catalog("Food", "Other"));

    await waitFor(() => expect(section()).toBeTruthy());
    expect(section().closest("details").open).toBe(false);
  });

  it("appears after a failed load is retried", async () => {
    mockHistory();
    fetchCategories.mockRejectedValueOnce(new Error("No categories"));
    render(App);
    await screen.findByText("No categories");
    expect(section()).toBeNull();

    await fireEvent.click(
      screen.getByRole("button", { name: "Retry filters" }),
    );

    await waitFor(() => expect(section()).toBeTruthy());
  });

  it("lists the categories and protects the fallback", async () => {
    mockHistory();
    fetchCategories.mockResolvedValue(
      catalog("Food", "Home / DIY", "<b>x</b>", "Other"),
    );
    await openManager();

    expect(listed()).toEqual(["Food", "Home / DIY", "<b>x</b>", "Other"]);
    expect(removeButton("Food")).toBeTruthy();
    expect(removeButton("Home / DIY")).toBeTruthy();
    expect(removeButton("Other")).toBeNull();
    expect(
      screen.getByText("Default for unrecognized expenses").closest("li")
        .textContent,
    ).toContain("Other");
    expect(
      screen.getByText(/keeps past expenses as they are/).textContent,
    ).toContain("offline keyword fallback");
    expect(addButton().type).toBe("submit");
  });

  it("adds a category and offers it in the table", async () => {
    mockHistory();
    addCategory.mockResolvedValue(catalog("Food", "Travel", "Other", "Pets"));
    await openManager();

    await enterName("Pets");
    await submitName();

    expect(addCategory).toHaveBeenCalledWith("Pets");
    await waitFor(() => expect(nameInput().value).toBe(""));
    expect(listed()).toEqual(["Food", "Travel", "Other", "Pets"]);
    expect(document.activeElement).toBe(nameInput());
    expect(await dropdownOptions()).toContain("Pets");
  });

  it("disables the controls while a change is pending", async () => {
    mockHistory();
    const save = deferred();
    addCategory.mockReturnValue(save.promise);
    await openManager();
    await enterName("Pets");

    await submitName();

    expect(nameInput().disabled).toBe(true);
    expect(addButton().disabled).toBe(true);
    expect(removeButton("Food").disabled).toBe(true);

    save.resolve(catalog("Food", "Other", "Pets"));

    await waitFor(() => expect(nameInput().disabled).toBe(false));
    expect(addButton().disabled).toBe(false);
    expect(removeButton("Food").disabled).toBe(false);
  });

  it("keeps the name and shows why it was rejected", async () => {
    mockHistory();
    addCategory.mockRejectedValueOnce(
      new Error("This category already exists."),
    );
    addCategory.mockResolvedValueOnce(catalog("Food", "Other", "Pets"));
    await openManager();
    await enterName("food");

    await submitName();

    expect((await screen.findByRole("alert")).textContent).toBe(
      "This category already exists.",
    );
    expect(nameInput().value).toBe("food");

    await enterName("Pets");
    await submitName();

    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(nameInput().value).toBe("");
  });

  it("removes a category and moves focus to the next one", async () => {
    mockHistory();
    removeCategory.mockResolvedValue(catalog("Travel", "Other"));
    await openManager();
    removeButton("Food").focus();

    await fireEvent.click(removeButton("Food"));

    expect(removeCategory).toHaveBeenCalledWith("Food");
    await waitFor(() => expect(removeButton("Food")).toBeNull());
    await waitFor(() =>
      expect(document.activeElement).toBe(removeButton("Travel")),
    );
    // The row keeps its category, which can no longer be assigned.
    expect(await dropdownOptions()).toEqual(["Travel", "Other"]);
    await fireEvent.click(
      screen.getByRole("button", { name: /change category for/i }),
    );
    const select = screen.getByRole("combobox", { name: /^Category for/ });
    expect(select.options[0].disabled).toBe(true);
  });

  it.each([
    ["the previous row", ["Food", "Other"], "Travel", "Food"],
    ["the name field", ["Other"], "Food", null],
  ])(
    "moves focus to %s after removing the last removable row",
    async (_target, remaining, removed, focused) => {
      mockHistory();
      fetchCategories.mockResolvedValue(
        catalog(...(focused ? ["Food", removed, "Other"] : [removed, "Other"])),
      );
      removeCategory.mockResolvedValue(catalog(...remaining));
      await openManager();
      removeButton(removed).focus();

      await fireEvent.click(removeButton(removed));

      await waitFor(() =>
        expect(document.activeElement).toBe(
          focused ? removeButton(focused) : nameInput(),
        ),
      );
    },
  );

  it("leaves focus where the user moved it during a removal", async () => {
    mockHistory();
    const save = deferred();
    removeCategory.mockReturnValue(save.promise);
    await openManager();
    removeButton("Food").focus();
    await fireEvent.click(removeButton("Food"));
    const elsewhere = screen.getByLabelText("From date");
    elsewhere.focus();

    save.resolve(catalog("Travel", "Other"));

    await waitFor(() => expect(removeButton("Food")).toBeNull());
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(document.activeElement).toBe(elsewhere);
  });

  it("catches up when a category was already removed elsewhere", async () => {
    mockHistory();
    removeCategory.mockRejectedValue(new Error("Category not found."));
    await openManager();
    fetchCategories.mockResolvedValue(catalog("Travel", "Other"));
    removeButton("Food").focus();

    await fireEvent.click(removeButton("Food"));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Category not found.",
    );
    expect(listed()).toEqual(["Travel", "Other"]);
    await waitFor(() =>
      expect(document.activeElement).toBe(removeButton("Travel")),
    );
  });

  it("returns focus to the row when its removal fails", async () => {
    mockHistory();
    removeCategory.mockRejectedValue(new Error("Ledger unavailable"));
    await openManager();
    fetchCategories.mockRejectedValue(new Error("Ledger unavailable"));
    removeButton("Travel").focus();

    await fireEvent.click(removeButton("Travel"));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Ledger unavailable",
    );
    expect(listed()).toEqual(["Food", "Travel", "Other"]);
    await waitFor(() =>
      expect(document.activeElement).toBe(removeButton("Travel")),
    );
  });

  it("picks up categories changed on another device", async () => {
    mockHistory();
    updateExpenseCategory.mockResolvedValue({
      ...rows[0],
      category: "Travel",
    });
    await openManager();
    fetchCategories.mockResolvedValue(catalog("Travel", "Garden", "Other"));

    await fireEvent.click(
      screen.getByRole("button", { name: /change category for/i }),
    );
    await fireEvent.change(
      screen.getByRole("combobox", { name: /^Category for/ }),
      { target: { value: "Travel" } },
    );

    await waitFor(() =>
      expect(listed()).toEqual(["Travel", "Garden", "Other"]),
    );
    expect(await dropdownOptions()).toEqual(["Travel", "Garden", "Other"]);
  });

  it("ignores a category list requested before the latest change", async () => {
    mockHistory();
    updateExpenseCategory.mockResolvedValue(rows[0]);
    addCategory.mockResolvedValue(catalog("Food", "Other", "Pets"));
    await openManager();
    const stale = deferred();
    fetchCategories.mockReturnValue(stale.promise);
    await fireEvent.click(
      screen.getByRole("button", { name: /change category for/i }),
    );
    await fireEvent.change(
      screen.getByRole("combobox", { name: /^Category for/ }),
      { target: { value: "Travel" } },
    );
    await waitFor(() => expect(fetchCategories).toHaveBeenCalledTimes(2));

    await enterName("Pets");
    await submitName();
    await waitFor(() => expect(listed()).toContain("Pets"));
    stale.resolve(catalog("Food", "Other"));
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(listed()).toEqual(["Food", "Other", "Pets"]);
  });

  describe("renaming", () => {
    const renameButton = (name) =>
      screen.queryByRole("button", { name: `Rename ${name}` });
    const renameInput = (name) =>
      screen.queryByRole("textbox", { name: `New name for ${name}` });
    const saveButton = () => screen.getByRole("button", { name: "Save" });
    const cancelButton = () => screen.getByRole("button", { name: "Cancel" });

    async function startRenaming(name) {
      renameButton(name).focus();
      await fireEvent.click(renameButton(name));
      return renameInput(name);
    }

    // The server answers the rename, and later list reloads, with the result.
    function serverRenamesTo(result) {
      renameCategory.mockResolvedValue(result);
      fetchCategories.mockResolvedValue(result);
    }

    async function enterNewName(input, name) {
      await fireEvent.input(input, { target: { value: name } });
      input.focus();
      await fireEvent.submit(input.closest("form"));
    }

    it("offers every category, including the fallback, for renaming", async () => {
      mockHistory();
      await openManager();

      expect(renameButton("Food")).toBeTruthy();
      expect(renameButton("Travel")).toBeTruthy();
      expect(renameButton("Other")).toBeTruthy();
      expect(
        screen.getByText(/keeps past expenses as they are/).textContent,
      ).toContain("Renaming a category also renames it on past expenses");
    });

    it("edits one name at a time, starting from the current one", async () => {
      mockHistory();
      await openManager();

      const input = await startRenaming("Food");

      expect(input.value).toBe("Food");
      expect(document.activeElement).toBe(input);
      expect([input.selectionStart, input.selectionEnd]).toEqual([0, 4]);
      expect(saveButton().type).toBe("submit");
      expect(renameButton("Food")).toBeNull();
      expect(listed()).toEqual(["Travel", "Other"]);

      await startRenaming("Travel");

      expect(renameInput("Food")).toBeNull();
      expect(renameInput("Travel")).toBeTruthy();
      expect(listed()).toEqual(["Food", "Other"]);
    });

    it("renames a category in place and returns focus to it", async () => {
      mockHistory();
      await openManager();
      serverRenamesTo(catalog("Meals", "Travel", "Other"));
      const input = await startRenaming("Food");

      await enterNewName(input, "Meals");

      expect(renameCategory).toHaveBeenCalledWith("Food", "Meals");
      await waitFor(() =>
        expect(listed()).toEqual(["Meals", "Travel", "Other"]),
      );
      expect(renameInput("Food")).toBeNull();
      await waitFor(() =>
        expect(document.activeElement).toBe(renameButton("Meals")),
      );
      expect(screen.queryByRole("alert")).toBeNull();
    });

    it("renames the fallback category, which stays protected", async () => {
      mockHistory();
      await openManager();
      serverRenamesTo({
        categories: ["Food", "Travel", "Misc"],
        fallback_category: "Misc",
      });

      await enterNewName(await startRenaming("Other"), "Misc");

      await waitFor(() => expect(listed()).toEqual(["Food", "Travel", "Misc"]));
      expect(
        screen.getByText("Default for unrecognized expenses").closest("li")
          .textContent,
      ).toContain("Misc");
      expect(removeButton("Misc")).toBeNull();
      expect(renameButton("Misc")).toBeTruthy();
    });

    it("disables the controls while a rename is pending", async () => {
      mockHistory();
      const save = deferred();
      renameCategory.mockReturnValue(save.promise);
      await openManager();
      const input = await startRenaming("Food");

      await enterNewName(input, "Meals");

      for (const control of [
        input,
        saveButton(),
        cancelButton(),
        renameButton("Travel"),
        removeButton("Travel"),
        addButton(),
      ]) {
        expect(control.disabled).toBe(true);
      }

      fetchCategories.mockResolvedValue(catalog("Meals", "Travel", "Other"));
      save.resolve(catalog("Meals", "Travel", "Other"));

      await waitFor(() => expect(renameButton("Meals").disabled).toBe(false));
      expect(removeButton("Travel").disabled).toBe(false);
    });

    it("keeps the new name and shows why it was rejected", async () => {
      mockHistory();
      renameCategory.mockRejectedValue(
        new Error("Another category already has this name."),
      );
      await openManager();
      const input = await startRenaming("Food");

      await enterNewName(input, "travel");

      const alert = await screen.findByRole("alert");
      expect(alert.textContent).toBe("Another category already has this name.");
      expect(renameInput("Food")).toBe(input);
      expect(input.value).toBe("travel");
      expect(input.getAttribute("aria-describedby")).toBe(alert.id);
      await waitFor(() => expect(input.disabled).toBe(false));
      expect(document.activeElement).toBe(input);
      expect(listed()).toEqual(["Travel", "Other"]);
    });

    it("closes the editor when the category was renamed elsewhere", async () => {
      mockHistory();
      renameCategory.mockRejectedValue(new Error("Category not found."));
      await openManager();
      const input = await startRenaming("Food");
      fetchCategories.mockResolvedValue(
        catalog("Groceries", "Travel", "Other"),
      );

      await enterNewName(input, "Meals");

      expect((await screen.findByRole("alert")).textContent).toBe(
        "Category not found.",
      );
      expect(renameInput("Food")).toBeNull();
      expect(listed()).toEqual(["Groceries", "Travel", "Other"]);
      await waitFor(() =>
        expect(document.activeElement).toBe(renameButton("Groceries")),
      );
    });

    it.each([
      ["Escape", (input) => fireEvent.keyDown(input, { key: "Escape" })],
      ["Cancel", () => fireEvent.click(cancelButton())],
      [
        "saving an unchanged name",
        (input) => fireEvent.submit(input.closest("form")),
      ],
    ])("closes the editor on %s without a request", async (_name, close) => {
      mockHistory();
      await openManager();
      const input = await startRenaming("Food");
      await fireEvent.input(input, { target: { value: "Food" } });

      await close(input);

      await waitFor(() => expect(renameInput("Food")).toBeNull());
      expect(listed()).toEqual(["Food", "Travel", "Other"]);
      expect(document.activeElement).toBe(renameButton("Food"));
      expect(renameCategory).not.toHaveBeenCalled();
    });

    it("refreshes the report and keeps filtering by the renamed category", async () => {
      mockHistory();
      await openManager();
      await screen.findByText("<img src=x onerror=alert(1)>");
      // The server tidies the name; the category keeps its place.
      serverRenamesTo(catalog("Meals", "Travel", "Other"));
      await fireEvent.click(screen.getByRole("checkbox", { name: "Food" }));
      await waitFor(() =>
        expect(fetchExpenses).toHaveBeenLastCalledWith(
          expect.objectContaining({ categories: ["Food"] }),
        ),
      );
      const optionLoads = fetchFilterOptions.mock.calls.length;
      const summaryLoads = fetchSummary.mock.calls.length;
      fetchFilterOptions.mockResolvedValue({
        categories: ["Meals", "Travel"],
        who: ["Ava", "Mia"],
        years: [2026, 2025],
      });
      fetchExpenses.mockResolvedValue({
        items: [{ ...rows[0], category: "Meals" }],
        total_count: 1,
      });

      await enterNewName(await startRenaming("Food"), " Meals ");

      expect(renameCategory).toHaveBeenCalledWith("Food", " Meals ");
      await waitFor(() =>
        expect(fetchExpenses).toHaveBeenLastCalledWith(
          expect.objectContaining({ categories: ["Meals"] }),
        ),
      );
      expect(fetchFilterOptions.mock.calls.length).toBeGreaterThan(optionLoads);
      expect(fetchSummary.mock.calls.length).toBeGreaterThan(summaryLoads);
      await waitFor(() =>
        expect(screen.getByRole("checkbox", { name: "Meals" }).checked).toBe(
          true,
        ),
      );
      expect(screen.queryByRole("checkbox", { name: "Food" })).toBeNull();
      expect(
        (await screen.findByRole("button", { name: /change category for/i }))
          .textContent,
      ).toContain("Meals");
      expect(screen.queryByText("Loading report…")).toBeNull();
      expect(screen.queryByRole("alert")).toBeNull();
    });
  });
});
