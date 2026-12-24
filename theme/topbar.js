/* The top bar of every RayCrafter site: the docs, the Zemax comparison and the tissue phantom.
 *
 * Load it as the first thing in <body>, without defer, so the bar is drawn before the page:
 *
 *   <script src="https://raycrafter.org/theme/topbar.js" data-section="validation"></script>
 *
 * data-section names the current section: about, guide, teaching, validation or install (none on
 * the home page). Install is a button at the right of the bar, not one of the section tabs. The
 * links are written from the script's own address, so a local copy of the docs links to its own
 * pages. The style is in theme.css beside this file.
 *
 * Before the bar comes a "Skip to content" link, seen only when it has the keyboard's focus. It
 * goes to the page's <main>, or else to whatever follows the bar.
 */
(function () {
  var SECTIONS = [
    ["about", "About", "about.html"],
    ["guide", "User guide", "guide.html"],
    ["teaching", "Teaching", "teaching.html"],
    ["validation", "Validation", "validation.html"]
  ];
  var GITHUB = "https://github.com/raycrafter-optical-design/raycrafter";
  var ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>';

  var script = document.currentScript;
  var root = script.src.replace(/theme\/topbar\.js(\?.*)?$/, "");
  var current = script.getAttribute("data-section");

  var links = SECTIONS.map(function (s) {
    var mark = s[0] === current ? ' aria-current="page"' : "";
    return '<a href="' + root + s[2] + '"' + mark + ">" + s[1] + "</a>";
  }).join("");
  var install = '<a class="rc-install" href="' + root + 'install.html"' +
    (current === "install" ? ' aria-current="page"' : "") + ">Install</a>";

  var skip = document.createElement("a");
  skip.className = "rc-skip";
  skip.href = "#content";
  skip.textContent = "Skip to content";
  skip.addEventListener("click", function (event) {
    var target = document.querySelector("main, [role=main]") || bar.nextElementSibling;
    while (target && target.tagName === "SCRIPT") target = target.nextElementSibling;
    if (!target) return;
    event.preventDefault();
    target.setAttribute("tabindex", "-1");
    target.focus();
    target.scrollIntoView();
  });

  var bar = document.createElement("div");
  bar.className = "rc-topbar";
  bar.setAttribute("role", "banner");
  bar.innerHTML = '<div class="rc-in">' +
    '<a class="rc-brand" href="' + root + 'index.html"><b>RayCrafter</b></a>' +
    '<nav class="rc-sections" aria-label="Sections">' + links + "</nav>" +
    install +
    '<a class="rc-github" href="' + GITHUB + '" title="RayCrafter on GitHub" aria-label="RayCrafter on GitHub">' + ICON + "</a>" +
    "</div>";
  script.parentNode.insertBefore(skip, script);
  script.parentNode.insertBefore(bar, script);
})();
