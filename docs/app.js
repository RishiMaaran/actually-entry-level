const form = document.querySelector("#filters"), list = document.querySelector("#jobs");
const count = document.querySelector("#count"), more = document.querySelector("#more");
const note = document.querySelector("#note"), reset = form.querySelector("[type=reset]");
const board = document.querySelector("#wall"), firm = document.querySelector("#firm");
const extras = form.querySelector(".only"), active = document.querySelector("#on");
const resume = document.querySelector("#me"), openResume = document.querySelector("#openme");
const PAGE = 60;
const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
const SHORT = { nyc: "new york", sf: "san francisco", swe: "software engineer", ml: "machine learning" };
const mine = document.querySelector("#mine");
const store = {
  get: (key, other) => { try { return JSON.parse(localStorage.getItem(key)) ?? other; } catch { return other; } },
  set: (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private window: nothing is kept */ } },
};
const saved = store.get("saved", {}), today = new Date().toLocaleDateString("en-CA");
// The visit before today, so "new" stays put while someone reloads.
const visits = store.get("visits", {});
if (visits.now !== today) store.set("visits", { now: today, before: visits.now });
const since = visits.now !== today ? visits.now : visits.before;
const DEFAULTS = { q: "", field: "", kind: "intern", place: "us", summer: "", pay: "", visa: "", year: "", gpa: "", sure: "", sort: "" };
const own = () => location.hash === "#mine";
// "Austin, TX" is found by "texas", and "Texas" by "tx".
const STATES = "Alabama AL Alaska AK Arizona AZ Arkansas AR California CA Colorado CO Connecticut CT Delaware DE Florida FL Georgia GA Hawaii HI Idaho ID Illinois IL Indiana IN Iowa IA Kansas KS Kentucky KY Louisiana LA Maine ME Maryland MD Massachusetts MA Michigan MI Minnesota MN Mississippi MS Missouri MO Montana MT Nebraska NE Nevada NV New_Hampshire NH New_Jersey NJ New_Mexico NM New_York NY North_Carolina NC North_Dakota ND Ohio OH Oklahoma OK Oregon OR Pennsylvania PA Rhode_Island RI South_Carolina SC South_Dakota SD Tennessee TN Texas TX Utah UT Vermont VT Virginia VA Washington WA West_Virginia WV Wisconsin WI Wyoming WY"
  .split(" ").map((part) => part.replace("_", " ")).reduce((all, part, i, parts) => (i % 2 ? [...all, [parts[i - 1], part]] : all), []);
const CODES = Object.fromEntries(STATES.map(([name, code]) => [code, name]));
function states(where) {
  const found = [...where.matchAll(/(?:,|·|;|-|^)\s*([A-Z]{2})\b/g)].map((m) => CODES[m[1]]);
  return found.concat(STATES.filter(([name]) => where.includes(name)).map(([, code]) => code)).filter(Boolean).join(" ");
}
// What the person said about themselves. It stays in this browser and never goes into the address.
const known = SKILLS.map(([name, source]) => [name, new RegExp(source)]);
const mySkills = new Set(store.get("skills", []).filter((name) => SKILLS.some(([known]) => known === name)));
let groups, matches = [], firms = new Map(), order = [], shown = 0, listed = true, timer;

function el(tag, text, props) {
  const node = Object.assign(document.createElement(tag), props);
  if (text) node.textContent = text;
  return node;
}

const link = (job, text) => el("a", text, { href: job.url, rel: "nofollow noopener" });
const place = (job) => job.where || (job.remote ? "Remote" : "");
// "C++, Montréal" becomes " c++ montreal ", so a search word can match the start of any word.
const plain = (text) => ` ${text.normalize("NFD").toLowerCase().replace(/\p{M}/gu, "").replace(/[^\p{L}\p{N}+#]+/gu, " ").trim()} `;

const YEARS = [[1, "freshmen", "Fr"], [2, "sophomores", "So"], [4, "juniors", "Jr"], [8, "seniors", "Sr"], [16, "grad students", "Gr"]];
const day = (iso) => {
  const [year, month, date] = iso.split("-");
  return `${MONTHS[month - 1]} ${+date}${+year === new Date().getFullYear() ? "" : `, ${year}`}`;
};
function classYears(who) {
  const names = YEARS.filter(([bit]) => who & bit).map(([, name]) => name);
  return names.length === 5 ? "Any year" : who === 16 ? "Grad students only" : names.join(", ").replace(/^./, (first) => first.toUpperCase());
}

