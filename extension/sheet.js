// The marked-up ad: on the page, in the extension, and as a picture to share.
globalThis.Sheet = (() => {
  const FLAT = { no: "#ff6546", yes: "#3cc46d", maybe: "#dfa62c" };
  const NAME = "entry-level-check.png";

  function el(tag, className, ...inside) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.append(...inside);
    return node;
  }

  const says = (ad) => [ad.say, ad.notes?.length && "Also: " + ad.notes.join(", ") + "."].filter(Boolean);

  function draw(ad) {
    const sheet = el("article", `sheet ${ad.tone}`);
    if (ad.title) sheet.append(el("h2", "", ad.title));
    if (ad.company) sheet.append(el("p", "who", ad.company));
    if (ad.line) {
      const [before, years, after] = Check.mark(ad.line, ad.years);
      sheet.append(el("p", "line", "“" + before, ...(years ? [el("mark", "", years)] : []), after + "”"));
    }
    sheet.append(el("div", "verdict", el("p", "stamp", ad.stamp), ...says(ad).map((text) => el("p", "", text))));
    return sheet;
  }

  // Text broken into lines that fit; the marked years stay in one piece so one block goes behind them.
  function lay(ctx, font, words, width, step) {
    ctx.font = font;
    const space = ctx.measureText(" ").width, placed = [];
    let x = 0, y = 0;
    for (const { text, marked, glued } of words) {
      const size = ctx.measureText(text).width;
      if (glued) x += step * 0.1 - space;
      if (x > 0 && x + size > width) x = 0, y += step;
      placed.push({ text, marked, x, y, size });
      x += size + space;
    }
    return { font, step, placed, height: words.length ? y + step : 0 };
  }

  const split = (text) => text.split(/\s+/).filter(Boolean).map((text) => ({ text }));

  function quote(ad) {
    if (!ad.line) return [];
    const [before, years, after] = Check.mark(ad.line, ad.years), rest = split(after + "”");
    if (!years) return split("“" + before + after + "”");
    // Quote marks, brackets and commas stay next to the years.
    if (!/^\s/.test(after)) rest[0].glued = true;
    return [...split("“" + before), { text: years, marked: true, glued: !/\s$/.test(before) }, ...rest];
  }

  async function picture(ad) {
    await Promise.all(["800 condensed 96px Archivo", "700 36px Archivo", "400 36px Archivo"].map((font) => document.fonts.load(font)));
    const canvas = Object.assign(document.createElement("canvas"), { width: 1200, height: 1200 }), ctx = canvas.getContext("2d");
    const EDGE = 16, X = 64, WIDTH = 1072, flat = FLAT[ad.tone];
    const block = (font, words, step) => lay(ctx, font, words, WIDTH, step);
    const put = ({ font, step, placed }, y, color = "#000") => {
      ctx.font = font;
      for (const word of placed) {
        if (word.marked) {
          ctx.fillStyle = "#000";
          ctx.fillRect(X + word.x - step * 0.08, y + word.y + step * 0.06, word.size + step * 0.16, step * 0.88);
        }
        ctx.fillStyle = word.marked ? flat : color;
        ctx.fillText(word.text, X + word.x, y + word.y + step * 0.5);
      }
    };

    // The verdict fills its line, whatever its length.
    ctx.font = "800 100px Archivo";
    const big = Math.min(200, Math.floor((100 * WIDTH) / ctx.measureText(ad.stamp).width));
    const stamp = block(`800 ${big}px Archivo`, [{ text: ad.stamp }], big);
    const say = block("400 38px Archivo", split(says(ad).join(" ")), 50);
    const address = block("700 32px Archivo", [{ text: "rishimaaran.github.io/actually-entry-level" }], 40);
    const band = 40 + stamp.height + 16 + say.height + 32 + address.height + 40 + EDGE;

    // The biggest type that still makes a square; a very long ad gets a taller picture instead.
    let title, who, line, top;
    for (const size of [76, 68, 60, 52, 46]) {
      title = block(`800 condensed ${Math.round(size * 1.35)}px Archivo`, split(ad.title || ""), Math.round(size * 1.4));
      who = block("400 36px Archivo", split(ad.company || ""), 48);
      line = block(`400 ${size}px Archivo`, quote(ad), Math.round(size * 1.35));
      top = 56 + title.height + 12 + who.height + 40 + line.height + 48;
      if (top + EDGE + band <= 1200) break;
    }
    canvas.height = Math.max(1200, top + EDGE + band);
    ctx.textBaseline = "middle";
    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, 1200, canvas.height);
    const cut = canvas.height - band;
    ctx.fillStyle = "#fff";
    ctx.fillRect(EDGE, EDGE, 1200 - 2 * EDGE, cut - 2 * EDGE);
    ctx.fillStyle = flat;
    ctx.fillRect(EDGE, cut, 1200 - 2 * EDGE, band - EDGE);
    put(title, 56);
    put(who, 56 + title.height + 12);
    put(line, 56 + title.height + 12 + who.height + 40);
    put(stamp, cut + 40);
    put(say, cut + 40 + stamp.height + 16);
    put(address, cut + 40 + stamp.height + 16 + say.height + 32);
    return new Promise((done) => canvas.toBlob(done, "image/png"));
  }

  function download(blob) {
    const link = el("a");
    link.href = URL.createObjectURL(blob);
    link.download = NAME;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  }

  const save = async (ad) => download(await picture(ad));

  // Phones open their share menu, computers copy the picture, and the rest download it. Returns what to tell the person.
  async function share(ad) {
    const file = new File([await picture(ad)], NAME, { type: "image/png" });
    try {
      if (navigator.canShare?.({ files: [file] })) {
        await navigator.share({ files: [file] });
        return "";
      }
      await navigator.clipboard.write([new ClipboardItem({ "image/png": file })]);
      return "Picture copied. Paste it anywhere.";
    } catch (error) {
      if (error.name === "AbortError") return "";
      download(file);
      return "Picture saved.";
    }
  }

  return { draw, picture, save, share };
})();
