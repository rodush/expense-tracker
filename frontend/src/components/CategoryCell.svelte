<script>
  import { tick } from "svelte";

  let { value = "", options = [], label, onsave } = $props();
  let editing = $state(false);
  let pending = $state(null);
  let error = $state("");
  let select = $state();
  let button = $state();

  async function open() {
    error = "";
    editing = true;
    await tick();
    select?.focus();
    // Open the list on the same click. Arrow keys then move within the list
    // instead of saving each category they pass over.
    try {
      select?.showPicker?.();
    } catch {
      // The focused select still works when the picker cannot be opened.
    }
  }

  async function close() {
    editing = false;
    await tick();
    button?.focus();
  }

  async function save(event) {
    const category = event.currentTarget.value;
    pending = category;
    try {
      await onsave(category);
    } catch (failure) {
      error =
        failure instanceof Error
          ? failure.message
          : "Unable to change the category.";
    } finally {
      pending = null;
      // Return focus to the cell unless the user has already moved elsewhere.
      const focusWasLost = [select, document.body].includes(
        document.activeElement,
      );
      if (focusWasLost) await close();
      else editing = false;
    }
  }

  function handleKeydown(event) {
    if (event.key !== "Escape") return;
    event.preventDefault();
    close();
  }

  function handleBlur() {
    if (pending === null) editing = false;
  }
</script>

{#if !options.length}
  {value}
{:else if editing}
  <select
    bind:this={select}
    class="category-select"
    aria-label={`Category for ${label}`}
    aria-busy={pending !== null}
    disabled={pending !== null}
    value={pending ?? value}
    onchange={save}
    onkeydown={handleKeydown}
    onblur={handleBlur}
  >
    {#if !options.includes(value)}
      <option {value} disabled>{value}</option>
    {/if}
    {#each options as option (option)}
      <option value={option}>{option}</option>
    {/each}
  </select>
{:else}
  <button
    bind:this={button}
    type="button"
    class="category-button"
    aria-label={`${value}, change category for ${label}`}
    onclick={open}
  >
    {value}
    <span aria-hidden="true">▾</span>
  </button>
{/if}
{#if error}
  <small class="category-error" role="alert">{error}</small>
{/if}
