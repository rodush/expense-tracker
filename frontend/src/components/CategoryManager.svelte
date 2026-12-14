<script>
  import { tick } from "svelte";

  let { categories, fallbackCategory, onadd, onremove } = $props();
  let name = $state("");
  let pending = $state(false);
  let error = $state("");
  let nameInput = $state();
  let list = $state();

  const removeButtons = () => [...list.querySelectorAll("button")];

  // Runs one change at a time, then puts the focus back unless the user has
  // already moved elsewhere.
  async function run(change, fallbackMessage, focusTarget) {
    const trigger = document.activeElement;
    pending = true;
    error = "";
    try {
      await change();
    } catch (failure) {
      error = failure instanceof Error ? failure.message : fallbackMessage;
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
          buttons.find((button) => button.dataset.category === category) ??
          buttons[position] ??
          buttons.at(-1) ??
          nameInput
        );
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
      Removing a category keeps past expenses as they are; it just can no longer
      be assigned. Added categories are used when new statements are categorized
      by the AI service (the offline keyword fallback only knows its built-in
      names).
    </p>
    <ul bind:this={list} class="category-list" aria-label="Categories">
      {#each categories as category (category)}
        <li>
          <span class="category-name">{category}</span>
          {#if category === fallbackCategory}
            <small>Default for unrecognized expenses</small>
          {:else}
            <button
              type="button"
              class="clear-filter-button"
              aria-label={`Remove ${category}`}
              data-category={category}
              disabled={pending}
              onclick={(event) => remove(category, event)}
            >
              Remove
            </button>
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
