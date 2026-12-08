/* Use the same real destinations for static builds, bookmarks and new tabs. */
(() => {
  const root = new URL('.', document.currentScript.src);
  const skills = [
    ['Ganum', 'practice/index.html#skill/ganum/personal'],
    ['Anmok', 'anmok-before-after.html'],
    ['Dint', 'lab.html?skill=dint'],
    ['Seme', 'lab.html?skill=seme'],
    ['Parcel', 'lab.html?skill=parcel']
  ];

  class WorkshopHeader extends HTMLElement {
    connectedCallback() {
      const lab = new URL(location.href).searchParams.get('skill') || 'dint';
      const active = this.getAttribute('skill') || (lab === 'submission' ? 'parcel' : lab);
      const bar = document.createElement('div');
      bar.className = 'ws-bar';
      const shelf = document.createElement('a');
      shelf.className = 'ws-home';
      shelf.href = new URL('index.html#shelf', root);
      shelf.setAttribute('aria-label', 'Royce’s Workshop · 스킬 목록');
      shelf.textContent = 'Royce’s Workshop';
      const nav = document.createElement('nav');
      nav.className = 'ws-skills';
      nav.setAttribute('aria-label', '작업실 스킬');
      for (const [name, route] of skills) {
        const link = document.createElement('a');
        link.href = new URL(route, root);
        link.textContent = name;
        if (active === name.toLowerCase()) link.setAttribute('aria-current', 'page');
        nav.append(link);
      }
      bar.append(shelf, nav);
      this.replaceChildren(bar);
    }
  }
  customElements.define('workshop-header', WorkshopHeader);
})();
