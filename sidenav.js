/* Keeps the contents list (nav.side) where the reader left it when they go to another page, with the
 * parts they closed (its <details>) still closed.
 *
 * Load it straight after the list, without defer, so that the list is in place before it is drawn.
 * Each section has a list of its own, so each section's place is kept apart. */
(function () {
  var nav = document.querySelector("nav.side");
  if (!nav || !nav.children.length) return;
  var key = "sidenav:" + nav.querySelector("b, summary").textContent;

  // On a narrow screen the list would push the page far down, so it starts folded behind a button
  // that names the current page. On a wide screen the button is hidden (style.css) and the fold
  // does nothing. Without this script the list is simply shown in full.
  var current = nav.querySelector("a.here");
  var toggle = document.createElement("button");
  toggle.type = "button";
  toggle.className = "nav-toggle";
  toggle.setAttribute("aria-expanded", "false");
  var label = document.createElement("span");
  label.textContent = "Contents";
  if (current) {
    var name = document.createElement("i");
    name.textContent = " · " + current.textContent;
    label.append(name);
  }
  toggle.append(label);
  nav.prepend(toggle);
  nav.classList.add("folded");
  toggle.addEventListener("click", function () {
    var folded = nav.classList.toggle("folded");
    toggle.setAttribute("aria-expanded", String(!folded));
  });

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
