const form = document.getElementById('f');
const status = document.getElementById('status');
const btn = form.querySelector('button');

form.addEventListener('submit', async (e) => {
  e.preventDefault();                       // страница не перезагружается
  if (!form.reportValidity()) return;       // браузерная проверка

  const data = Object.fromEntries(new FormData(form));
  data.agree = form.agree.checked;
  data.seats = Number(data.seats);

  btn.disabled = true;
  status.className = '';
  status.textContent = '';

  try {
    const res = await fetch('/api/submit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data)
    });
    const j = await res.json();
    if (res.ok && j.ok) {
      status.className = 'ok';
      status.textContent = `Заявка принята! Номер ${j.id}. Всего участников: ${j.total}.`;
      form.reset();
    } else {
      status.className = 'err';
      status.textContent = 'Ошибка: ' + (j.error || res.status);
    }
  } catch (err) {
    status.className = 'err';
    status.textContent = 'Сбой сети: ' + err.message;
  } finally {
    btn.disabled = false;
  }
});
