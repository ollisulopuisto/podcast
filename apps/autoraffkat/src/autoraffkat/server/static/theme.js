'use strict';

/* Seuraa järjestelmän ulkoasua (vaalea/tumma): asettaa data-theme-attribuutin
   <html>:ään ennen ensimmäistä piirtoa ja päivittää sen kun järjestelmä
   vaihtaa. Selkeän tokens.css (selkea.css) lukee attribuutin. Piirtokoodi
   kuuntelee 'selkea-theme'-tapahtumaa, koska canvas ei seuraa CSS:ää. */
(() => {
  const query = window.matchMedia('(prefers-color-scheme: dark)');
  const apply = () => {
    document.documentElement.dataset.theme = query.matches ? 'dark' : 'light';
    document.dispatchEvent(new Event('selkea-theme'));
  };
  apply();
  query.addEventListener('change', apply);
})();
