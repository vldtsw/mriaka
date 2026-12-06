// The Now page: the sun block. The page is built every 20 minutes, so the sun on the arc and "Sunset in …" are right only
// at the build time. This script computes them again for the time the page is open (the same rules as
// build.sun_state and build.moon_state) and every minute after that. By day the arc shows the sun, at night the moon
// between its own rise and set; the moon's line of text is there day and night. The moon's phase is drawn at build time: it changes by less than 1 % an hour. The
// card's background follows the hour too (the marks of sun.sky_marks, the same rule as build.sky_state).
// Without JavaScript the page still shows the build-time values. The script is loaded right after the card, not
// deferred, so the card is shown in the state of the moment, never first in the build-time one.
(() => {
  const block = document.getElementById("sun");
  if (!block) return;
  const sunrise = new Date(block.dataset.sunrise);
  const sunset = new Date(block.dataset.sunset);
  const nextSunrise = new Date(block.dataset.nextSunrise);
  const arc = block.querySelector(".sky-arc");
  const path = document.getElementById("sun-path");
  const sky = document.getElementById("sun-sky");
  const sun = document.getElementById("sun-mark");
  const text = document.getElementById("sun-text");
  const stars = block.querySelector(".night-stars");
  const moon = document.getElementById("moon");
  const moonPath = document.getElementById("moon-path");
  // The text of the card (build.sky_lines): the big line, the sun line with the day length, and the moon line in two
  // cells (the event, then the lit share under the day length).
  const head = document.getElementById("sky-head");
  const dayLength = document.getElementById("day-length");
  const moonEvent = document.getElementById("moon-event");
  const moonDot = document.getElementById("moon-dot");
  const moonLit = document.getElementById("moon-lit");
  // The lit share does not change while the page is open (the phase is drawn at build time); the build leaves it
  // in one of the two cells.
  const lit = moonLit.textContent || moonEvent.textContent;
  const setMoonLine = (event, share) => {
    moonEvent.textContent = event;
    moonLit.textContent = share;
    moonLit.classList.toggle("hidden", !share);
    moonDot.classList.toggle("invisible", !(event && share));
  };
  const moonEvents = JSON.parse(block.dataset.moonEvents).map((e) => ({ time: new Date(e.time), kind: e.kind }));
  const skyMarks = JSON.parse(block.dataset.sky || "[]").map((m) => ({ ...m, time: new Date(m.time) }));
  const clock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: block.dataset.tz });
  // The arc: its centre and radii come from the page (build.py ARC_*), so the numbers are in one place.
  const [CX, CY, RX, RY] = block.dataset.arc.split(" ").map(Number);
  // The path along the arc from its left end (rise) to (x, y): the same string as build.arc_path.
  const arcTo = (x, y) => `M${CX - RX} ${CY} A ${RX} ${RY} 0 0 1 ${x} ${y}`;

  const duration = (ms) => {
    const minutes = Math.floor(ms / 60000);
    const h = Math.floor(minutes / 60), m = minutes % 60;
    return h ? `${h} h ${m} min` : `${m} min`;
  };
  // A moon event: a countdown up to the limit, else its clock time (build.moon_when). The sun's: always a countdown.
  const moonCountdown = Number(block.dataset.moonCountdown) * 60000;
  const moonWhen = (time, at) => (time - at <= moonCountdown ? `in ${duration(time - at)}` : `at ${clock.format(time)}`);

  // The point on the arc after `fraction` of the way from the left end (rise) to the right end (set).
  const point = (fraction) => {
    const angle = Math.PI * fraction;
    return [(CX - RX * Math.cos(angle)).toFixed(1), (CY - RY * Math.sin(angle)).toFixed(1)];
  };

  // The moon at a moment (build.moon_state): its event ("Moonset in …" while it is up, else "Moonrise at …"), the
  // time of that event (the set, or the next rise; undefined without one) and whether it is up. At night (`draw`) the
  // moon is also drawn on the arc between its rise and its set; by day the arc is the sun's.
  const updateMoon = (at, draw) => {
    const last = moonEvents.filter((e) => e.time <= at).pop();
    const following = moonEvents.filter((e) => e.time > at);
    const up = last && last.kind === "rise" && following.length && following[0].kind === "set";
    if (up && draw) {
      const [x, y] = point((at - last.time) / (following[0].time - last.time));
      moonPath.setAttribute("d", arcTo(x, y));
      moon.setAttribute("transform", `translate(${x} ${y})`);
    } else {
      moonPath.setAttribute("d", "");
    }
    moon.classList.toggle("hidden", !(up && draw));
    if (up) {
      const set = following[0].time;
      return { up: true, event: `Moonset ${moonWhen(set, at)}`, time: set };
    }
    const rise = following.find((e) => e.kind === "rise")?.time;
    return { up: false, event: rise ? `Moonrise ${moonWhen(rise, at)}` : "", time: rise };
  };

  // The background: day or night from the last mark at or before the moment, the strips' positions and the night's
  // glow between the two marks around it, linearly; before the first mark the first holds, after the last the last.
  const updateSky = (at) => {
    if (!skyMarks.length) return;
    const after = skyMarks.findIndex((m) => m.time > at);
    let state = skyMarks[after === 0 ? 0 : skyMarks.length - 1];
    if (after > 0) {
      const a = skyMarks[after - 1], b = skyMarks[after];
      const share = (at - a.time) / (b.time - a.time);
      state = { night: a.night };
      for (const key of ["day_pos", "night_pos", "glow"]) state[key] = a[key] + (b[key] - a[key]) * share;
    }
    block.classList.toggle("sky-night", state.night);
    block.classList.toggle("sky-day", !state.night);
    block.style.setProperty("--day-pos", state.day_pos.toFixed(4));
    block.style.setProperty("--night-pos", state.night_pos.toFixed(4));
    block.style.setProperty("--glow", state.glow.toFixed(3));
  };

  const update = () => {
    const at = new Date();
    // After the next sunrise the page is a day old: keep the build-time values (a new build comes every 20 minutes).
    if (at >= nextSunrise) return;
    updateSky(at);
    const day = at >= sunrise && at < sunset;
    stars.classList.toggle("hidden", day);
    const moonNow = updateMoon(at, !day);
    if (day) {
      const fraction = (at - sunrise) / (sunset - sunrise);
      const [x, y] = point(fraction);
      path.setAttribute("d", arcTo(x, y));
      sky.setAttribute("d", `${arcTo(x, y)} L ${x} ${CY} Z`);
      sun.setAttribute("transform", `translate(${x} ${y})`);
      sun.classList.remove("hidden");
      // How close the sun is to midday (build.sun_state's `noon`): the sky is pink-orange low and gold high.
      arc.style.setProperty("--noon", (1 - Math.abs(fraction - 0.5) * 2).toFixed(3));
      head.textContent = `Sunset in ${duration(sunset - at)}`;
      text.textContent = `${clock.format(sunrise)} – ${clock.format(sunset)}`;
      dayLength.textContent = block.dataset.day;
      setMoonLine(moonNow.event, lit);
      return;
    }
    path.setAttribute("d", "");
    sky.setAttribute("d", "");
    sun.classList.add("hidden");
    // Before the sunrise the coming day is today, after the sunset it is tomorrow.
    const next = at < sunrise ? sunrise : nextSunrise;
    text.textContent = `Sunrise at ${clock.format(next)}`;
    dayLength.textContent = at < sunrise ? block.dataset.day : block.dataset.nextDay;
    if (moonNow.up || (moonNow.time !== undefined && moonNow.time < next)) {
      head.textContent = moonNow.event;
      setMoonLine(lit, "");
    } else {
      head.textContent = `Sunrise in ${duration(next - at)}`;
      setMoonLine(moonNow.event, lit);
    }
  };

  // The first state without the 2 s fade (design.css .sky-instant): the page shows the moment it is opened, not the
  // build time turning into it. The fade comes back two frames later, after the first state has been drawn.
  update();
  requestAnimationFrame(() => requestAnimationFrame(() => block.classList.remove("sky-instant")));
  setInterval(update, 60000);
})();
