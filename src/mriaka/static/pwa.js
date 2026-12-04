// The PWA part of every page: register the service worker (sw.js, written by mriaka/build.py), and show a note
// while the phone is offline. Offline, the service worker answers with the copy of the page from the last visit,
// so the note tells the reader that the numbers are from the update time in the page header.
(() => {
  if ("serviceWorker" in navigator) {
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
