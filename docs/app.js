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
const DEFAULTS = { q: "", field: "", kind: "intern", place: "us", summer: "", pay: "", visa: "" };
// "Austin, TX" is found by "texas", and "Texas" by "tx".
const STATES = "Alabama AL Alaska AK Arizona AZ Arkansas AR California CA Colorado CO Connecticut CT Delaware DE Florida FL Georgia GA Hawaii HI Idaho ID Illinois IL Indiana IN Iowa IA Kansas KS Kentucky KY Louisiana LA Maine ME Maryland MD Massachusetts MA Michigan MI Minnesota MN Mississippi MS Missouri MO Montana MT Nebraska NE Nevada NV New_Hampshire NH New_Jersey NJ New_Mexico NM New_York NY North_Carolina NC North_Dakota ND Ohio OH Oklahoma OK Oregon OR Pennsylvania PA Rhode_Island RI South_Carolina SC South_Dakota SD Tennessee TN Texas TX Utah UT Vermont VT Virginia VA Washington WA West_Virginia WV Wisconsin WI Wyoming WY"
  .split(" ").map((part) => part.replace("_", " ")).reduce((all, part, i, parts) => (i % 2 ? [...all, [parts[i - 1], part]] : all), []);
const CODES = Object.fromEntries(STATES.map(([name, code]) => [code, name]));
function states(where) {
  const found = [...where.matchAll(/(?:,|·|;|-|^)\s*([A-Z]{2})\b/g)].map((m) => CODES[m[1]]);
  return found.concat(STATES.filter(([name]) => where.includes(name)).map(([, code]) => code)).filter(Boolean).join(" ");
}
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

function keep(job) {
  if (saved[job.url]) delete saved[job.url];
  else saved[job.url] = Object.fromEntries(["title", "company", "where", "pay", "posted", "url", "remote", "noVisa", "federal"].map((key) => [key, job[key]]));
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
  for (const tag of [job.pay, job.remote && "Remote", job.noVisa && (job.federal ? "US citizens only" : "No visa sponsorship")]) if (tag) side.append(el("i", tag));
  const [year, month, day] = job.posted.split("-");
  const suffix = +year === new Date().getFullYear() ? "" : `, ${year}`;
  side.append(el("time", `${MONTHS[month - 1]} ${+day}${suffix}`, { dateTime: job.posted }));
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
  matches = groups.map((group) => group.filter(fits)).filter((group) => group.length);
  matches.sort((a, b) => (a[0].posted < b[0].posted) - (a[0].posted > b[0].posted));
  const fresh = since ? matches.filter(([job]) => job.posted > since).length : 0;
  if (!words.length) matches = spread(matches);
  list.replaceChildren();
  shown = 0;
  show();
  const noun = { intern: "internship", entry: "job", "": "opening" }[f.kind];
  count.textContent = matches.length
    ? `${matches.length.toLocaleString()} ${noun}${matches.length === 1 ? "" : "s"}, newest first${fresh ? `. ${fresh.toLocaleString()} new since your last visit` : ""}`
    : "Nothing matches. Try fewer words or untick a box.";
  const query = new URLSearchParams(Object.entries(f).filter(([key, value]) => value !== DEFAULTS[key]));
  history.replaceState(null, "", query.size ? `?${query}` : location.pathname);
  store.set("filters", String(query));
}

// A link decides the filters; without one, pick up where this person left off.
for (const [key, value] of new URLSearchParams(location.search || store.get("filters", ""))) {
  const input = form.elements[key];
  if (input?.type === "checkbox") input.checked = !!value;
  else if (input instanceof RadioNodeList) for (const radio of input) radio.checked = radio.value === value;
  else if (input) input.value = value;
  if (input?.selectedIndex === -1) input.selectedIndex = 0;
}
const later = () => {
  clearTimeout(timer);
  timer = setTimeout(filter, 120);
};
form.addEventListener("input", later);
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
      places.map(([posted, url, where, pay, flags]) => ({
        title, company, field, kind, posted, url, where, pay, near: flags & 1, remote: flags & 2, noVisa: flags & 4, federal: flags & 8,
        name: plain(title),
        text: plain(`${title} ${company} ${where} ${states(where)}${flags & 2 ? " remote" : ""}`),
      })),
    );
    filter();
  })
  .catch(() => {
    form.removeEventListener("input", later);
    clearTimeout(timer);
    count.textContent = "Search could not load. Reload the page to try again. Below are the newest jobs, not filtered.";
  });
