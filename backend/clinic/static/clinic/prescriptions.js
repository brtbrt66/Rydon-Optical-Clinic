(() => {
  document.querySelectorAll('[data-print-prescription]').forEach(button => button.addEventListener('click', () => window.print()));
  const add=document.querySelector('[data-add-field]');
  if (!add) return;
  const total=document.querySelector('#id_fields-TOTAL_FORMS');
  add.addEventListener('click', () => {
    const count=Number(total.value);
    if (count >= 50) {document.querySelector('[data-field-status]').textContent='A form supports up to 50 fields.';return;}
    const markup=document.querySelector('[data-empty-field]').innerHTML.replace(/__prefix__/g,String(count));
    document.querySelector('[data-field-list]').insertAdjacentHTML('beforeend',markup);
    total.value=String(count+1);
    document.querySelector('[data-field-status]').textContent='New field added at the end of the form.';
  });
})();
