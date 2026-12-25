// Finds the job ad on the page: {title, text}, or null when there is none.
globalThis.readAd = () => {
  const picked = String(getSelection()).trim();
  if (picked.length > 80) return { picked: true, text: picked };
  for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
    try {
      const data = [JSON.parse(script.textContent)].flat().flatMap((item) => item["@graph"] || item);
      const job = data.find((item) => item?.["@type"] === "JobPosting" && item.description);
      if (!job) continue;
      const decode = (html) => new DOMParser().parseFromString(html, "text/html").body.textContent;
      let html = job.description;
      if (!html.includes("<")) html = decode(html);
      html = html.replace(/<li\b[^>]*>/gi, "\n• ").replace(/<(?:br|\/?(?:p|div|li|ul|ol|h\d|tr|section|table))\b[^>]*>/gi, "\n");
      return { title: decode(job.title || ""), text: decode(html) };
    } catch {
      // Not valid JSON: the page's own mistake, so look at the next one.
    }
  }
  const main = document.querySelector("main, [role=main], article") || document.body, text = main.innerText.trim();
  return text ? { title: document.querySelector("h1")?.innerText.trim(), text } : null;
};
