const paper = document.querySelector("#paper"), how = document.querySelector("#how"), area = document.querySelector("textarea");
let current;

function show(found) {
  current = Check.ad(found.text, found.title || undefined);
  paper.replaceChildren(Sheet.draw(current));
  document.querySelector("#after").hidden = false;
}

document.querySelector("form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (area.value.trim()) show({ text: area.value });
});
document.querySelector("#save").addEventListener("click", () => Sheet.save(current));

async function start() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  // LinkedIn's rules forbid extensions that read or change its pages, so there the person pastes the ad.
  if (/^https?:\/\/([\w-]+\.)*linkedin\.com\//.test(tab?.url || "")) {
    how.textContent = "LinkedIn doesn’t let extensions read its pages. Copy the ad and paste it here.";
    return area.focus();
  }
  try {
    const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["page.js"] })
      .then(() => chrome.scripting.executeScript({ target: { tabId: tab.id }, func: () => readAd() }));
    if (result && Check.claim(result.title || Check.findTitle(result.text))) {
      show(result);
      how.textContent = "Wrong part of the page? Select the ad and click the icon again, or paste it here.";
      return;
    }
    if (result?.picked) return show(result);
    how.textContent = "I don’t see an entry-level title on this page. Select the ad and click the icon again, or paste it here.";
  } catch {
    how.textContent = "Chrome doesn’t let extensions read this page. Paste the ad here.";
  }
}
start();
