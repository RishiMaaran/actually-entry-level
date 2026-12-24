const form = document.querySelector("#filters"), list = document.querySelector("#jobs");
const count = document.querySelector("#count"), more = document.querySelector("#more");
const PAGE = 60;
const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
const SHORT = { nyc: "new york", sf: "san francisco", swe: "software engineer", ml: "machine learning" };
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

function row([job, ...also]) {
  const item = el("li"), main = link(job), side = el("p");
  main.append(el("b", job.title), el("span", [job.company, place(job)].filter(Boolean).join(" · ")));
  for (const tag of [job.pay, job.remote && "Remote", job.noVisa && (job.federal ? "US citizens only" : "No visa sponsorship")]) if (tag) side.append(el("i", tag));
  const [year, month, day] = job.posted.split("-");
  const suffix = +year === new Date().getFullYear() ? "" : `, ${year}`;
  side.append(el("time", `${MONTHS[month - 1]} ${+day}${suffix}`, { dateTime: job.posted }));
  item.append(main, side);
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
  if (!groups) return (count.textContent = "Loading the full list…");
  const f = Object.fromEntries(new FormData(form));
  const words = plain(f.q).split(" ").filter(Boolean);
  const keep = (job) =>
    (!f.field || job.field === f.field) && (!f.kind || job.kind === f.kind) && !(f.visa && job.noVisa) &&
    (!f.place || (f.place === "us" ? job.near : job.remote)) &&
    words.every((word) => job.text.includes(` ${word}`) || (SHORT[word] && job.text.includes(` ${SHORT[word]}`)));
  matches = groups.map((group) => group.filter(keep)).filter((group) => group.length);
  matches.sort((a, b) => (a[0].posted < b[0].posted) - (a[0].posted > b[0].posted));
  if (!words.length) matches = spread(matches);
  list.replaceChildren();
  shown = 0;
  show();
  const total = matches.length.toLocaleString();
  count.textContent = matches.length ? `${total} ${matches.length === 1 ? "job" : "jobs"}, new ones first` : `No jobs match. Try fewer words${f.place ? " or “Anywhere”" : ""}.`;
  const query = new URLSearchParams(Object.entries(f).filter(([key, value]) => value && !(key === "place" && value === "us")));
  if (!f.place) query.set("place", "");
  history.replaceState(null, "", query.size ? `?${query}` : location.pathname);
}

for (const [key, value] of new URLSearchParams(location.search)) {
  const input = form.elements[key];
  if (input?.type === "checkbox") input.checked = true;
  else if (input) input.value = value;
  if (input?.selectedIndex === -1) input.selectedIndex = 0;
}
const later = () => {
  clearTimeout(timer);
  timer = setTimeout(filter, 120);
};
form.addEventListener("input", later);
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
        text: plain(`${title} ${company} ${where}${flags & 2 ? " remote" : ""}`),
      })),
    );
    filter();
  })
  .catch(() => {
    form.removeEventListener("input", later);
    clearTimeout(timer);
    count.textContent = "Search could not load. Reload the page to try again. Below are the newest jobs, not filtered.";
  });
