(async () => {
  const section = document.getElementById('visitor-stats');
  if (!section) return;

  let data;
  try {
    const response = await fetch(section.dataset.source);
    if (!response.ok) return;
    data = await response.json();
  } catch {
    return;
  }

  const buttons = [...section.querySelectorAll('[data-period]')];
  const list = section.querySelector('.visitor-countries');
  const number = new Intl.NumberFormat('en');
  const updated = new Date(data.updatedAt).toLocaleString('en', {
    month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short',
  });

  function show(period) {
    const stats = data.periods[period];
    for (const button of buttons) button.setAttribute('aria-pressed', String(button.dataset.period === period));
    section.querySelector('#visitor-period-note').textContent = stats.label + ' · Updated ' + updated;
    section.querySelector('#visitor-total').textContent = number.format(stats.total);
    section.querySelector('#visitor-views').textContent = number.format(stats.views);
    section.querySelector('#visitor-scroll-note').hidden = stats.countries.length <= 5;
    list.replaceChildren(...stats.countries.map(({ name, code, count }) => {
      const row = document.createElement('li');
      row.className = 'visitor-country';
      const label = document.createElement('span');
      if (code) {
        const flag = document.createElement('span');
        flag.className = 'visitor-country-flag';
        flag.setAttribute('aria-hidden', 'true');
        flag.textContent = String.fromCodePoint(...[...code].map(letter => 0x1f1e6 + letter.charCodeAt(0) - 65));
        label.append(flag);
      }
      label.append(name);
      const value = document.createElement('span');
      value.textContent = number.format(count);
      row.append(label, value);
      return row;
    }));
    list.scrollTop = 0;
  }

  for (const button of buttons) button.addEventListener('click', () => show(button.dataset.period));
  show('month');
  section.hidden = false;
})();
