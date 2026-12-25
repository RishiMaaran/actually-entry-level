const paste = document.querySelector("#ad"), paper = document.querySelector("#paper"), examples = [...paper.children];
const next = document.querySelector("#next"), save = document.querySelector("#save"), share = document.querySelector("#share"), said = document.querySelector("#said");
let at = 0, current = JSON.parse(examples[0]?.dataset.ad || "null");

document.querySelector("#tool").hidden = false;

next.addEventListener("click", () => {
  at = (at + 1) % examples.length;
  paper.replaceChildren(examples[at]);
  examples[at].hidden = false;
  current = JSON.parse(examples[at].dataset.ad);
  said.textContent = "";
});

document.querySelector("#tool").addEventListener("submit", (event) => {
  event.preventDefault();
  said.textContent = "";
  if (!paste.value.trim()) return paste.focus();
  current = Check.ad(paste.value);
  const sheet = Sheet.draw(current);
  sheet.tabIndex = -1;
  paper.replaceChildren(sheet);
  save.hidden = share.hidden = false;
  sheet.focus({ preventScroll: true });
  if (matchMedia("(max-width:760px)").matches) sheet.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" });
});

save.addEventListener("click", () => Sheet.save(current));

share.addEventListener("click", async () => {
  said.textContent = await Sheet.share(current);
});
