// The Now page: the sun block. The page is built once an hour, so the dot on the arc and "Sunset in …" are right only
// at the build time. This script computes them again for the time the page is open (the same rules as
// build.sun_state and build.moon_state) and every minute after that. By day the arc shows the sun, at night the moon
// between its own rise and set. The moon's phase is drawn at build time: it changes by less than 1 % an hour.
// Without JavaScript the page still shows the build-time values.
(() => {
  const block = document.getElementById("sun");
  if (!block) return;
  const sunrise = new Date(block.dataset.sunrise);
  const sunset = new Date(block.dataset.sunset);
  const nextSunrise = new Date(block.dataset.nextSunrise);
  const path = document.getElementById("sun-path");
  const dot = document.getElementById("sun-dot");
  const text = document.getElementById("sun-text");
  const moon = document.getElementById("moon");
  const moonPath = document.getElementById("moon-path");
  const moonText = document.getElementById("moon-text");
  const moonEvents = JSON.parse(block.dataset.moonEvents).map((e) => ({ time: new Date(e.time), kind: e.kind }));
  const lit = `${block.dataset.moonLit} % lit`;
  const clock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: block.dataset.tz });
  // The arc in templates/index.html.j2: centre (48, 36), radii 42 × 32.
  const CX = 48, CY = 36, RX = 42, RY = 32;

  const duration = (ms) => {
    const minutes = Math.floor(ms / 60000);
    const h = Math.floor(minutes / 60), m = minutes % 60;
    return h ? `${h} h ${m} min` : `${m} min`;
  };

  // The point on the arc after `fraction` of the way from the left end (rise) to the right end (set).
  const point = (fraction) => {
    const angle = Math.PI * fraction;
    return [(CX - RX * Math.cos(angle)).toFixed(1), (CY - RY * Math.sin(angle)).toFixed(1)];
  };

  // The moon at night: on the arc between its rise and its set, else at the left end until it rises.
  const updateMoon = (at) => {
    const last = moonEvents.filter((e) => e.time <= at).pop();
    const following = moonEvents.filter((e) => e.time > at);
    if (last && last.kind === "rise" && following.length && following[0].kind === "set") {
      const set = following[0].time;
      const [x, y] = point((at - last.time) / (set - last.time));
      moonPath.setAttribute("d", `M6 36 A 42 32 0 0 1 ${x} ${y}`);
      moon.setAttribute("transform", `translate(${x} ${y})`);
      moon.classList.remove("opacity-50");
      moonText.textContent = `Moonset in ${duration(set - at)} · ${lit}`;
    } else {
      const rise = following.find((e) => e.kind === "rise");
      moonPath.setAttribute("d", "");
      moon.setAttribute("transform", `translate(${CX - RX} ${CY})`);
      moon.classList.add("opacity-50");
      moonText.textContent = rise ? `Moonrise at ${clock.format(rise.time)} · ${lit}` : lit;
    }
  };

  const update = () => {
    const at = new Date();
    // After the next sunrise the page is a day old: keep the build-time values (a new build comes every hour).
    if (at >= nextSunrise) return;
    const day = at >= sunrise && at < sunset;
    moon.classList.toggle("hidden", day);
    moonText.classList.toggle("hidden", day);
    if (day) {
      const [x, y] = point((at - sunrise) / (sunset - sunrise));
      path.setAttribute("d", `M6 36 A 42 32 0 0 1 ${x} ${y}`);
      dot.setAttribute("cx", x);
      dot.setAttribute("cy", y);
      dot.classList.remove("hidden");
      moonPath.setAttribute("d", "");
      text.textContent = `Sunset in ${duration(sunset - at)}`;
    } else {
      path.setAttribute("d", "");
      dot.classList.add("hidden");
      text.textContent = `Sunrise in ${duration((at < sunrise ? sunrise : nextSunrise) - at)}`;
      updateMoon(at);
    }
  };

  update();
  setInterval(update, 60000);
})();
