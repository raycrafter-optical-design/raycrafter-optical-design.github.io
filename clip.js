/* The home page's clip. It plays, silently and in a loop, while it is in view, and its button pauses
   it. For a reader who asks for reduced motion it does not start: the button then plays it. Without
   this script the clip's first frame is shown as a still picture. */
(function () {
  for (const clip of document.querySelectorAll(".clip")) {
    const video = clip.querySelector("video");
    const button = clip.querySelector("button");
    let wanted = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const label = () => { button.textContent = video.paused ? "Play" : "Pause"; };
    button.hidden = false;
    button.addEventListener("click", () => {
      wanted = video.paused;
      if (wanted) video.play(); else video.pause();
    });
    video.addEventListener("play", label);
    video.addEventListener("pause", label);
    new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting && wanted) video.play().catch(() => {});
      else video.pause();
    }, { threshold: 0.25 }).observe(video);
    label();
  }
})();
