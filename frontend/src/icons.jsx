// Line icons for the twelve catalog categories (24px grid, stroke = currentColor).

const PATHS = {
  Laptops: <><rect x="4" y="5" width="16" height="11" rx="1.5" /><path d="M2 19h20" /></>,
  Mobiles: <><rect x="7" y="2.5" width="10" height="19" rx="2" /><path d="M11 18.5h2" /></>,
  Audio: <><path d="M4 15v-3a8 8 0 0 1 16 0v3" /><rect x="3" y="14" width="4" height="6" rx="1.5" /><rect x="17" y="14" width="4" height="6" rx="1.5" /></>,
  Accessories: <><path d="M9 3v4M15 3v4" /><rect x="6" y="7" width="12" height="6" rx="1.5" /><path d="M12 13v3a4 4 0 0 1-4 4H6" /></>,
  Cameras: <><path d="M4 8h3l2-3h6l2 3h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1Z" /><circle cx="12" cy="13" r="3.5" /></>,
  'Home Appliances': <><rect x="5" y="3" width="14" height="18" rx="1.5" /><circle cx="12" cy="13" r="4" /><path d="M8 6.5h2" /></>,
  Gaming: <><path d="M7 8h10a4 4 0 0 1 4 4v1.5a3 3 0 0 1-5.4 1.8L14.5 14h-5l-1.1 1.3A3 3 0 0 1 3 13.5V12a4 4 0 0 1 4-4Z" /><path d="M8 10v3M6.5 11.5h3" /><circle cx="16" cy="11" r=".6" /><circle cx="17.5" cy="12.5" r=".6" /></>,
  Wearables: <><rect x="7" y="7" width="10" height="10" rx="2.5" /><path d="M9 7V3h6v4M9 17v4h6v-4" /><path d="M12 10v2.2l1.4 1" /></>,
  Furniture: <><path d="M6 11V6a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v5" /><path d="M4 11h16v5H4z" /><path d="M6 16v4M18 16v4" /></>,
  Kitchen: <><path d="M4 10h13v6a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4v-6Z" /><path d="M17 12h2.5a1.5 1.5 0 0 1 0 3H17" /><path d="M8 3.5v3M12 3.5v3" /></>,
  Books: <><path d="M12 6.5C10 5 7 4.5 3.5 5v13c3.5-.5 6.5 0 8.5 1.5 2-1.5 5-2 8.5-1.5V5C17 4.5 14 5 12 6.5Z" /><path d="M12 6.5v13" /></>,
  Sports: <><circle cx="12" cy="12" r="8.5" /><path d="M12 3.5c-3 3-3 14 0 17M12 3.5c3 3 3 14 0 17M3.5 12h17" /></>,
}

export const CATEGORY_NAMES = Object.keys(PATHS)

export function CategoryIcon({ name, size = 24, className = '' }) {
  const path = PATHS[name] || <rect x="5" y="5" width="14" height="14" rx="2" />
  return <svg className={`category-icon ${className}`} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{path}</svg>
}