// Someone who knows SolidWorks knows CAD.
const COVERED = { CAD: ["SolidWorks", "AutoCAD", "CATIA", "Creo", "Siemens NX", "Revit"], "Machine learning": ["PyTorch", "TensorFlow"], "Adobe Creative Suite": ["Photoshop", "Illustrator", "InDesign"] };
const has = (name) => mySkills.has(name) || !!COVERED[name]?.some((other) => mySkills.has(other));

// How many of the skills an ad names this person has. Not the odds of getting in: nobody publishes those.
function match(job) {
  if (!mySkills.size || !job.skills.length) return null;
  const have = job.skills.filter(has), missing = job.skills.filter((name) => !has(name));
  const share = have.length / job.skills.length;
  const level = have.length >= 2 && share >= 0.6 ? "Strong match" : share >= 0.35 ? "Decent match" : "Long shot";
  // One skill out of one says less than six out of eight.
  return { have, missing, level, score: (have.length + 0.3) / (job.skills.length + 1.5) + have.length * 0.03 };
}

function keep(job) {
  if (saved[job.url]) delete saved[job.url];
  else saved[job.url] = Object.fromEntries(["title", "company", "where", "pay", "posted", "url", "remote", "noVisa", "federal", "who", "gpa", "closes", "skills", "listed", "logo"].map((key) => [key, job[key]]));
  store.set("saved", saved);
  tally();
}

function tally() {
  const total = Object.keys(saved).length;
  mine.textContent = total ? `Saved (${total})` : "Saved";
}

function actions(job) {
  const box = el("div", "", { className: "do" });
  if (own()) {
    const applied = el("button", job.applied ? "Applied" : "Mark applied", { type: "button", ariaPressed: String(!!job.applied) });
    applied.onclick = () => {
      job.applied = job.applied ? "" : today;
      store.set("saved", saved);
      applied.textContent = job.applied ? "Applied" : "Mark applied";
      applied.ariaPressed = String(!!job.applied);
    };
    const remove = el("button", "Remove", { type: "button" });
    remove.onclick = () => {
      keep(job);
      filter();
    };
    box.append(applied, remove);
    return box;
  }
  const button = el("button", "", { type: "button", className: "save" });
  const draw = () => {
    button.textContent = saved[job.url] ? "Saved" : "Save";
    button.ariaPressed = String(!!saved[job.url]);
    button.ariaLabel = `${button.textContent}: ${job.title}, ${job.company}`;
    button.title = button.ariaLabel;
  };
  button.onclick = () => {
    keep(job);
    draw();
  };
  draw();
  box.append(button);
  return box;
}

function badge(job) {
  const [, color, mark] = BRANDS[job.logo] || [];
  if (mark) {
    const picture = el("img", "", { className: "logo", src: `logos/${mark}`, width: 44, height: 44, alt: "", loading: "lazy" });
    picture.style.background = color;
    return picture;
  }
  const letter = el("span", job.company.match(/[\p{L}\p{N}]/u)?.[0].toUpperCase() || "?", { className: "logo" });
  letter.setAttribute("aria-hidden", "true");
  return letter;
}

// Fr So Jr Sr Gr: the years an ad takes are filled in, the others struck out.
function pips(who, year) {
  const box = el("span", "", { className: "pips" });
  box.setAttribute("role", "img");
  box.setAttribute("aria-label", `Open to: ${classYears(who)}`);
  box.append(...YEARS.map(([bit, , tag]) => el("i", tag, { className: who & bit ? (bit === +year ? "in me" : "in") : "" })));
  return box;
}

