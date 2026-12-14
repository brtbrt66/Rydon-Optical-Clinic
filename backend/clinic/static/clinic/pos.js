(() => {
  const add=document.querySelector('[data-add-item]');
  if(add) add.addEventListener('click',()=>{
    const total=document.querySelector('#id_items-TOTAL_FORMS'),count=Number(total.value);
    if(count>=30){document.querySelector('[data-pos-message]').textContent='A sale supports up to 30 products.';return;}
    document.querySelector('[data-item-list]').insertAdjacentHTML('beforeend',document.querySelector('[data-empty-item]').innerHTML.replace(/__prefix__/g,String(count)));
    total.value=String(count+1);
  });
  const sale=document.querySelector('[data-pos-form]');
  if(sale){
    let controller;
    sale.elements.customer.addEventListener('change',async()=>{
      if(controller)controller.abort();controller=new AbortController();const active=controller;
      const select=sale.elements.prescription,message=sale.querySelector('[data-pos-message]');
      select.replaceChildren(new Option('Use latest finalized prescription when required',''));
      const review=sale.querySelector('[value="review"]');review.disabled=true;
      try{
        const response=await fetch(sale.dataset.prescriptionsUrl+'?'+new URLSearchParams({customer:sale.elements.customer.value}),{signal:active.signal});
        if(!response.ok)throw new Error();const data=await response.json();
        if(active!==controller)return;
        data.prescriptions.forEach(rx=>select.add(new Option(rx.label,rx.id)));message.textContent='Customer prescription choices updated.';
      }catch(error){if(error.name!=='AbortError')message.textContent='Could not load prescriptions. Use the refresh button to try again.';}
      finally{if(active===controller)review.disabled=false;}
    });
  }
  const payment=document.querySelector('[data-payment-form]');
  if(payment){
    function update(){const cash=payment.elements.method.value==='cash';payment.elements.cash_tendered.disabled=!cash;payment.elements.cash_tendered.required=cash;payment.elements.gcash_reference.disabled=cash;payment.elements.gcash_reference.required=!cash;}
    payment.elements.method.addEventListener('change',update);update();
  }
})();
