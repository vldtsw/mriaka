// The Now page: the sun block. The page is built once an hour, so the dot on the arc and "Sunset in …" are right only
// at the build time. This script computes them again for the time the page is open (the same rule as
// build.sun_state) and every minute after that. Without JavaScript the page still shows the build-time values.
(() => {
  const block = document.getElementById("sun");
  if (!block) return;
  const sunrise = new Date(block.dataset.sunrise);
  const sunset = new Date(block.dataset.sunset);
  const nextSunrise = new Date(block.dataset.nextSunrise);
  const path = document.getElementById("sun-path");
  const dot = document.getElementById("sun-dot");
  const text = document.getElementById("sun-text");
  // The arc in templates/index.html.j2: centre (48, 36), radii 42 × 32.
  const CX = 48, CY = 36, RX = 42, RY = 32;

  const duration = (ms) => {
    const minutes = Math.floor(ms / 60000);
    const h = Math.floor(minutes / 60), m = minutes % 60;
    return h ? `${h} h ${m} min` : `${m} min`;
  };

  const update = () => {
    const at = new Date();
    // After the next sunrise the page is a day old: keep the build-time values (a new build comes every hour).
    if (at >= nextSunrise) return;
    if (at >= sunrise && at < sunset) {
      const angle = Math.PI * ((at - sunrise) / (sunset - sunrise));
      const x = (CX - RX * Math.cos(angle)).toFixed(1);
      const y = (CY - RY * Math.sin(angle)).toFixed(1);
      path.setAttribute("d", `M6 36 A 42 32 0 0 1 ${x} ${y}`);
      dot.setAttribute("cx", x);
      dot.setAttribute("cy", y);
      dot.classList.remove("hidden");
      text.textContent = `Sunset in ${duration(sunset - at)}`;
    } else {
      path.setAttribute("d", "");
      dot.classList.add("hidden");
      text.textContent = `Sunrise in ${duration((at < sunrise ? sunrise : nextSunrise) - at)}`;
    }
  };

  update();
  setInterval(update, 60000);
})();
