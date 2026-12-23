/* Keeps the contents list (nav.side) where the reader left it when they go to another page, with the
 * parts they closed (its <details>) still closed.
 *
 * Load it straight after the list, without defer, so that the list is in place before it is drawn.
 * Each section has a list of its own, so each section's place is kept apart. */
(function () {
  var nav = document.querySelector("nav.side");
  if (!nav || !nav.children.length) return;
  var key = "sidenav:" + nav.querySelector("b, summary").textContent;

  // Before the scroll position, which depends on what is open. Kept between visits.
  nav.querySelectorAll("details").forEach(function (part) {
    var partKey = "sidenav-closed:" + part.querySelector("summary").textContent;
    try { if (localStorage.getItem(partKey)) part.open = false; } catch (e) {}
    part.addEventListener("toggle", function () {
      try {
        if (part.open) localStorage.removeItem(partKey);
        else localStorage.setItem(partKey, "1");
      } catch (e) {}
    });
  });

  // Storage can be refused (private browsing): the list then starts at the top, as without this.
  try { nav.scrollTop = Number(sessionStorage.getItem(key)) || 0; } catch (e) {}

  // Arriving by another link, the current page's entry may be out of sight: bring it in. Only the
  // list is scrolled, and on a narrow screen, where it is laid out in full, nothing is.
  var here = nav.querySelector("a.here");
  if (here && !here.closest("details:not([open])")) {
    var entry = here.getBoundingClientRect();
    var list = nav.getBoundingClientRect();
    var above = list.top - entry.top;
    var below = entry.bottom - Math.min(list.bottom, window.innerHeight);
    if (above > 0) nav.scrollTop -= above + 12;
    else if (below > 0) nav.scrollTop += below + 12;
  }

  window.addEventListener("pagehide", function () {
    try { sessionStorage.setItem(key, nav.scrollTop); } catch (e) {}
  });
})();
