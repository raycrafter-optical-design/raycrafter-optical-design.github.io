/* The picture carousel of the home page. It never moves by itself: the dots, the arrow keys and a
   swipe move it. Without the script the pictures still scroll sideways, and each dot is a link to
   its picture. */
(function () {
  for (const carousel of document.querySelectorAll(".carousel")) {
    const track = carousel.querySelector(".slides");
    const slides = [...track.children];
    const dots = [...carousel.querySelectorAll(".dots a")];
    const left = (i) => slides[i].offsetLeft - slides[0].offsetLeft;
    // The slide nearest the left edge of the track.
    const current = () => {
      let nearest = 0;
      slides.forEach((slide, i) => {
        if (Math.abs(left(i) - track.scrollLeft) < Math.abs(left(nearest) - track.scrollLeft)) nearest = i;
      });
      return nearest;
    };
    const mark = (i = current()) => dots.forEach((dot, n) => dot.toggleAttribute("aria-current", n === i));
    const show = (i) => {
      i = (i + slides.length) % slides.length;
      const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      track.scrollTo({ left: left(i), behavior: still ? "auto" : "smooth" });
      mark(i);
    };
    dots.forEach((dot, i) => dot.addEventListener("click", (event) => { event.preventDefault(); show(i); }));
    track.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft") { event.preventDefault(); show(current() - 1); }
      if (event.key === "ArrowRight") { event.preventDefault(); show(current() + 1); }
    });
    // Mark the dot once a scroll has come to rest, so a dot just clicked is not unmarked on the way.
    let resting;
    track.addEventListener("scroll", () => {
      clearTimeout(resting);
      resting = setTimeout(mark, 120);
    }, { passive: true });
    mark();
  }
})();
