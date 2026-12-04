'use strict';

/* Kehys: tarkastimen välilehdet. Valinta on selaimen oma radioryhmä, joten
 * nuolinäppäimet ja ruudunlukija toimivat ilman omaa näppäinkäsittelyä. */
(function (root) {
  const TABS = ['people', 'cut', 'sound', 'package', 'inserts', 'project'];

  /* Puhujat ensin, kunnes jokaisella raidalla on tehtävä; sitten leikkaus. */
  function firstTab(state) {
    const tracks = (state && state.tracks) || [];
    const assigned = tracks.length > 0 && tracks.every(
      (t) => t.config && t.config.role !== 'unused');
    return assigned ? 'cut' : 'people';
  }

  function create(doc) {
    let opened = null;
    const radios = () => Array.from(doc.querySelectorAll('input[name="inspector-tab"]'));

    function select(tab) {
      radios().forEach((radio) => { radio.checked = radio.value === tab; });
      doc.querySelectorAll('[data-tab]').forEach((panel) => {
        panel.classList.toggle('hidden', panel.dataset.tab !== tab);
      });
    }

    radios().forEach((radio) => radio.addEventListener('change', () => select(radio.value)));

    /* Tiedostovalikko sulkeutuu valinnan jälkeen ja muualle napsautettaessa;
     * otsikon oma napsautus jää selaimen avattavaksi. */
    const menu = doc.getElementById && doc.getElementById('file-menu');
    if (menu) {
      doc.addEventListener('click', (e) => {
        if (e.target !== menu.querySelector('summary')) menu.open = false;
      });
    }
    select('people');

    return {
      select,
      /* Vain uusi projekti valitsee välilehden: tilan päivitys ei siirrä. */
      project(state) {
        if (!state || !state.xml_path || state.xml_path === opened) return;
        opened = state.xml_path;
        select(firstTab(state));
      },
    };
  }

  const Shell = { TABS, firstTab, create };
  if (typeof module !== 'undefined' && module.exports) module.exports = Shell;
  else {
    Shell.page = create(root.document);
    root.Shell = Shell;
  }
}(typeof window !== 'undefined' ? window : this));
