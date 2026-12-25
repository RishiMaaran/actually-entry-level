const form = document.querySelector("#filters"), list = document.querySelector("#jobs");
const count = document.querySelector("#count"), more = document.querySelector("#more");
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
let groups, matches = [], shown = 0, timer;

function el(tag, text, props) {
  const node = Object.assign(document.createElement(tag), props);
  if (text) node.textContent = text;
  return node;
}

const link = (job, text) => el("a", text, { href: job.url, rel: "nofollow noopener" });
const place = (job) => job.where || (job.remote ? "Remote" : "");
// "C++, Montréal" becomes " c++ montreal ", so a search word can match the start of any word.
const plain = (text) => ` ${text.normalize("NFD").toLowerCase().replace(/\p{M}/gu, "").replace(/[^\p{L}\p{N}+#]+/gu, " ").trim()} `;

const YEARS = [[1, "freshmen"], [2, "sophomores"], [4, "juniors"], [8, "seniors"], [16, "grad students"]];
const day = (iso) => {
  const [year, month, date] = iso.split("-");
  return `${MONTHS[month - 1]} ${+date}${+year === new Date().getFullYear() ? "" : `, ${year}`}`;
};
// The same words as fit() in bot/render.py.
function fit(job) {
  const names = YEARS.filter(([bit]) => job.who & bit).map(([, name]) => name);
  const people = names.length === 5 ? "Any year" : job.who === 16 ? "Grad students only" : names.join(", ").replace(/^./, (first) => first.toUpperCase());
  return [people, job.gpa && `${job.gpa} GPA`, job.closes && `Closes ${day(job.closes)}`].filter(Boolean).join(" · ");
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
  else saved[job.url] = Object.fromEntries(["title", "company", "where", "pay", "posted", "url", "remote", "noVisa", "federal", "who", "gpa", "closes", "skills", "listed"].map((key) => [key, job[key]]));
  store.set("saved", saved);
  tally();
}

function tally() {
  const total = Object.keys(saved).length;
  mine.textContent = total ? `My jobs (${total})` : "My jobs";
}