function row([job, ...also]) {
  const item = el("li"), main = el("div", "", { className: "job" });
  const title = link(job, job.title), company = el("p", job.company), spot = place(job);
  title.className = "t";
  if (since && job.posted > since) company.append(" ", el("mark", "New"));
  const cities = spot.split(" · ");
  main.append(company, title, el("p", cities.length > 3 ? `${cities.slice(0, 2).join(" · ")} and ${cities.length - 2} more places` : spot, { className: "dim", title: cities.length > 3 ? spot : "" }));
  const rules = el("p", "", { className: "facts" });
  const year = own() ? "" : form.elements.year.value;
  if (job.who) rules.append(pips(job.who, year));
  else if (year) rules.append(el("span", "No year listed", { className: "dim" }));
  if (job.pay) rules.append(el("b", job.pay));
  if (job.closes) rules.append(el("span", `Closes ${day(job.closes)}`));
  for (const tag of [job.gpa && `${job.gpa} GPA`, job.remote && !/remote/i.test(spot) && "Remote", job.noVisa && (job.federal ? "US citizens only" : "No visa sponsorship"), job.listed && "From a student list"]) {
    if (tag) rules.append(el("span", tag));
  }
  const fits = job.skills && match(job);
  if (fits) {
    const line = el("small", "", { className: "match" });
    line.append(el("strong", fits.level, { className: fits.level.slice(0, 4).toLowerCase() }));
    if (fits.have.length) line.append(` You have ${fits.have.slice(0, 6).join(", ")}.`);
    if (fits.missing.length) line.append(` Also asks for ${fits.missing.slice(0, 6).join(", ")}.`);
    main.append(line);
  }
  item.append(badge(job), main, rules, el("time", day(job.posted), { dateTime: job.posted, title: `Posted ${job.posted}` }), actions(job));
  if (also.length) {
    const rest = el("details");
    rest.append(el("summary", `+${also.length} more ${also.length === 1 ? "posting" : "postings"}`), ...also.map((other) => link(other, place(other) || other.title)));
    item.append(rest);
  }
  return item;
}

function show() {
  const all = listed ? matches : order;
  (listed ? list : board).append(...all.slice(shown, shown + PAGE).map((item, i) => (listed ? row(item) : tile(item, shown + i))));
  shown += PAGE;
  more.hidden = shown >= all.length;
}

// Dollars an hour, so a monthly and an hourly ad can be compared. 0 if the ad gives no clear US pay.
const HOURS = { hr: 1, wk: 40, mo: 173.3 };
function hourly(pay) {
  const [, low, lowK, high, highK, unit] = pay.match(/^\$([\d.,]+)(k?)(?:–\$([\d.,]+)(k?))?(?:\/(hr|wk|mo))?$/) || [];
  if (!low) return 0;
  const most = +(high || low).replaceAll(",", "") * ((high ? highK : lowK) ? 1000 : 1);
  const rate = unit ? most / HOURS[unit] : most >= 15000 ? most / 2080 : most < 200 ? most : 0; // "$6,000" alone may be a stipend
  return rate <= 250 ? rate : 0;
}

// What a tile says depends on the order: how many, how much, until when or since when.
const SAYS = {
  "": { value: (roles) => -roles.length, text: (roles) => roles.length.toLocaleString() },
  pay: { value: (roles) => -Math.max(...roles.map(([job]) => job.rate)), text: (roles) => `$${Math.round(Math.max(...roles.map(([job]) => job.rate)))}/hr` },
  closes: { value: (roles) => +roles.map(([job]) => job.closes).sort()[0].replaceAll("-", ""), text: (roles) => day(roles.map(([job]) => job.closes).sort()[0]).split(",")[0] },
  newest: { value: (roles) => -roles.map(([job]) => job.posted).sort().at(-1).replaceAll("-", ""), text: (roles) => day(roles.map(([job]) => job.posted).sort().at(-1)).split(",")[0] },
};

const label = (key, roles) => BRANDS[key]?.[0] || roles[0][0].company;
const light = (color) => 0.3 * parseInt(color.slice(1, 3), 16) + 0.59 * parseInt(color.slice(3, 5), 16) + 0.11 * parseInt(color.slice(5, 7), 16) > 140;
const numbers = new Map(); // a steady name per company, so the browser can slide its tile to the new spot

