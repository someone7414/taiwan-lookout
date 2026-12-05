(() => {
  const root = document.documentElement;
  function setLang(l) {
    root.dataset.lang = l;
    root.lang = l === "en" ? "en" : "zh-Hant-TW";
    try { localStorage.setItem("lk-lang", l); } catch (e) {}
    document.querySelectorAll("[data-set-lang]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.setLang === l ? "true" : "false"));
    document.querySelectorAll("[data-ph-en]").forEach((i) => {
      if (!i.dataset.phZh) i.dataset.phZh = i.placeholder;
      i.placeholder = l === "en" ? i.dataset.phEn : i.dataset.phZh;
    });
    document.dispatchEvent(new CustomEvent("lk:lang", { detail: l }));
  }
  document.querySelectorAll("[data-set-lang]").forEach((b) => b.addEventListener("click", () => setLang(b.dataset.setLang)));
  setLang(root.dataset.lang || "zh");

  // table filters
  document.querySelectorAll("input[data-filter]").forEach((inp) => {
    const rows = [...document.querySelectorAll(inp.dataset.filter + " tbody tr")];
    inp.addEventListener("input", () => {
      const q = inp.value.trim().toLowerCase();
      rows.forEach((r) => (r.hidden = q && !(r.dataset.q || r.textContent.toLowerCase()).includes(q)));
    });
  });

  // chart tooltips
  document.querySelectorAll(".chart").forEach((fig) => {
    const tip = document.createElement("div");
    tip.className = "tip"; tip.hidden = true; fig.appendChild(tip);
    fig.querySelectorAll("[data-tip]").forEach((bar) => {
      const show = () => {
        const fr = fig.getBoundingClientRect(), br = bar.getBoundingClientRect();
        tip.textContent = bar.dataset.tip; tip.hidden = false;
        tip.style.left = br.left - fr.left + br.width / 2 + "px"; tip.style.top = br.top - fr.top - 4 + "px";
        bar.classList.add("on");
      };
      const hide = () => { tip.hidden = true; bar.classList.remove("on"); };
      bar.addEventListener("pointerenter", show); bar.addEventListener("pointerleave", hide);
      bar.addEventListener("pointerdown", show);
    });
  });
})();