function actions(job) {
  const box = el("div", "", { className: "do" });
  if (location.hash === "#mine") {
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
  const button = el("button", "", { type: "button" });
  const draw = () => {
    button.textContent = saved[job.url] ? "Saved" : "Save";
    button.ariaPressed = String(!!saved[job.url]);
    button.ariaLabel = `${button.textContent}: ${job.title}, ${job.company}`;
  };
  button.onclick = () => {
    keep(job);
    draw();
  };
  draw();
  box.append(button);
  return box;
}

function row([job, ...also]) {
  const item = el("li"), main = link(job), side = el("p");
  if (since && job.posted > since) main.append(el("mark", "New"));
  main.append(el("b", job.title), el("span", [job.company, place(job)].filter(Boolean).join(" · ")));
  const rule = fit(job);
  if (rule) main.append(el("small", rule, { className: job.who & form.elements.year.value ? "yours" : "" }));
  const fits = match({ ...job, skills: job.skills || [] });
  if (fits) {
    const line = el("small", "", { className: "match" });
    line.append(el("strong", fits.level, { className: fits.level.slice(0, 4).toLowerCase() }));
    if (fits.have.length) line.append(` You have ${fits.have.slice(0, 6).join(", ")}.`);
    if (fits.missing.length) line.append(` Also asks for ${fits.missing.slice(0, 6).join(", ")}.`);
    main.append(line);
  }
  for (const tag of [job.pay, job.remote && "Remote", job.noVisa && (job.federal ? "US citizens only" : "No visa sponsorship"), job.listed && "Not read by us"]) if (tag) side.append(el("i", tag));
  side.append(el("time", day(job.posted), { dateTime: job.posted }));
  item.append(main, side, actions(job));
  if (also.length) {
    const rest = el("details");
    rest.append(el("summary", `+${also.length} more ${also.length === 1 ? "posting" : "postings"}`), ...also.map((other) => link(other, place(other) || other.title)));
    item.append(rest);
  }
  return item;
}

function show() {
  list.append(...matches.slice(shown, shown + PAGE).map(row));
  shown += PAGE;
  more.hidden = shown >= matches.length;
}

// Three rows per company, then the rest, so one employer cannot fill the first screens.
function spread(rows) {
  const seen = {}, first = [], rest = [];
  for (const group of rows) {
    const { company } = group[0];
    seen[company] = (seen[company] || 0) + 1;
    (seen[company] > 3 ? rest : first).push(group);
  }
  return first.concat(rest);
}

function filter() {
  const own = location.hash === "#mine";
  document.body.classList.toggle("own", own);
  mine.toggleAttribute("aria-current", own);
  if (own) {
    matches = Object.values(saved).reverse().map((job) => [job]);
    list.replaceChildren();
    shown = 0;
    show();
    count.textContent = matches.length ? `${matches.length} saved in this browser` : "Nothing saved yet. Press Save next to a job and it shows up here.";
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
  const open = (job) => !(f.year && job.who && !(job.who & f.year)) && !(f.gpa && job.gpa && +job.gpa > +f.gpa) && (!f.sure || !f.year || job.who & f.year);
  document.querySelector("#sure").hidden = !f.year;
  const wider = groups.map((group) => group.filter(fits)).filter((group) => group.length);
  matches = wider.map((group) => group.filter(open)).filter((group) => group.length);
  matches.sort((a, b) => (a[0].posted < b[0].posted) - (a[0].posted > b[0].posted));
  const fresh = since ? matches.filter(([job]) => job.posted > since).length : 0;
  if (f.sort === "match") matches = matches.map((group) => [match(group[0])?.score ?? -1, group]).sort((a, b) => b[0] - a[0]).map(([, group]) => group);
  else if (f.sort) matches = matches.filter(([job]) => job.closes).sort((a, b) => (a[0].closes > b[0].closes) - (a[0].closes < b[0].closes));
  else if (!words.length) matches = spread(matches);
  list.replaceChildren();
  shown = 0;
  show();
  const noun = { intern: "internship", entry: "job", "": "opening" }[f.kind];
  const me = YEARS.find(([bit]) => bit === +f.year)?.[1], hidden = f.sure || f.sort === "closes" ? 0 : wider.length - matches.length;
  count.textContent = matches.length
    ? `${matches.length.toLocaleString()} ${noun}${matches.length === 1 ? "" : "s"}${f.sort === "closes" ? " with a deadline" : ""}${hidden ? `. Hid ${hidden.toLocaleString()} that ${me && !f.gpa ? `don’t take ${me}` : "don’t fit you"}` : ""}${fresh && !f.sort ? `. ${fresh.toLocaleString()} new since your last visit` : ""}`
    : "Nothing matches. Try fewer words or untick a box.";
  // The skills these ads ask for most that the person lacks.
  const wanted = {};
  if (mySkills.size) for (const [job] of matches) for (const name of job.skills) if (!has(name)) wanted[name] = (wanted[name] || 0) + 1;
  const top = Object.entries(wanted).sort((a, b) => b[1] - a[1]).slice(0, 4);
  learn.hidden = !top.length;
  learn.textContent = `Skills worth learning for these: ${top.map(([name, times]) => `${name} (${times} ads)`).join(", ")}`;
  const query = new URLSearchParams(Object.entries(f).filter(([key, value]) => value !== DEFAULTS[key]));
  history.replaceState(null, "", query.size ? `?${query}` : location.pathname);
  store.set("filters", String(query));
}

// A link decides the filters; without one, pick up where this person left off.
for (const [key, value] of new URLSearchParams(location.search || store.get("filters", ""))) {
  const input = form.elements[key];
  if (key === "sort" && value === "match" && !mySkills.size) continue;
  if (input?.type === "checkbox") input.checked = !!value;
  else if (input instanceof RadioNodeList) for (const radio of input) radio.checked = radio.value === value;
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
  const best = form.elements.sort.querySelector("[value=match]");
  best.hidden = best.disabled = !mySkills.size;
  if (!mySkills.size && form.elements.sort.value === "match") form.elements.sort.value = "";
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
    for (const radio of form.elements.year) radio.checked = radio.value === String(bit);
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
form.elements.sort.addEventListener("input", later); // it sits next to the list, outside the form
if (matchMedia("(max-width:760px)").matches) document.querySelector(".only").open = false;
addEventListener("hashchange", filter);
tally();
if (location.hash === "#mine") filter();
form.addEventListener("submit", (event) => {
  event.preventDefault();
  document.activeElement.blur(); // closes the phone keyboard, which covers the results
});
more.addEventListener("click", () => {
  const next = shown;
  show();
  list.children[next].querySelector("a").focus({ preventScroll: true });
});
if (location.search) count.textContent = "Loading the full list…";
fetch("search.json")
  .then((response) => (response.ok ? response.json() : Promise.reject(response.status)))
  .then((rows) => {
    groups = rows.map(([title, company, field, kind, places]) =>
      places.filter((spot) => !spot[7] || spot[7] >= today).map(([posted, url, where, pay, flags, who, gpa, closes, skills]) => ({
        who, gpa, closes, skills: skills.map((i) => SKILLS[i][0]), listed: flags & 16, title, company, field, kind, posted, url, where, pay, near: flags & 1, remote: flags & 2, noVisa: flags & 4, federal: flags & 8,
        name: plain(title),
        text: plain(`${title} ${company} ${where} ${states(where)}${flags & 2 ? " remote" : ""}`),
      })),
    ).filter((group) => group.length);
    filter();
  })
  .catch(() => {
    form.removeEventListener("input", later);
    clearTimeout(timer);
    count.textContent = "Search could not load. Reload the page to try again. Below are the newest jobs, not filtered.";
  });
