// The marked-up ad: on the page, in the extension, and as a picture to share.
globalThis.Sheet = (() => {
  const INK = { no: "#d3121b", yes: "#11713a", maybe: "#444" };

  function el(tag, className, ...inside) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.append(...inside);
    return node;
  }

  function draw(ad) {
    const sheet = el("article", "sheet");
    if (ad.title) sheet.append(el("h2", "", ad.title));
    if (ad.company) sheet.append(el("p", "who", ad.company));
    if (ad.line) {
      const [before, years, after] = Check.mark(ad.line, ad.years);
      sheet.append(el("p", "line", "“" + before, ...(years ? [el("mark", "", years)] : []), after + "”"));
    }
    sheet.append(el("p", `stamp ${ad.tone}`, ad.stamp));
    if (ad.say) sheet.append(el("p", "pen", ad.say));
    if (ad.notes?.length) sheet.append(el("p", "pen", "Also: " + ad.notes.join(", ") + "."));
    return sheet;
  }

  // Words with their place on the paper; the years stay in one piece so the pen can go around them.
  function lay(ctx, words, x, y, width, height) {
    const space = ctx.measureText(" ").width, placed = [];
    let left = x;
    for (const [word, circled] of words) {
      const size = ctx.measureText(word).width;
      if (left > x && left + size > x + width) {
        left = x;
        y += height;
      }
      placed.push({ word, circled, x: left, y, size });
      left += size + space;
    }
    return { placed, bottom: y };
  }

  const split = (text) => text.split(/\s+/).filter(Boolean).map((word) => [word, false]);

  async function picture(ad) {
    await Promise.all(["700 44px Courier", "400 34px Courier", "60px Pen", "90px League"].map((font) => document.fonts.load(font)));
    const canvas = Object.assign(document.createElement("canvas"), { width: 1200, height: 1200 }), ctx = canvas.getContext("2d");
    const X = 90, WIDTH = 1020;
    const write = (font, color, words, y, height) => {
      ctx.font = font;
      ctx.fillStyle = color;
      const { placed, bottom } = lay(ctx, words, X, y, WIDTH, height);
      for (const p of placed) ctx.fillText(p.word, p.x, p.y);
      return { bottom, circled: placed.find((p) => p.circled) };
    };
    const paint = () => {
      ctx.fillStyle = "#fff";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      let y = 125;
      if (ad.title) y = write("700 44px Courier", "#111", split(ad.title), y, 56).bottom + 52;
      if (ad.company) y = write("400 32px Courier", "#111", split(ad.company), y, 42).bottom + 52;
      if (ad.line) {
        const [before, years, after] = Check.mark(ad.line, ad.years);
        const words = [...split("“" + before), ...(years ? [[years, true]] : []), ...split(after + "”")];
        const { bottom, circled } = write("400 34px Courier", "#111", words, y + 34, 54);
        if (circled) {
          ctx.strokeStyle = INK.no;
          ctx.lineWidth = 6;
          ctx.lineCap = "round";
          ctx.beginPath();
          ctx.ellipse(circled.x + circled.size / 2, circled.y - 11, circled.size / 2 + 26, 36, -0.03, -1.2, 5.6);
          ctx.stroke();
        }
        y = bottom + 60;
      }
      ctx.font = "100px League";
      const label = ad.stamp.toUpperCase(), wide = ctx.measureText(label).width;
      ctx.save();
      ctx.translate(X, y + 80);
      ctx.rotate(-0.05);
      ctx.strokeStyle = ctx.fillStyle = INK[ad.tone];
      ctx.lineWidth = 9;
      ctx.strokeRect(5, -20, wide + 56, 124);
      ctx.fillText(label, 33, 80);
      ctx.restore();
      y += 270;
      if (ad.say) y = write("62px Pen", INK.no, split(ad.say), y, 58).bottom + 75;
      ctx.font = "400 27px Courier";
      ctx.fillStyle = "#111";
      ctx.fillText("Check a job ad: rishimaaran.github.io/actually-entry-level", X, y + 20);
      return y + 85;
    };
    // Once to learn the height, once for real.
    canvas.height = Math.max(675, Math.ceil(paint()));
    paint();
    return new Promise((done) => canvas.toBlob(done, "image/png"));
  }

  async function save(ad) {
    const link = el("a");
    link.href = URL.createObjectURL(await picture(ad));
    link.download = "entry-level-check.png";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  }

  return { draw, picture, save };
})();
