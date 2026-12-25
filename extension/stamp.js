// Puts the stamp in the corner of a job page. Only runs on the job boards named in manifest.json.
(() => {
  // A page for one job, not a company's list of jobs.
  const ONE_JOB = /\/jobs\/\d+|[?&]gh_jid=\d+|[?&]token=\d+|\/[0-9a-f]{8}-[0-9a-f-]{27}|\/j\/[0-9A-F]{6,}/i;
  const FLAT = { no: "#f2555a", yes: "#3cc46d", maybe: "#dfa62c" };
  let seen = "", box, tries = 0;

  function show(ad) {
    box?.remove();
    box = document.createElement("div");
    const root = box.attachShadow({ mode: "closed" });
    const style = document.createElement("style");
    // Arial, because a page cannot load a font that lives inside the extension.
    style.textContent = `:host{all:initial;position:fixed;right:16px;bottom:16px;z-index:2147483647}
      div{position:relative;width:304px;box-sizing:border-box;background:#fff;color:#000;border:4px solid #000;font:16px/24px Arial,sans-serif}
      b{display:block;padding:12px 48px 12px 12px;border-bottom:4px solid #000;background:${FLAT[ad.tone]};font:700 22px/24px Arial,sans-serif}
      p{margin:12px;overflow-wrap:anywhere}mark{background:#000;color:${FLAT[ad.tone]};font-weight:700;padding:2px 4px;white-space:nowrap}
      button{position:absolute;top:2px;right:2px;width:44px;height:44px;border:0;background:none;font:24px/1 Arial,sans-serif;cursor:pointer;color:#000}
      button:focus-visible{outline:3px solid #000;outline-offset:-4px}`;
    const card = document.createElement("div"), stamp = document.createElement("b"), close = document.createElement("button");
    stamp.textContent = ad.stamp;
    close.textContent = "×";
    close.setAttribute("aria-label", "Close");
    close.onclick = () => {
      box.remove();
      box = null;
    };
    card.append(stamp, close);
    const add = (inside) => {
      const line = document.createElement("p");
      line.append(inside);
      card.append(line);
    };
    add(ad.say);
    if (ad.line) {
      const quote = document.createElement("q"), mark = document.createElement("mark"), [before, years, after] = Check.mark(ad.line, ad.years);
      mark.textContent = years;
      quote.append(before, mark, after);
      add(quote);
    }
    if (ad.notes.length) add("Also: " + ad.notes.join(", ") + ".");
    root.append(style, card);
    document.documentElement.append(box);
  }

  // These sites change pages without reloading, and some draw the ad late.
  function look() {
    if (location.href !== seen) {
      seen = location.href;
      tries = 0;
      box?.remove();
      box = null;
    }
    // Greenhouse redraws the whole page once it has loaded, and that drops the stamp.
    if (box && !box.isConnected) document.documentElement.append(box);
    if (tries > 15 || !ONE_JOB.test(location.href)) return;
    tries++;
    const found = readAd();
    if (!found || found.text.length < 300) return;
    tries = 99;
    const ad = Check.ad(found.text, found.title || undefined);
    // Quiet on jobs that never claimed to be for beginners.
    if (Check.claim(ad.title)) show(ad);
  }
  look();
  setInterval(look, 1000);
})();
