// The theme of the page, set before anything is drawn (so that a light page does not flash dark
// first): what was chosen in the page, else what the system prefers. app.js changes it.
(function () {
  var kept = null;
  try {
    kept = localStorage.getItem('strings-separator.theme');
  } catch (error) { /* a browser that keeps nothing: the system's */ }
  var light = window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches;
  document.documentElement.dataset.theme = kept === 'light' || kept === 'dark' ? kept : (light ? 'light' : 'dark');
})();
