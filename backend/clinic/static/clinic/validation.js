/* Load with defer on account, catalog and POS forms. Django remains authoritative. */
(function (root) {
  'use strict';
  const rules = {
    phone: { max: 11, mode: 'numeric', edit: /^[0-9]{0,11}$/, complete: /^09[0-9]{9}$/, message: 'Enter exactly 11 digits starting with 09.' },
    quantity: { max: 10, mode: 'numeric', edit: /^[0-9]{0,10}$/, complete: /^[0-9]+$/, message: 'Enter a positive whole-number quantity.', min: 1 },
    stock: { max: 10, mode: 'numeric', edit: /^[0-9]{0,10}$/, complete: /^[0-9]+$/, message: 'Enter a whole number of zero or more.', min: 0 },
    adjustment: { max: 11, mode: 'text', edit: /^-?[0-9]{0,10}$/, complete: /^-?[0-9]+$/, message: 'Enter a nonzero whole-number adjustment.', nonzero: true },
    money: { max: 13, mode: 'decimal', edit: /^[0-9]{0,10}(?:\.[0-9]{0,2})?$/, complete: /^[0-9]+(?:\.[0-9]{1,2})?$/, message: 'Enter an amount above zero with at most two decimal places.', min: 0.01 }
  };
  function allowedEdit(kind, value) { return !!rules[kind]?.edit.test(value); }
  function validationMessage(kind, value, required) {
    const rule = rules[kind];
    if (!value) return required ? 'This field is required.' : '';
    if (!rule.complete.test(value)) return rule.message;
    if (kind !== 'phone' && (Number(value) > (kind === 'money' ? 9999999999.99 : 2147483647) || Number(value) < -2147483647)) return 'This value exceeds the supported limit.';
    if (rule.min !== undefined && Number(value) < rule.min || rule.nonzero && Number(value) === 0) return rule.message;
    return '';
  }
  function attach(input, kind) {
    const rule = rules[kind];
    if (!rule || input.dataset.validationReady) return;
    input.dataset.validationReady = 'true';
    input.type = kind === 'phone' ? 'tel' : 'text';
    input.inputMode = rule.mode;
    input.maxLength = rule.max;
    if (kind === 'phone') { input.pattern = '09[0-9]{9}'; input.autocomplete = 'tel-national'; }
    let last = allowedEdit(kind, input.value) ? input.value : '';
    function insertion(text) { return input.value.slice(0, input.selectionStart ?? input.value.length) + text + input.value.slice(input.selectionEnd ?? input.value.length); }
    input.addEventListener('beforeinput', event => {
      if (event.data && !allowedEdit(kind, insertion(event.data))) event.preventDefault();
    });
    input.addEventListener('paste', event => {
      if (!allowedEdit(kind, insertion(event.clipboardData.getData('text')))) event.preventDefault();
    });
    function check() { input.setCustomValidity(validationMessage(kind, input.value, input.required)); }
    input.addEventListener('input', () => {
      if (!allowedEdit(kind, input.value)) input.value = last;
      else last = input.value;
      check();
    });
    input.addEventListener('blur', check);
    check();
  }
  function init(container) {
    const names = { phone: 'phone', quantity: 'quantity', stock_quantity: 'stock', reorder_minimum: 'stock', target_stock: 'stock', delta: 'adjustment', price: 'money', amount: 'money', cash_tendered: 'money' };
    container.querySelectorAll('input').forEach(input => attach(input, input.dataset.validate || names[input.name]));
  }
  const api = { init, allowedEdit, validationMessage };
  if (typeof module !== 'undefined') module.exports = api;
  if (root.document) { root.RydonValidation = api; if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => init(document)); else init(document); }
})(typeof window !== 'undefined' ? window : globalThis);
