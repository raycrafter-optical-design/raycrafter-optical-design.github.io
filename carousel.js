/* The picture carousel of the home page. It never moves by itself: the arrows, the dots, the arrow
   keys and a swipe move it. Without the script the pictures still scroll sideways. */
(function () {
  for (const carousel of document.querySelectorAll(".carousel")) {
    const track = carousel.querySelector(".slides");
    const slides = [...track.children];
    const dots = [...carousel.querySelectorAll(".dots a")];
    const current = () => Math.round(track.scrollLeft / track.clientWidth);
    const show = (i) => {
      i = (i + slides.length) % slides.length;
      const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      track.scrollTo({ left: i * track.clientWidth, behavior: still ? "auto" : "smooth" });
    };
    const mark = () => dots.forEach((dot, i) => dot.toggleAttribute("aria-current", i === current()));
    carousel.querySelector(".prev").addEventListener("click", () => show(current() - 1));
    carousel.querySelector(".next").addEventListener("click", () => show(current() + 1));
    dots.forEach((dot, i) => dot.addEventListener("click", (event) => { event.preventDefault(); show(i); }));
    track.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft") { event.preventDefault(); show(current() - 1); }
      if (event.key === "ArrowRight") { event.preventDefault(); show(current() + 1); }
    });
    track.addEventListener("scroll", () => requestAnimationFrame(mark), { passive: true });
    mark();
  }
})();
