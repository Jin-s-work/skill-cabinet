/* Small screens compare the same event in place; wide screens show both figures. */
(() => {
  const group = document.querySelector('.figure-switch');
  const buttons = [...group.querySelectorAll('button')];
  const media = matchMedia('(max-width:700px)');
  let selected = buttons[0].getAttribute('aria-controls');
  function render() {
    group.hidden = !media.matches;
    for (const button of buttons) {
      const id = button.getAttribute('aria-controls');
      button.setAttribute('aria-pressed', String(id === selected));
      document.getElementById(id).hidden = media.matches && id !== selected;
    }
  }
  function syncHash() {
    const id = location.hash.slice(1);
    if (buttons.some(button => button.getAttribute('aria-controls') === id)) selected = id;
    render();
  }
  for (const button of buttons) button.addEventListener('click', () => {
    selected = button.getAttribute('aria-controls');
    render();
  });
  media.addEventListener('change', render);
  window.addEventListener('hashchange', syncHash);
  syncHash();
})();
