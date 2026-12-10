(() => {
  document.querySelectorAll('[data-booking]').forEach(form => {
    const date = form.elements.date, service = form.elements.service, time = form.elements.time;
    const customer = form.elements.customer, message = form.querySelector('.availability-message');
    const commit = form.querySelector('[data-commit]');
    let controller;
    async function refresh() {
      if (controller) controller.abort();
      controller = new AbortController();
      const active = controller;
      time.replaceChildren(new Option('Select an available time', ''));
      time.disabled = true; commit.disabled = true;
      if (!date.value || !service.value) { message.textContent = 'Choose a service and date to see available times.'; return; }
      message.textContent = 'Checking available times…';
      const params = new URLSearchParams({date: date.value, service: service.value});
      if (customer && customer.value) params.set('customer', customer.value);
      if (form.dataset.appointment) params.set('appointment', form.dataset.appointment);
      try {
        const response = await fetch(`${form.dataset.availabilityUrl}?${params}`, {signal: active.signal, headers: {'Accept': 'application/json'}});
        if (!response.ok) throw new Error('Unavailable');
        const data = await response.json();
        if (active !== controller) return;
        data.slots.forEach(slot => time.add(new Option(slot.label, slot.value)));
        time.disabled = false; commit.disabled = !data.slots.length;
        message.textContent = data.slots.length ? 'Choose an available time below. Availability is confirmed when you save.' : 'No available times. Please choose another date.';
      } catch (error) {
        if (error.name === 'AbortError') return;
        message.textContent = 'Could not load times. Use “Refresh available times” to try again.';
      }
    }
    [date, service, customer].filter(Boolean).forEach(field => field.addEventListener('change', refresh));
  });
  document.querySelectorAll('form').forEach(form => {
    form.addEventListener('submit', event => {
      if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) { event.preventDefault(); return; }
      if (event.submitter && event.submitter.value === 'load') return;
      // Preserve named submitters (review decisions) in the submitted form data.
      if (form.dataset.submitting) { event.preventDefault(); return; }
      form.dataset.submitting = 'true';
      form.querySelectorAll('[data-commit]').forEach(button => { button.disabled = true; button.textContent = 'Saving…'; });
    });
  });
  window.addEventListener('pageshow', event => { if (event.persisted) window.location.reload(); });
})();
