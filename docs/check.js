// The steps of judge() in bot/classify.py, for text somebody pastes. The patterns come from rules.js.
globalThis.Check = (() => {
  const R = Object.fromEntries(Object.entries(RULES.patterns).map(([name, [source, flags]]) => [name, new RegExp(source, flags)]));
  const find = (rule, text) => text.matchAll(rule).next().value;
  const has = (rule, text) => text.search(rule) >= 0;
  const num = (token) => (/^\d/.test(token) ? +token : RULES.WORDS[token.toLowerCase()]);

  function claim(title) {
    title = title.slice(0, 300).replace(R.HARMLESS, " ");
    if (has(R.PUPILS, title) && !has(R.COLLEGE, title)) return null;
    if (has(R.NOT_ENTRY, title) || (has(R.HIRING, title) && !has(R.HIRED, title))) return null;
    if (has(R.INTERN, title)) return "intern";
    return has(R.ENTRY, title) ? "entry" : null;
  }

  function toLines(text) {
    const lines = [];
    let bullet = false;
    for (let line of text.replace(/\u00a0/g, " ").replace(/\u200b/g, "").split(/\r?\n/)) {
      line = line.trim();
      if (line === "" || line === "•") {
        bullet ||= line === "•";
        continue;
      }
      bullet ||= "•·*-–●▪".includes(line[0]);
      for (let part of line.split(/(?<=[.;!?])(?<![^\p{L}\p{N}_][A-Z]\.)\s+(?=[A-Z])/u)) {
        part = part.replace(/^[ \t•·*\-–●▪]+|[ \t•·*\-–●▪]+$/g, "").replace(/\s+/g, " ");
        if (part) lines.push([part, bullet]);
      }
      bullet = false;
    }
    return lines;
  }

  function weigh(line, m) {
    const low = num(m[1]), before = line.slice(0, m.index), after = line.slice(m.index + m[0].length);
    const near = after.split(/[.;]/)[0].slice(0, 110), experience = find(R.EXPERIENCE, near);
    const works = experience || /\b(?:experience|exp|background(?! (?:check|investigation|screen)))\b[^.;]{0,45}$/i.test(before) || /yoe/i.test(m[0]);
    if ((has(R.CAP, before) && !/\b(?:not|no) less than\W*$/i.test(before)) || /^\s*(?:or|and) (?:less|under|fewer|below)\b/i.test(after)) {
      if (!/\bmore than\W*$/i.test(before) || /\b(?:no|not) more than\W*$/i.test(before)) return !works ? "" : /\bminimum\b/i.test(before) ? "unclear" : "none";
    }
    const least = /\b[01]\.\d\s*(?:-|–|to)\s*$/.test(before) ? 0 : low;
    if (least > RULES.MAX_YEARS && has(R.CALENDAR, before)) return "";
    if (least <= RULES.MAX_YEARS) return works ? (least === 0 ? "none" : "one") : "";
    const start = has(R.PLAIN_START, before);
    if (!works) {
      const firm = m[2] || /\+|plus|or more/.test(m[0]) || /\b(?:minimum|min|at least)\b/i.test(before);
      return start && firm && has(R.BARE, after) && !has(R.NOT_WORK, near.slice(0, 60)) ? "unclear" : "";
    }
    if (has(R.NOT_WORK, experience ? near.slice(0, experience.index) : near.slice(0, 30))) return "unclear";
    const asks = has(R.WE_ASK, before);
    if (!(start || asks || has(R.DEMAND, before) || /\b(?:required|minimum|is a must)\b/i.test(near))) return "unclear";
    if (has(R.SOFT, line) || has(R.NEGATED, line) || has(R.OR_BEFORE, before) || has(start ? R.BRAG_START : R.BRAG, asks ? after : line)) return "unclear";
    return "demand";
  }

  function judge(text) {
    const lines = toLines(text), ranks = new Set();
    let years = 0, evidence = "", doubt = "";
    let unclear = false, beginners = false, welcome = false, aside = false, preferred = false, others = false;
    for (const [line] of lines)
      if (line.length < 5 || line.endsWith(":") || has(R.YEARS, line)) for (const m of line.matchAll(R.RANK)) ranks.add(m[1] || m[2] || m[3]);
    const doubtful = (line) => {
      unclear = true;
      doubt ||= line;
    };
    lines.forEach(([line, bullet], i) => {
      if ((has(R.COMMISSION, line) && !has(R.BASE_PAY, line)) || has(R.NOT_FOR_BEGINNERS, line)) {
        aside = true;
        doubt = line;
      }
      welcome ||= has(R.NO_NEED, line);
      others ||= has(R.OTHER_ROLES, line);
      const found = [...line.matchAll(R.YEARS)].filter((m) => num(m[1]) <= 15);
      if (!found.length) {
        if (line.endsWith(":") || (!bullet && line.length < 90)) {
          if (has(R.PREF_HEAD, line) && (line.endsWith(":") || line.split(/\s+/).length <= 9 || line.search(R.PREF_HEAD) === 0)) preferred = true;
          else if (line.endsWith(":") || (has(R.HEAD, line) && !line.endsWith("."))) preferred = false;
        }
        const foreign = has(R.FOREIGN_EXPERIENCE, line) && [...line.matchAll(R.FOREIGN)].some((m) => +m[1] >= 2 && +m[1] <= 10 && !has(R.FOREIGN_CAP, line.slice(0, m.index)));
        if (foreign || has(R.ODD_YEARS, line)) doubtful(line);
        return;
      }
      if (has(R.OTHER_LEVEL, line)) {
        if (!others) doubtful(line);
        return;
      }
      const loose = (text) => /\bor\W*$/i.test(text);
      const alternative = (lines[i + 1] && has(R.FILLED, lines[i + 1][0])) || loose(line) || (i > 0 && loose(lines[i - 1][0]));
      const meanings = found.map((m) => weigh(line, m));
      found.forEach((m, n) => {
        const low = num(m[1]), meaning = meanings[n];
        if (meaning === "one") years = Math.max(years, low);
        else if (meaning === "none") {
          beginners ||= !meanings.includes("unclear");
          welcome = true;
        } else if (meaning === "unclear" || (meaning && (preferred || others || alternative || line.length > 400))) doubtful(line);
        else if (meaning && low > years) {
          years = low;
          evidence = clip(line, m.index);
        }
      });
    });
    if (evidence && !(beginners || welcome || aside) && ranks.size < 2) return { verdict: "fake", years, evidence };
    const open = aside || evidence || (unclear && !beginners);
    return { verdict: open ? "unclear" : "real", years: Math.min(years, RULES.MAX_YEARS), evidence: "", doubt: open ? doubt || evidence : "", beginners: beginners || welcome };
  }

  function clip(line, at, size = 180) {
    if (line.length <= size) return line;
    const start = Math.max(0, Math.min(at - Math.floor(size / 3), line.length - size));
    return (start ? "…" : "") + line.slice(start, start + size).trim() + (start + size < line.length ? "…" : "");
  }

  function noVisa(lines) {
    lines = lines.filter((line) => !has(R.EQUAL, line));
    return lines.some((line) => has(R.CITIZENS, line)) || (lines.some((line) => has(R.NO_SPONSOR, line)) && !lines.some((line) => has(R.SPONSORS, line.replace(R.NO_SPONSOR, ""))));
  }

  // The "8+ years" inside a line, to put the pen around.
  function mark(line, years) {
    const all = [...line.matchAll(R.YEARS)], m = all.find((m) => num(m[1]) === years) || all[0];
    return m ? [line.slice(0, m.index), m[0].trim(), line.slice(m.index + m[0].trimEnd().length)] : [line, "", ""];
  }

  function findTitle(text) {
    const lines = text.split("\n").map((line) => line.trim()).filter(Boolean).slice(0, 15).filter((line) => line.length < 110);
    return lines.find((line) => claim(line)) || (lines[0] && !/[.:!?]$/.test(lines[0]) ? lines[0] : "");
  }

  // What to stamp on one ad.
  function ad(text, title = findTitle(text)) {
    const lines = toLines(text).map(([line]) => line), kind = claim(title), result = judge(text);
    const { verdict, years } = result, count = `${years} year${years === 1 ? "" : "s"}`;
    const above = title.replace(R.HARMLESS, " ").match(R.NOT_ENTRY)?.[0];
    const notes = [];
    if (noVisa(lines)) notes.push("no visa sponsorship");
    if (lines.some((line) => has(R.UNPAID, line) && !has(R.STILL_PAID, line))) notes.push("unpaid");
    const out = (stamp, tone, say, line = "") => ({ title, stamp, tone, say, line, years, notes });
    if (verdict === "fake") {
      const promised = kind && !has(R.WIDE, title.slice(0, 300));
      return out("Not entry-level", "no", promised ? `The title says starter job. The ad wants ${count}.` : `This ad wants ${count} of experience.`, result.evidence);
    }
    if (!kind && above) return out("Not entry-level", "no", `The title says “${above.toLowerCase()}”. That is rarely a first job.`);
    if (verdict === "unclear") return out("Can’t tell", "maybe", result.doubt ? "This line could go either way. Ask before you count yourself out." : "The ad is vague about experience.", clip(result.doubt || "", 0));
    if (lines.join(" ").split(" ").length < 40) return out("Too short", "maybe", "Paste the whole ad, with the requirements.");
    if (kind || result.beginners) return out("Actually entry-level", "yes", years ? "It asks for 1 year at most." : "I found no line asking for 2 or more years.");
    return out("No years asked", "yes", "The title doesn’t say entry-level, but I found no line asking for 2 or more years.");
  }

  return { claim, judge, mark, ad, findTitle };
})();
