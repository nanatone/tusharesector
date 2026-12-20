"use strict";
(() => {
  // Keep bookmarks from the previous combined view on the corresponding original site.
  const stockLinks = new Set(["ashares","control","indices","mood","margin","rotation","themes","thermometer",
    "recent","earnings","valuation","stocks","resilience","breakout","four-red","review"]);
  const pageFor = hash => stockLinks.has(hash.slice(1)) ? "ashares" : "etf";
  if (typeof module !== "undefined") {
    module.exports = {pageFor};
    return;
  }

  document.title = "国家队 ETF ＋ A 股看板";
  const nav = document.createElement("nav");
  nav.setAttribute("aria-label","切换原看板");
  nav.innerHTML = '<a href="#etf">国家队 ETF</a><a href="#ashares">A 股看板</a>';
  document.body.replaceChildren(nav);
  document.body.className = "board-switcher";

  function switchBoard() {
    const active = pageFor(location.hash);
    for (const link of nav.children) {
      const key = link.hash.slice(1);
      const selected = key === active;
      let frame = document.getElementById("board-" + key);
      // Load each original page once. Keeping its viewport intact preserves scroll, tabs and filters.
      if (selected && !frame) {
        frame = document.createElement("iframe");
        frame.id = "board-" + key;
        frame.title = link.textContent;
        frame.src = key === "etf" ? "https://nanatone.github.io/national-team-etf-monitor/" : "./index.html";
        document.body.append(frame);
      }
      if (frame) frame.inert = !selected;
      if (selected) link.setAttribute("aria-current","page");
      else link.removeAttribute("aria-current");
    }
  }
  window.addEventListener("hashchange",switchBoard);
  switchBoard();
})();