// _tile_html() in bot/render.py draws the same thing for the first paint.
function tile({ key, roles, text }, i) {
  const item = el("li", "", { className: "tile" }), open = el("a", "", { href: `#at=${encodeURIComponent(key)}` });
  const color = BRANDS[key]?.[1], sort = form.elements.sort.value;
  if (color) {
    item.style.background = color;
    item.dataset.ink = light(color) ? "dark" : "light";
    open.append(el("img", "", { src: `logos/${BRANDS[key][2]}`, alt: "", loading: i < 24 ? "eager" : "lazy" }));
  }
  if (sort ? i === 0 : color && roles.length >= 40) item.classList.add("xl");
  else if (sort ? i < 4 : color && roles.length >= 15) item.classList.add("wide");
  open.append(el("b", label(key, roles)), el("span", text, { className: "n" }));
  if (i < 36) {
    if (!numbers.has(key)) numbers.set(key, numbers.size);
    item.style.viewTransitionName = `t${numbers.get(key)}`;
  }
  item.append(open);
  return item;
}

function gather(sort) {
  firms = new Map();
  for (const group of matches) {
    const key = group[0].logo || group[0].company;
    if (firms.has(key)) firms.get(key).push(group);
    else firms.set(key, [group]);
  }
  const { value, text } = SAYS[sort] || SAYS[""];
  order = [...firms].map(([key, roles]) => ({ key, roles, rank: roles[0][0].rank, value: value(roles), text: text(roles) }));
  // Names people know come first, except for deadlines, where a day late is too late.
  const known = ({ rank }) => (sort ? Number(rank > 2) : rank);
  order.sort(sort === "closes" ? (a, b) => a.value - b.value || a.rank - b.rank : (a, b) => known(a) - known(b) || a.value - b.value);
}

// A company's jobs, at an address of their own: Back closes them, and the link can be shared.
function openFirm() {
  const key = location.hash.startsWith("#at=") && decodeURIComponent(location.hash.slice(4));
  const roles = key && firms.get(key);
  if (!roles) return firm.open && firm.close();
  const picture = firm.querySelector("img"), color = BRANDS[key]?.[1];
  picture.hidden = !color;
  if (color) picture.src = `logos/${BRANDS[key][2]}`;
  const top = firm.querySelector(".top");
  top.style.background = color || "";
  top.dataset.ink = color && light(color) ? "dark" : "light";
  firm.querySelector("h2").textContent = label(key, roles);
  firm.querySelector("ol").replaceChildren(...roles.map(row));
  if (!firm.open) firm.showModal();
  firm.scrollTop = 0;
}

// Household names, then other well-known companies, then everyone else. Inside each, one role per
// company before repeats, and ads that name the picked year before ads that name none.
function spread(rows, year) {
  const sections = [], times = new Map();
  for (const group of rows) {
    const { company, logo, who, rank } = group[0];
    const name = logo || company; // Sony Music and Sony Music Global share a logo
    const nth = times.get(name) || 0;
    times.set(name, nth + 1);
    const at = (rank - 1) * 8 + Math.min(nth, 3) * 2 + Number(!!year && !who);
    (sections[at] ||= []).push(group);
  }
  return sections.flat();
}

const byYear = (a, b) => Number(!a.who) - Number(!b.who);
const byDeadline = (a, b) => a.closes.localeCompare(b.closes);

