(() => {
  const refresh = document.querySelector('[data-refresh-categories]');
  if (refresh) refresh.addEventListener('click', async () => {
    const select = document.getElementById('id_catalog_category');
    const message = document.querySelector('[data-category-message]');
    const previous = select.value;
    refresh.disabled = true; message.textContent = 'Loading categories…';
    try {
      const response = await fetch(refresh.dataset.url, {headers:{Accept:'application/json'}});
      if (!response.ok) throw new Error();
      const {categories} = await response.json();
      select.replaceChildren(new Option('Select a category', ''));
      categories.forEach(category => select.add(new Option(category.name, category.id)));
      if (categories.some(category => String(category.id) === previous)) select.value = previous;
      message.textContent = 'Categories updated. Choose the category for this product.';
    } catch (_) { message.textContent = 'Could not load categories. Try again.'; }
    finally { refresh.disabled = false; }
  });
})();

const workspaceMenu=document.querySelector("[data-workspace-menu]");
if(workspaceMenu && window.matchMedia("(max-width:760px)").matches) workspaceMenu.open=false;
