import { useEffect, useLayoutEffect, useRef } from 'react';

// Sliding active-pill indicator (Politodo ResizeObserver + GPU translate3d pattern).
export function useSlidingPill<T extends HTMLElement = HTMLDivElement>(key: unknown) {
  const ref = useRef<T | null>(null);
  const pillRef = useRef<HTMLSpanElement | null>(null);
  const readyRef = useRef(false);

  const place = (animate: boolean) => {
    const node = ref.current;
    const pill = pillRef.current;
    if (!node || !pill) return;
    const active = node.querySelector<HTMLElement>(':scope > .on');
    if (!active) {
      pill.style.opacity = '0';
      return;
    }
    const reduced =
      document.documentElement.dataset.motion === 'off' ||
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const instant = !animate || !readyRef.current || reduced;
    pill.style.transition = instant ? 'none' : '';
    pill.style.opacity = '1';
    pill.style.width = `${active.offsetWidth}px`;
    pill.style.height = `${active.offsetHeight}px`;
    pill.style.transform = `translate3d(${active.offsetLeft}px, ${active.offsetTop}px, 0)`;
    if (instant) {
      void pill.offsetWidth;
      pill.style.transition = '';
    }
    readyRef.current = true;
  };

  useLayoutEffect(() => {
    const node = ref.current;
    if (!node) return;
    const pill = document.createElement('span');
    pill.className = 'slide-pill';
    pill.setAttribute('aria-hidden', 'true');
    node.prepend(pill);
    pillRef.current = pill;
    readyRef.current = false;

    const ro = new ResizeObserver(() => place(false));
    ro.observe(node);
    for (const child of node.children) {
      if (child !== pill) ro.observe(child);
    }
    const raf = requestAnimationFrame(() => place(false));

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      pill.remove();
      pillRef.current = null;
      readyRef.current = false;
    };
  }, []);

  useEffect(() => {
    const raf = requestAnimationFrame(() => place(true));
    return () => cancelAnimationFrame(raf);
  }, [key]);

  return ref;
}
