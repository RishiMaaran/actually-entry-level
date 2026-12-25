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
  const file = new File([await Sheet.picture(current)], "entry-level-check.png", { type: "image/png" });
  try {
    if (navigator.canShare?.({ files: [file] })) return await navigator.share({ files: [file] });
    await navigator.clipboard.write([new ClipboardItem({ "image/png": file })]);
    said.textContent = "Picture copied. Paste it anywhere.";
  } catch (error) {
    if (error.name !== "AbortError") said.textContent = "Your browser blocked that. Use Save picture.";
  }
});
