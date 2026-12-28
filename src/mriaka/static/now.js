// The Now page: the sun block. The page is built every 20 minutes, so the sun on the arc and "Sunset in …" are right only
// at the build time. This script computes them again for the time the page is open (the same rules as
// build.sun_state and build.moon_state) and every minute after that. By day the arc shows the sun, at night the moon
// between its own rise and set. The moon's phase is drawn at build time: it changes by less than 1 % an hour. The
// card's background follows the hour too (the marks of sun.sky_marks, the same rule as build.sky_state).
// Without JavaScript the page still shows the build-time values. The script is loaded right after the card, not
// deferred, so the card is shown in the state of the moment, never first in the build-time one.
(() => {
  const block = document.getElementById("sun");
  if (!block) return;
  const sunrise = new Date(block.dataset.sunrise);
  const sunset = new Date(block.dataset.sunset);
  const nextSunrise = new Date(block.dataset.nextSunrise);
  const nextSunset = new Date(block.dataset.nextSunset);
  const arc = block.querySelector(".sky-arc");
  const path = document.getElementById("sun-path");
  const sky = document.getElementById("sun-sky");
  const sun = document.getElementById("sun-mark");
  const stars = block.querySelectorAll(".night-stars");
  const moon = document.getElementById("moon");
  const moonPath = document.getElementById("moon-path");
  // The text of the card (build.sky_lines): the big line, the day's length by day, the arc's two times.
  // A line is a word and its value, "Sunset" and "in 3 h 53 min" (the template splits it the same way); "" empties it.
  const lineSetter = (wordId, valueId) => {
    const word = document.getElementById(wordId);
    const value = document.getElementById(valueId);
    return (text) => {
      const [first, ...rest] = text.split(" ");
      word.textContent = first;
      value.textContent = rest.join(" ");
    };
  };
  const setHead = lineSetter("sky-word", "sky-head");
  const setSmall = lineSetter("sky-small-word", "sky-small-value");
  const arcStart = document.getElementById("arc-start");
  const arcEnd = document.getElementById("arc-end");
  const arcSaid = document.getElementById("arc-said");
  const setArc = (start, end, body) => {
    arcStart.textContent = start ? clock.format(start) : "";
    arcEnd.textContent = end ? clock.format(end) : "";
    // The arc is aria-hidden: a screen reader hears its two times from this line.
    arcSaid.textContent = `${body}rise ${arcStart.textContent}, ${body.toLowerCase()}set ${arcEnd.textContent}`;
  };
  const moonEvents = JSON.parse(block.dataset.moonEvents).map((e) => ({ time: new Date(e.time), kind: e.kind }));
  const skyMarks = JSON.parse(block.dataset.sky || "[]").map((m) => ({ ...m, time: new Date(m.time) }));
  const clock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: block.dataset.tz });
  // The arc: its centre and radii come from the page (build.py ARC_*), so the numbers are in one place.
  const [CX, CY, RX, RY] = block.dataset.arc.split(" ").map(Number);
  // The path along the arc from its left end (rise) to (x, y): the same string as build.arc_path.
  const arcTo = (x, y) => `M${CX - RX} ${CY} A ${RX} ${RY} 0 0 1 ${x} ${y}`;

  const dayKey = new Intl.DateTimeFormat("en-CA", { timeZone: block.dataset.tz });
  const weekday = new Intl.DateTimeFormat("en-GB", { weekday: "short", timeZone: block.dataset.tz });
  // How many local dates later `time` is than `at` (build.days_from).
  const daysFrom = (at, time) => (Date.parse(dayKey.format(time)) - Date.parse(dayKey.format(at))) / 86400000;
  const duration = (ms) => {
    const minutes = Math.floor(ms / 60000);
    const h = Math.floor(minutes / 60), m = minutes % 60;
    return h ? `${h} h ${m} min` : `${m} min`;
  };
  // A moon event: a countdown up to the limit, else its clock time (build.moon_when). The sun's: always a countdown.
  const moonCountdown = Number(block.dataset.moonCountdown) * 60000;
  const moonWhen = (time, at) => (time - at <= moonCountdown ? `in ${duration(time - at)}` : `at ${clock.format(time)}`);
  // At night the moon counts only when its pass begins this long before the sunrise (build.MOON_LEAD_MIN).
  const moonLead = Number(block.dataset.moonLead) * 60000;
  // Beside a time in the opened card: "" today, "tomorrow", then the weekday (build.event_when).
  const eventWhen = (time, at) => {
    const days = daysFrom(at, time);
    return days === 0 ? "" : days === 1 ? "tomorrow" : weekday.format(time);
  };

  // The 24-hour dial of the opened card (build.DIAL_*, dial_point, dial_arc): 00 at the bottom, 12 at the top.
  const [DC, DR, DMOON, HAND_IN, HAND_OUT] = block.dataset.dial.split(" ").map(Number);
  const hoursOf = (time) => {
    const [h, m] = clock.format(time).split(":").map(Number);
    return h + m / 60;
  };
  const dialPoint = (hours, r) => {
    const angle = ((hours / 24) * 360 + 180) * (Math.PI / 180);
    return [Number((DC + r * Math.sin(angle)).toFixed(2)), Number((DC - r * Math.cos(angle)).toFixed(2))];
  };
  const dialArc = (start, end, r) => {
    if (!start || !end) return "";
    const h1 = hoursOf(start), h2 = hoursOf(end);
    const [x1, y1] = dialPoint(h1, r), [x2, y2] = dialPoint(h2, r);
    return `M${x1} ${y1}A${r} ${r} 0 ${(h2 - h1 + 24) % 24 > 12 ? 1 : 0} 1 ${x2} ${y2}`;
  };
  const dialDay = document.getElementById("dial-day");
  const dialMoon = document.getElementById("dial-moon");
  const hand = document.getElementById("dial-hand");
  const stat = (key, label, value, when = "") => {
    const cell = block.querySelector(`[data-stat="${key}"]`);
    cell.classList.toggle("hidden", !value);
    // The glyph of the line: a rise or a set (design.css .sky-line[data-kind]).
    if (label) cell.dataset.kind = label === "Rises" ? "rise" : "set";
    cell.querySelector('[data-k="label"]').textContent = label;
    cell.querySelector('[data-k="value"]').textContent = value;
    cell.querySelector('[data-k="when"]').textContent = when;
  };
  // The opened card at a moment (build.sky_details): per body the next set and rise in time order (after the sunset
  // no "tomorrow" beside the sun's two times), without the two times under the arc (`ends`), and the dial.
  const updateDetails = (at, moonNow, ends) => {
    const onArc = (time) => ends.some((end) => end && end.getTime() === time.getTime());
    const afterSunset = at >= sunset;
    const sunEvents = at < sunrise ? [["Rises", sunrise], ["Sets", sunset]]
      : !afterSunset ? [["Sets", sunset], ["Rises", nextSunrise]] : [["Rises", nextSunrise], ["Sets", nextSunset]];
    const moonEventsNext = [["Sets", "set"], ["Rises", "rise"]]
      .map(([verb, kind]) => [verb, moonEvents.find((e) => e.kind === kind && e.time > at)?.time])
      .filter(([, time]) => time)
      .sort((a, b) => a[1] - b[1]);
    const sunTomorrow = sunEvents.every(([, time]) => eventWhen(time, at) === "tomorrow");
    for (const [body, all] of [["sun", sunEvents], ["moon", moonEventsNext]]) {
      const list = all.filter(([, time]) => !onArc(time));
      document.getElementById(`${body}-group`).classList.toggle("hidden", !list.length);
      for (const i of [0, 1]) {
        const [verb, time] = list[i] || ["", undefined];
        const when = time && !(body === "sun" && sunTomorrow) ? eventWhen(time, at) : "";
        stat(`${body}-${i}`, verb, time ? clock.format(time) : "", when);
      }
    }
    const dayStart = afterSunset ? nextSunrise : sunrise;
    dialDay.setAttribute("d", dialArc(dayStart, afterSunset ? nextSunset : sunset, DR));
    dialMoon.setAttribute("d", dialArc(moonNow.rise, moonNow.set, DMOON));
    const [x1, y1] = dialPoint(hoursOf(at), HAND_IN), [x2, y2] = dialPoint(hoursOf(at), HAND_OUT);
    hand.setAttribute("x1", x1);
    hand.setAttribute("y1", y1);
    hand.setAttribute("x2", x2);
    hand.setAttribute("y2", y2);
  };

  // The point on the arc after `fraction` of the way from the left end (rise) to the right end (set).
  const point = (fraction) => {
    const angle = Math.PI * fraction;
    return [(CX - RX * Math.cos(angle)).toFixed(1), (CY - RY * Math.sin(angle)).toFixed(1)];
  };

  // The moon at a moment (build.moon_state): its event ("Moonset in …" while it is up, else "Moonrise at …"), the
  // time of that event (the set, or the next rise; undefined without one), whether it is up, and the pass the arc
  // stands for (`rise`, `set`: the current one while it is up, else the next one).
  const moonState = (at) => {
    const last = moonEvents.filter((e) => e.time <= at).pop();
    const following = moonEvents.filter((e) => e.time > at);
    const up = last && last.kind === "rise" && following.length && following[0].kind === "set";
    if (up) {
      const set = following[0].time;
      return { up: true, event: `Moonset ${moonWhen(set, at)}`, time: set, rise: last.time, set };
    }
    const rise = following.find((e) => e.kind === "rise")?.time;
    const set = rise && following.find((e) => e.kind === "set" && e.time > rise)?.time;
    return { up: false, event: rise ? `Moonrise ${moonWhen(rise, at)}` : "", time: rise, rise, set };
  };
  // The moon on the arc between its rise and its set, only when the arc is the moon's (`draw`), else hidden.
  const drawMoon = (state, at, draw) => {
    if (draw) {
      const [x, y] = point((at - state.rise) / (state.set - state.rise));
      moonPath.setAttribute("d", arcTo(x, y));
      moon.setAttribute("transform", `translate(${x} ${y})`);
    } else {
      moonPath.setAttribute("d", "");
    }
    moon.classList.toggle("hidden", !draw);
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

  // The weather block above the card: its sky and its icon by day or by night (the template's data-sky-day and
  // data-sky-night, build.weather_sky), turned at the sunset and the sunrise like the card.
  const hero = document.querySelector("[data-hero]");
  const heroSky = hero ? { day: hero.dataset.skyDay.split(" "), night: hero.dataset.skyNight.split(" ") } : null;
  const updateHero = (day) => {
    if (!heroSky) return;
    hero.classList.remove(...heroSky.day, ...heroSky.night);
    hero.classList.add(...(day ? heroSky.day : heroSky.night));
    hero.querySelectorAll("[data-daypart]").forEach((icon) => { icon.hidden = (icon.dataset.daypart === "day") !== day; });
  };

  // The rain line "from 16:00" (build.wet_hour): once that hour begins, the text the build prepared for it ("now", or
  // nothing when the weather above already says it); after that hour nothing, the page does not know what comes next.
  const wet = document.getElementById("wet");
  const updateWet = (at) => {
    const late = wet ? at - new Date(wet.dataset.from) : -1;
    if (late < 0) return;
    wet.hidden = !wet.dataset.then || late >= 3600000;
    wet.lastElementChild.textContent = wet.dataset.then;
  };

  const update = () => {
    const at = new Date();
    updateWet(at);
    // After the next sunrise the page is a day old: keep the build-time values (a new build comes every 20 minutes).
    if (at >= nextSunrise) return;
    updateSky(at);
    const day = at >= sunrise && at < sunset;
    updateHero(day);
    stars.forEach((layer) => layer.classList.toggle("hidden", day));
    // At night the coming sunrise; the arc is the moon's when its pass begins early enough before it (build.sky_lines).
    const next = at < sunrise ? sunrise : nextSunrise;
    const moonNow = moonState(at);
    const moonArc = !day && moonNow.rise !== undefined && next - moonNow.rise >= moonLead;
    drawMoon(moonNow, at, moonArc && moonNow.up);
    // The moon's event as the big line puts the sunrise in the small line under it (build.sky_lines `next`).
    const sunriseIn = `Sunrise in ${duration(next - at)}`;
    const moonFirst = moonArc && moonNow.time !== undefined && moonNow.time < next;
    // By day the day's length; at night else nothing (build.sky_lines).
    setSmall(moonFirst ? sunriseIn : day ? `Day ${block.dataset.day}` : "");
    const today = day || at < sunrise;
    // The two times under the arc (build.arc_pass): the opened card leaves them out.
    const ends = day ? [sunrise, sunset] : moonArc ? [moonNow.rise, moonNow.set]
      : today ? [sunrise, sunset] : [nextSunrise, nextSunset];
    updateDetails(at, moonNow, ends);
    if (day) {
      const fraction = (at - sunrise) / (sunset - sunrise);
      const [x, y] = point(fraction);
      path.setAttribute("d", arcTo(x, y));
      sky.setAttribute("d", `${arcTo(x, y)} L ${x} ${CY} Z`);
      sun.setAttribute("transform", `translate(${x} ${y})`);
      sun.classList.remove("hidden");
      // How close the sun is to midday (build.sun_state's `noon`): the sky is pink-orange low and gold high.
      arc.style.setProperty("--noon", (1 - Math.abs(fraction - 0.5) * 2).toFixed(3));
      setHead(`Sunset in ${duration(sunset - at)}`);
      setArc(sunrise, sunset, "Sun");
      return;
    }
    path.setAttribute("d", "");
    sky.setAttribute("d", "");
    sun.classList.add("hidden");
    if (moonArc) {
      // The arc is the moon's: the times of its pass, and the event that comes first (the moon's or the sunrise).
      setHead(moonFirst ? moonNow.event : sunriseIn);
      setArc(moonNow.rise, moonNow.set, "Moon");
    } else {
      setHead(sunriseIn);
      setArc(today ? sunrise : nextSunrise, today ? sunset : nextSunset, "Sun");
    }
  };

  // The first state without the 2 s fade (design.css .sky-instant): the page shows the moment it is opened, not the
  // build time turning into it. The fade comes back two frames later, after the first state has been drawn.
  update();
  requestAnimationFrame(() => requestAnimationFrame(() => block.classList.remove("sky-instant")));
  setInterval(update, 60000);
})();
