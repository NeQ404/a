// 밝은 화면 / 어두운 화면 전환 (선택한 값은 브라우저에 저장됩니다)
(() => {
  const root = document.documentElement;
  const key = 'portfolio-mode';
  const fallback = getComputedStyle(root).getPropertyValue('--default-mode').trim() || 'light';
  try {
    const saved = localStorage.getItem(key);
    if (saved) root.dataset.mode = saved;
  } catch (e) {}
  const button = document.querySelector('[data-mode-toggle]');
  if (!button) return;
  button.addEventListener('click', () => {
    const now = root.dataset.mode || fallback;
    const next = now === 'dark' ? 'light' : 'dark';
    root.dataset.mode = next;
    try { localStorage.setItem(key, next); } catch (e) {}
  });
})();

// 지금 보고 있는 섹션의 메뉴를 강조합니다
(() => {
  const links = document.querySelectorAll('[data-spy]');
  if (!links.length || !('IntersectionObserver' in window)) return;
  const byId = new Map([...links].map((a) => [a.getAttribute('href').slice(1), a]));
  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      links.forEach((a) => a.classList.remove('is-active'));
      const link = byId.get(entry.target.id);
      if (link) link.classList.add('is-active');
    });
  }, { rootMargin: '-40% 0px -55% 0px' });
  byId.forEach((_, id) => {
    const section = document.getElementById(id);
    if (section) observer.observe(section);
  });
})();