function filter() {
  document.body.classList.toggle("own", own());
  mine.toggleAttribute("aria-current", own());
  if (own()) {
    listed = true;
    board.replaceChildren();
    note.hidden = learn.hidden = true;
    matches = Object.values(saved).reverse().map((job) => [job]);
    list.replaceChildren();
    shown = 0;
    show();
    count.textContent = matches.length ? `${matches.length} saved` : "No saved jobs yet";
    if (!matches.length) {
      note.textContent = "Use the bookmark beside a job to save it here.";
      note.hidden = false;
    }
    return;
  }
  if (!groups) return (count.textContent = "Loading the full list…");
  const f = { ...DEFAULTS, ...Object.fromEntries(new FormData(form)) };
  const words = plain(f.q).split(" ").filter(Boolean);
  const fits = (job) =>
    (!f.field || job.field === f.field) && (!f.kind || job.kind === f.kind) && !(f.visa && job.noVisa) && (!f.pay || /\d/.test(job.pay)) &&
    (!f.summer || (job.name.includes(" summer ") && job.name.includes(f.summer))) &&
    (!f.place || (f.place === "us" ? job.near : job.remote)) &&
    words.every((word) => job.text.includes(` ${word}`) || (SHORT[word] && job.text.includes(` ${SHORT[word]}`)));
  document.querySelector("#sure").hidden = !f.year;
  const applied = [f.gpa, f.year && f.sure, f.summer, f.pay, f.visa].filter(Boolean).length;
  active.textContent = applied ? ` (${applied})` : "";
  let hidden = 0, confirmed = 0;
  matches = [];
  for (const group of groups) {
    // One role can have different requirements in different cities. Count each year once.
    let eligible = false;
    const places = [];
    for (const job of group) {
      if (!fits(job) || (f.sort === "closes" && !job.closes) || (f.sort === "pay" && !job.rate)) continue;
      if (f.gpa && job.gpa && +job.gpa > +f.gpa) continue;
      eligible = true;
      if (f.year && (job.who || f.sure) && !(job.who & f.year)) continue;
      places.push(job);
    }
    if (!eligible) continue;
    if (!places.length) {
      hidden++;
      continue;
    }
    if (places.some((job) => job.who & f.year)) confirmed++;
    if (places.length > 1) {
      if (!f.sort) places.sort(byYear);
      if (f.sort === "closes") places.sort(byDeadline);
    }
    matches.push(places);
  }
  matches.sort((a, b) => b[0].posted.localeCompare(a[0].posted));
  const fresh = since ? matches.filter(([job]) => job.posted > since).length : 0;
  if (f.sort === "match") matches = matches.map((group) => [match(group[0])?.score ?? -1, group]).sort((a, b) => b[0] - a[0]).map(([, group]) => group);
  else if (f.sort === "closes") matches.sort((a, b) => byDeadline(a[0], b[0]));
  else if (f.sort === "pay") matches.sort((a, b) => b[0].rate - a[0].rate);
  else if (!f.sort) matches = spread(matches, f.year);
  gather(f.sort);
  // Looking for something exact needs the jobs themselves. Everything else is a wall of companies.
  const slide = !listed && board.childElementCount && document.startViewTransition && !matchMedia("(prefers-reduced-motion: reduce)").matches;
  listed = words.length > 0 || f.sort === "match";
  const draw = () => {
    list.replaceChildren();
    board.replaceChildren();
    shown = 0;
    show();
  };
  if (slide && !listed && !firm.open) document.startViewTransition(draw);
  else draw();
  const noun = { intern: "internship", entry: "job", "": "opening" }[f.kind];
  const me = YEARS.find(([bit]) => bit === +f.year)?.[1];
  count.textContent = matches.length ? `${matches.length.toLocaleString()} ${noun}${matches.length === 1 ? "" : "s"} at ${order.length.toLocaleString()} ${order.length === 1 ? "company" : "companies"}` : "Nobody, with these filters";
  const info = [];
  if (!matches.length) info.push("Try a broader search or reset the filters.");
  else if (me) {
    info.push(confirmed ? `${confirmed.toLocaleString()} say they take ${me}${matches.length > confirmed ? ", the rest list no year" : ""}.` : "None of these ads list a year.");
    if (hidden) info.push(`${hidden.toLocaleString()} for other years ${hidden === 1 ? "is" : "are"} hidden.`);
  }
  if (f.sort === "pay" && !listed) info.push("Highest pay an ad lists, best-known companies first.");
  if (fresh) info.push(`${fresh.toLocaleString()} new since your last visit.`);
  note.textContent = info.join(" ");
  note.hidden = !info.length;
  // The skills these ads ask for most that the person lacks.
  const wanted = {};
  if (mySkills.size) for (const [job] of matches) for (const name of job.skills) if (!has(name)) wanted[name] = (wanted[name] || 0) + 1;
  const top = Object.entries(wanted).sort((a, b) => b[1] - a[1]).slice(0, 4);
  learn.hidden = !top.length;
  learn.textContent = `Skills worth learning for these: ${top.map(([name, times]) => `${name} (${times} ads)`).join(", ")}`;
  const query = new URLSearchParams(Object.entries(f).filter(([key, value]) => value !== DEFAULTS[key]));
  reset.hidden = !query.size;
  history.replaceState(null, "", (query.size ? `?${query}` : location.pathname) + (location.hash.startsWith("#at=") ? location.hash : ""));
  store.set("filters", String(query));
}

