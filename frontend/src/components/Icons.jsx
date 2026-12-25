// Small inline icons. Decorative: the buttons around them carry the labels.
function Icon({ className = "h-5 w-5", children, ...props }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={className} {...props}>
      {children}
    </svg>
  );
}

const SOLID = { fill: "currentColor", stroke: "none" };

export const PlayIcon = (props) => (
  <Icon {...SOLID} {...props}>
    <path d="M8 5.1v13.8a1 1 0 0 0 1.5.9l11.200-6.900a1 1 0 0 0 0-1.800L9.500 4.200A1 1 0 0 0 8 5.100Z" />
  </Icon>
);
export const PauseIcon = (props) => (
  <Icon {...SOLID} {...props}>
    <rect x="6" y="4.500" width="4" height="15" rx="1" />
    <rect x="14" y="4.500" width="4" height="15" rx="1" />
  </Icon>
);
export const NextIcon = (props) => (
  <Icon {...SOLID} {...props}>
    <path d="M5 5.600v12.800a1 1 0 0 0 1.500.800L16 13v5a1 1 0 0 0 2 0V6a1 1 0 0 0-2 0v5L6.500 4.800A1 1 0 0 0 5 5.600Z" />
  </Icon>
);
export const CloseIcon = (props) => (
  <Icon {...props}>
    <path d="M6 6l12 12M18 6 6 18" />
  </Icon>
);
export const PlusIcon = (props) => (
  <Icon {...props}>
    <path d="M12 5v14M5 12h14" />
  </Icon>
);
export const CheckIcon = (props) => (
  <Icon {...props}>
    <path d="m5 12.500 4.500 4.500L19 7.500" />
  </Icon>
);
export const MoreIcon = (props) => (
  <Icon {...SOLID} {...props}>
    <circle cx="5" cy="12" r="1.800" />
    <circle cx="12" cy="12" r="1.800" />
    <circle cx="19" cy="12" r="1.800" />
  </Icon>
);
export const SearchIcon = (props) => (
  <Icon {...props}>
    <circle cx="11" cy="11" r="6.500" />
    <path d="m16 16 4 4" />
  </Icon>
);
export const MusicIcon = (props) => (
  <Icon {...props}>
    <path d="M9 18V6l10-2v12" />
    <circle cx="6.500" cy="18" r="2.500" />
    <circle cx="16.500" cy="16" r="2.500" />
  </Icon>
);

export function Logo({ className = "h-7 w-7" }) {
  return <img src="/favicon.svg" alt="" className={className} />;
}

export function Spinner({ className = "h-5 w-5" }) {
  return <span aria-hidden="true" className={`block animate-spin rounded-full border-2 border-current/30 border-t-current ${className}`} />;
}
