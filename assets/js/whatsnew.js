/* "What's new" pop-up.
   Edit WHATS_NEW at every push (the text comes from the owner), and set "date" to the time of the push.
   "items" = this release's changes; "earlier" = the last 2-3 older changes (shown smaller).
   - Within 24 hours of "date": the pop-up shows each time the page opens, until the user clicks "Got it".
   - After 24 hours: it shows ONE time (the first open), then never again for that release.
   - A new release number brings a new pop-up. "version" must equal APP_RELEASE or nothing is shown. */
window.WHATS_NEW = {
  version: "1.4.15",
  date: "2026-12-02T14:14:00+05:30",
  title: "What's new",
  items: [
    "New items added: Tamalapaku (SKU 5003), Victory Chaya Pasupu 200g (SKU 1245535) and Victory Anasa Flower 100Gm (SKU 1245377)."
  ],
  // The last 2 or 3 older changes, shown smaller under "Earlier". At each push: move the old "items" here, drop the oldest.
  earlier: [
    "Add a \"Note:\" line at the end of a message to tell the AI something about that message (for example which item a word means). Works for purchase orders and waste.",
    "Fractions like 1/2 kg and 1 1/2 kg are now read correctly and no longer blocked.",
    "Round Sorakaya / Round Bottle Guard is now its own item (Weight), separate from plain Sorakaya (Count)."
  ]
};

(function () {
  const W = window.WHATS_NEW, KEY = "tg_whatsnew_seen", DAY = 24 * 60 * 60 * 1000;
  const get = () => { try { return localStorage.getItem(KEY); } catch (e) { return null; } };
  const set = (v) => { try { localStorage.setItem(KEY, v); } catch (e) {} };

  function show() {
    if (!W || !W.items || !W.items.length) return;
    if (W.version !== window.APP_RELEASE) return;            // stale text: never show the wrong release's notes
    if (get() === W.version) return;                          // already seen
    const age = Date.now() - new Date(W.date).getTime();
    const late = !(age < DAY);                                // more than a day after the push (or a bad date)
    const bg = document.createElement("div");
    bg.className = "modalbg";
    bg.innerHTML =
      '<div class="newsbox" role="dialog" aria-modal="true" aria-label="What\'s new">' +
      '<div class="newshead"><span class="newsdot"></span><strong></strong><span class="newsver"></span></div>' +
      '<ul class="newslist"></ul>' +
      '<div class="newsold hidden"><div class="newsoldhead">Earlier</div><ul class="newslist old"></ul></div>' +
      '<div class="newsfoot"><button class="primary big">Got it</button></div></div>';
    bg.querySelector("strong").textContent = W.title || "What's new";
    bg.querySelector(".newsver").textContent = "v" + W.version;
    const ul = bg.querySelector("ul");
    W.items.forEach((t) => { const li = document.createElement("li"); li.textContent = t; ul.appendChild(li); });
    if (W.earlier && W.earlier.length) {
      bg.querySelector(".newsold").classList.remove("hidden");
      const ol = bg.querySelector("ul.old");
      W.earlier.forEach((t) => { const li = document.createElement("li"); li.textContent = t; ol.appendChild(li); });
    }
    const close = () => { set(W.version); bg.remove(); document.removeEventListener("keydown", onKey); };
    const onKey = (e) => { if (e.key === "Escape") close(); };
    bg.querySelector("button").addEventListener("click", close);
    bg.addEventListener("click", (e) => { if (e.target === bg) close(); });
    document.addEventListener("keydown", onKey);
    document.body.appendChild(bg);
    if (late) set(W.version);                                 // first open after the day: shown this one time only
    bg.querySelector("button").focus();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", show); else show();
})();