// A link decides the filters; without one, pick up where this person left off.
for (const [key, value] of new URLSearchParams(location.search || store.get("filters", ""))) {
  const input = form.elements[key];
  if (!Object.hasOwn(DEFAULTS, key)) continue;
  if (key === "sort" && value === "match" && !mySkills.size) continue;
  if (input?.type === "checkbox") input.checked = !!value;
  else if (input) input.value = value;
  if (input?.selectedIndex === -1) input.selectedIndex = 0;
}
const learn = document.querySelector("#learn"), chips = document.querySelector("#chips"), said = document.querySelector("#cvsaid");
const cv = document.querySelector("#cvtext"), adder = document.querySelector("#addskill");
document.querySelector("#skillnames").append(...SKILLS.map(([name]) => el("option", "", { value: name })));

function drawSkills() {
  store.set("skills", [...mySkills]);
  chips.replaceChildren(...[...mySkills].map((name) => {
    const chip = el("button", `${name} ×`, { type: "button", ariaLabel: `Remove ${name}` });
    chip.onclick = () => {
      mySkills.delete(name);
      drawSkills();
      filter();
    };
    return chip;
  }));
  if (!mySkills.size) chips.textContent = "None yet";
  document.querySelector("#clearme").hidden = !mySkills.size;
  form.querySelector("[value=match]").parentNode.hidden = !mySkills.size;
  if (!mySkills.size && form.elements.sort.value === "match") form.querySelector('[name=sort][value=""]').checked = true;
}

