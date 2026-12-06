// The PWA part of every page: register the service worker (sw.js, written by mriaka/build.py), and show a note
// while the phone is offline. Offline, the service worker answers with the copy of the page from the last visit,
// so the note tells the reader that the numbers are from the update time in the page header.
(() => {
  if ("serviceWorker" in navigator) {
    // A code deploy: the browser checks sw.js on each visit and finds a new one (its CACHE name holds a hash of the
    // code). The new worker saves the new pages, takes over this page (skipWaiting + clients.claim) and the browser
    // fires "controllerchange". The page shown is still the old copy, so it loads once more, now from the new cache:
    // the reader sees the new version on this visit, not on the next one. Not on the first visit (no worker yet:
    // nothing old to replace), and only once (no loop).
    const hadWorker = Boolean(navigator.serviceWorker.controller);
    let reloaded = false;
    navigator.serviceWorker.addEventListener("controllerchange", () => {
      if (!hadWorker || reloaded) return;
      reloaded = true;
      window.location.reload();
    });
    // After the page has loaded, so the first visit does not download the precache before the page itself.
    // "sw.js" is relative to the page: the site lives in a folder (…github.io/mriaka/), not at the domain root.
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("sw.js").catch((error) => console.error("service worker", error));
    });
  }

  const note = document.getElementById("offline-note");
  if (!note) return;
  const update = () => {
    note.hidden = navigator.onLine;
  };
  window.addEventListener("online", update);
  window.addEventListener("offline", update);
  update();
})();
