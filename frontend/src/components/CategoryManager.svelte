<script>
  import { tick } from "svelte";

  let { categories, fallbackCategory, onadd, onremove, onrename } = $props();
  let name = $state("");
  let pending = $state(false);
  let error = $state("");
  let nameInput = $state();
  let list = $state();
  // The category whose name is being edited, and the name typed for it.
  let renaming = $state(null);
  let newName = $state("");
  let renameError = $state("");
  let renameInput = $state();

  const removeButtons = () => [...list.querySelectorAll("button[data-remove]")];
  const renameButtons = () => [...list.querySelectorAll("button[data-rename]")];
  const showError = (message) => (error = message);

  // Runs one change at a time, then puts the focus back unless the user has
  // already moved elsewhere.
  async function run(change, fallbackMessage, focusTarget, report = showError) {
    const trigger = document.activeElement;
    pending = true;
    error = "";
    renameError = "";
    try {
      await change();
    } catch (failure) {
      report(failure instanceof Error ? failure.message : fallbackMessage);
    }
    const focusWasKept = [trigger, document.body].includes(
      document.activeElement,
    );
    pending = false;
    await tick();
    if (focusWasKept) focusTarget()?.focus();
  }

  function add(event) {
    event.preventDefault();
    if (pending) return;
    run(
      async () => {
        await onadd(name);
        name = "";
      },
      "Unable to add the category.",
      () => nameInput,
    );
  }

  function remove(category, event) {
    const position = removeButtons().indexOf(event.currentTarget);
    run(
      () => onremove(category),
      "Unable to remove the category.",
      // The same row if it is still there, otherwise the one that took its
      // place, the one before it, or the name field.
      () => {
        const buttons = removeButtons();
        return (
          buttons.find((button) => button.dataset.remove === category) ??
          buttons[position] ??
          buttons.at(-1) ??
          nameInput
        );
      },
    );
  }

  async function startRenaming(category) {
    renaming = category;
    newName = category;
    renameError = "";
    await tick();
    renameInput?.focus();
    renameInput?.select();
  }

  async function stopRenaming() {
    const category = renaming;
    renaming = null;
    renameError = "";
    await tick();
    renameButtons()
      .find((button) => button.dataset.rename === category)
      ?.focus();
  }

  function cancelOnEscape(event) {
    if (event.key !== "Escape") return;
    event.preventDefault();
    stopRenaming();
  }

  function rename(category, event) {
    event.preventDefault();
    if (pending) return;
    if (newName === category) {
      stopRenaming();
      return;
    }
    const position = categories.indexOf(category);
    const requested = newName;
    run(
      async () => {
        await onrename(category, requested);
        renaming = null;
      },
      "Unable to rename the category.",
      // The renamed row keeps its place; a rejected name stays in the field.
      () =>
        renaming === null
          ? (renameButtons()[position] ?? nameInput)
          : renameInput,
      (message) => {
        if (categories.includes(category)) {
          renameError = message;
        } else {
          // It was renamed or removed elsewhere, so its row is gone.
          renaming = null;
          error = message;
        }
      },
    );
  }
</script>

<details class="accordion category-accordion">
  <summary class="accordion-summary">
    <span class="accordion-icon" aria-hidden="true">
      <svg viewBox="0 0 24 24" fill="none">
        <path d="M4 5v6.5l8.5 8.5 7.5-7.5L11.5 4H5zM8 8.5h.01" />
      </svg>
    </span>
    <span class="accordion-title">
      <span class="eyebrow">Settings</span>
      <span id="categoriesHeading">Manage categories</span>
    </span>
  </summary>
  <section class="category-manager" aria-labelledby="categoriesHeading">
    <p class="file-help" id="categoryHelp">
      Renaming a category also renames it on past expenses. Removing a category
      keeps past expenses as they are; it just can no longer be assigned. Added
      categories are used when new statements are categorized by the AI service
      (the offline keyword fallback only knows its built-in names).
    </p>
    <ul bind:this={list} class="category-list" aria-label="Categories">
      {#each categories as category (category)}
        <li>
          {#if category === renaming}
            <form
              class="category-rename"
              onsubmit={(event) => rename(category, event)}
            >
              <input
                bind:this={renameInput}
                bind:value={newName}
                type="text"
                autocomplete="off"
                aria-label={`New name for ${category}`}
                aria-invalid={renameError ? "true" : undefined}
                aria-describedby={renameError
                  ? "categoryRenameError"
                  : undefined}
                disabled={pending}
                onkeydown={cancelOnEscape}
              />
              <span class="category-actions">
                <button
                  type="submit"
                  class="clear-filter-button"
                  disabled={pending}
                >
                  Save
                </button>
                <button
                  type="button"
                  class="clear-filter-button"
                  disabled={pending}
                  onclick={stopRenaming}
                >
                  Cancel
                </button>
              </span>
              {#if renameError}
                <p id="categoryRenameError" class="error-message" role="alert">
                  {renameError}
                </p>
              {/if}
            </form>
          {:else}
            <span class="category-label">
              <span class="category-name">{category}</span>
              {#if category === fallbackCategory}
                <small>Default for unrecognized expenses</small>
              {/if}
            </span>
            <span class="category-actions">
              <button
                type="button"
                class="clear-filter-button"
                aria-label={`Rename ${category}`}
                data-rename={category}
                disabled={pending}
                onclick={() => startRenaming(category)}
              >
                Rename
              </button>
              {#if category !== fallbackCategory}
                <button
                  type="button"
                  class="clear-filter-button"
                  aria-label={`Remove ${category}`}
                  data-remove={category}
                  disabled={pending}
                  onclick={(event) => remove(category, event)}
                >
                  Remove
                </button>
              {/if}
            </span>
          {/if}
        </li>
      {/each}
    </ul>
    <form class="category-form" onsubmit={add}>
      <label for="newCategoryName">New category name</label>
      <div class="category-form-controls">
        <input
          bind:this={nameInput}
          bind:value={name}
          id="newCategoryName"
          type="text"
          autocomplete="off"
          aria-describedby={error ? "categoryError" : undefined}
          disabled={pending}
        />
        <button type="submit" disabled={pending}>Add</button>
      </div>
    </form>
    {#if error}
      <p id="categoryError" class="error-message" role="alert">{error}</p>
    {/if}
  </section>
</details>
