/* The picture carousel of the home page. It moves on by itself: a clip is played to its end, a
   picture stays for five seconds. Once the reader moves it (the dots, the arrow keys or a swipe)
   it stays where they put it. Without the script the pictures still scroll sideways, each dot is a
   link to its picture, and the clip loops. */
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
    // The automatic moving. `on` is the slide it has arrived at, which current() lags behind.
    let auto = true, on = 0, timer;
    const clip = (i) => slides[i].querySelector("video");
    const wait = () => { timer = setTimeout(() => advance(on + 1), 5000); };
    // Play a clip from its start. If the browser will not play it, treat it as a picture.
    const play = (video) => {
      video.currentTime = 0;
      video.play().catch(() => { if (auto && clip(on) === video) { clearTimeout(timer); wait(); } });
    };
    const advance = (i) => {
      on = i % slides.length;
      show(on);
      if (clip(on)) play(clip(on)); else wait();
    };
    const stop = () => {
      if (!auto) return;
      auto = false;
      clearTimeout(timer);
      // Left to the reader, a clip loops again.
      for (const video of carousel.querySelectorAll("video")) {
        video.loop = true;
        if (video.ended) video.play().catch(() => {});
      }
    };
    const show = (i) => {
      i = (i + slides.length) % slides.length;
      const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      track.scrollTo({ left: left(i), behavior: still ? "auto" : "smooth" });
      mark(i);
    };
    dots.forEach((dot, i) => dot.addEventListener("click", (event) => { event.preventDefault(); stop(); show(i); }));
    track.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft") { event.preventDefault(); stop(); show(current() - 1); }
      if (event.key === "ArrowRight") { event.preventDefault(); stop(); show(current() + 1); }
    });
    // A sideways swipe, on a touch screen or a trackpad. Scrolling down the page is not one.
    track.addEventListener("wheel", (event) => {
      if (Math.abs(event.deltaX) > Math.abs(event.deltaY) || (event.shiftKey && event.deltaY)) stop();
    }, { passive: true });
    let touch;
    track.addEventListener("touchstart", (event) => { touch = event.touches[0]; }, { passive: true });
    track.addEventListener("touchmove", (event) => {
      const now = event.touches[0];
      if (Math.abs(now.clientX - touch.clientX) > Math.abs(now.clientY - touch.clientY)) stop();
    }, { passive: true });
    // Mark the dot once a scroll has come to rest, so a dot just clicked is not unmarked on the way.
    let resting;
    track.addEventListener("scroll", () => {
      clearTimeout(resting);
      resting = setTimeout(mark, 120);
    }, { passive: true });
    mark();

    for (const video of carousel.querySelectorAll("video")) {
      video.loop = false; // a clip that loops never ends
      video.addEventListener("ended", () => { if (auto && clip(on) === video) advance(on + 1); });
    }
    if (clip(0)) clip(0).play().catch(wait); else wait();
  }
})();