// Fill in skills, GPA and year from a résumé.
function readResume(text) {
  const found = known.filter(([, pattern]) => pattern.test(text)).map(([name]) => name);
  // "python, excel" typed in lower case is still a list of skills.
  if (text.length < 400) for (const part of text.split(/[,;\n]/)) {
    const name = SKILLS.find(([name]) => name.toLowerCase() === part.trim().toLowerCase())?.[0];
    if (name && !found.includes(name)) found.push(name);
  }
  found.forEach((name) => mySkills.add(name));
  const told = [`${found.length} skill${found.length === 1 ? "" : "s"}`];
  const gpa = text.match(/GPA\D{0,20}([0-4]\.\d{1,2})/i) || text.match(/\b([2-4]\.\d{1,2})\s*(?:\/\s*4(?:\.0+)?)?\s*(?:cumulative |overall )?GPA/i);
  if (gpa && +gpa[1] <= 4) {
    form.elements.gpa.value = gpa[1];
    told.push(`${gpa[1]} GPA`);
  }
  // "Expected May 2029": the last graduation date still ahead. After July, this year's class has left.
  const now = new Date(), summer = now.getFullYear() + (now.getMonth() >= 7);
  const ends = [...text.matchAll(/(?:expected|anticipated|graduat\w*|class of|present|bachelor|b\.?s\.?|b\.?a\.?|degree)[^\n]{0,80}?\b(20[2-3]\d)\b|\b(20[2-3]\d)\s*\(?(?:expected|anticipated)/gi)].map((m) => +(m[1] || m[2])).filter((year) => year >= summer && year <= summer + 4);
  const advanced = /\b(?:ph\.?d|master of|master['’]s|m\.s\.|mba)\b[^\n]{0,80}(?:expected|candidate|present|20[2-3]\d)/i.test(text);
  if (ends.length || advanced) {
    const bit = advanced ? 16 : 8 >> Math.min(3, Math.max(...ends) - summer);
    form.elements.year.value = bit;
    told.push(YEARS.find(([year]) => year === bit)[1].replace("freshmen", "freshman").replace(/s$/, ""));
  }
  drawSkills();
  if (mySkills.size) form.elements.sort.value = "match";
  said.textContent = found.length || told.length > 1 ? `Found ${told.join(", ")}. Fix anything that’s wrong.` : "Found no skills I know. Add some by hand.";
  filter();
}

document.querySelector("#readcv").addEventListener("click", () => (cv.value.trim() ? readResume(cv.value) : cv.focus()));
document.querySelector("#cv").addEventListener("change", async ({ target }) => {
  const file = target.files[0];
  if (!file) return;
  said.textContent = "Reading…";
  try {
    let text = "";
    if (/pdf$/i.test(file.name) || file.type === "application/pdf") {
      const pdf = await import("./pdf/pdf.min.mjs");
      pdf.GlobalWorkerOptions.workerSrc = new URL("pdf/pdf.worker.min.mjs", document.baseURI).href;
      const book = await pdf.getDocument({ data: await file.arrayBuffer() }).promise;
      for (let n = 1; n <= Math.min(book.numPages, 6); n++) {
        const { items } = await (await book.getPage(n)).getTextContent();
        text += items.map((item) => item.str + (item.hasEOL ? "\n" : "")).join("") + "\n";
      }
    } else text = await file.text();
    if (text.trim().length < 40) said.textContent = "That file has no readable text, so it’s probably a scan. Paste the text instead.";
    else readResume(text);
  } catch {
    said.textContent = "I couldn’t open that file. Paste the text instead.";
  }
  target.value = "";
});
function addSkill() {
  const name = SKILLS.find(([name]) => name.toLowerCase() === adder.value.trim().toLowerCase())?.[0];
  if (!name) return;
  mySkills.add(name);
  adder.value = "";
  drawSkills();
  filter();
}
adder.addEventListener("input", addSkill);
adder.addEventListener("keydown", (event) => event.key === "Enter" && (event.preventDefault(), addSkill()));
document.querySelector("#clearme").addEventListener("click", () => {
  mySkills.clear();
  cv.value = said.textContent = "";
  drawSkills();
  filter();
});
drawSkills();

const later = () => {
  clearTimeout(timer);
  timer = setTimeout(filter, 120);
};
form.addEventListener("input", later);
form.addEventListener("reset", () => {
  extras.open = false;
  later();
});
openResume.onclick = () => {
  resume.hidden = !resume.hidden;
  openResume.setAttribute("aria-expanded", String(!resume.hidden));
  if (!resume.hidden) {
    resume.scrollIntoView({ block: "nearest" });
    document.querySelector("#cv").focus({ preventScroll: true });
  }
};
document.addEventListener("click", (event) => {
  if (extras.open && !extras.contains(event.target)) extras.open = false;
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && extras.open) {
    extras.open = false;
    extras.querySelector("summary").focus();
  }
});
mine.addEventListener("click", () => {
  const nav = mine.closest("nav");
  if (nav.matches(":popover-open")) nav.hidePopover();
});
addEventListener("hashchange", () => {
  if (own() !== document.body.classList.contains("own")) filter();
  openFirm();
});
firm.addEventListener("close", () => {
  if (location.hash.startsWith("#at=")) history.replaceState(null, "", location.pathname + location.search);
});
firm.addEventListener("click", (event) => {
  if (event.target === firm || event.target.id === "shut") firm.close();
});
tally();
if (own()) filter();
form.addEventListener("submit", (event) => {
  event.preventDefault();
  document.activeElement.blur(); // closes the phone keyboard, which covers the results
});
more.addEventListener("click", () => {
  const next = shown;
  show();
  (listed ? list : board).children[next].querySelector("a").focus({ preventScroll: true });
});
if (location.search) count.textContent = "Loading the full list…";
fetch("search.json")
  .then((response) => (response.ok ? response.json() : Promise.reject(response.status)))
  .then((rows) => {
    groups = rows.map(([title, company, field, kind, places, logo = "", rank = 3]) =>
      places.filter((spot) => !spot[7] || spot[7] >= today).map(([posted, url, where, pay, flags, who, gpa, closes, skills]) => ({
        who, gpa, closes, logo, rank, skills: skills.map((i) => SKILLS[i][0]), listed: flags & 16, title, company, field, kind, posted, url, where, pay, rate: hourly(pay), near: flags & 1, remote: flags & 2, noVisa: flags & 4, federal: flags & 8,
        name: plain(title),
        text: plain(`${title} ${company} ${where} ${states(where)}${flags & 2 ? " remote" : ""}`),
      })),
    ).filter((group) => group.length);
    filter();
    openFirm();
  })
  .catch(() => {
    clearTimeout(timer);
    for (const control of form.elements) control.disabled = true;
    openResume.disabled = true;
    if (!own()) count.textContent = "Search could not load. Reload to try again. The wall below is unfiltered.";
  });
