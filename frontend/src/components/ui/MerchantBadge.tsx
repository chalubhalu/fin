/**
 * Offline-first curated merchant monogram & brand-color badges.
 * ZERO external network / Brandfetch / CDN icon requests (aligned with strict CSP & SEC-07).
 */

interface MerchantMeta {
  abbr: string;
  bg: string;
  fg: string;
  label: string;
}

const MERCHANT_CATALOG: Array<[RegExp, MerchantMeta]> = [
  [/\bcostco\b/i, { abbr: 'CO', bg: '#005DAA', fg: '#FFFFFF', label: 'Costco' }],
  [/\bwhole\s*foods\b|\bwholefds\b/i, { abbr: 'WF', bg: '#00674B', fg: '#FFFFFF', label: 'Whole Foods' }],
  [/\btrader\s*joe/i, { abbr: 'TJ', bg: '#D2232A', fg: '#FFFFFF', label: "Trader Joe's" }],
  [/\bamazon\b|\bamzn\b/i, { abbr: 'AZ', bg: '#FF9900', fg: '#111827', label: 'Amazon' }],
  [/\btarget\b/i, { abbr: 'TG', bg: '#CC0000', fg: '#FFFFFF', label: 'Target' }],
  [/\bapple\b/i, { abbr: 'AP', bg: '#1D1D1F', fg: '#FFFFFF', label: 'Apple' }],
  [/\bnetflix\b/i, { abbr: 'NF', bg: '#E50914', fg: '#FFFFFF', label: 'Netflix' }],
  [/\bspotify\b/i, { abbr: 'SP', bg: '#1DB954', fg: '#0B0E14', label: 'Spotify' }],
  [/\buber\s*eats\b/i, { abbr: 'UE', bg: '#06C167', fg: '#0B0E14', label: 'Uber Eats' }],
  [/\buber\b/i, { abbr: 'UB', bg: '#0F172A', fg: '#FFFFFF', label: 'Uber' }],
  [/\blyft\b/i, { abbr: 'LY', bg: '#FF00BF', fg: '#FFFFFF', label: 'Lyft' }],
  [/\bstarbucks\b/i, { abbr: 'SB', bg: '#00704A', fg: '#FFFFFF', label: 'Starbucks' }],
  [/\bgoogle\b/i, { abbr: 'GG', bg: '#4285F4', fg: '#FFFFFF', label: 'Google' }],
  [/\bpg&e\b|\bpge\b|\bpacific gas/i, { abbr: 'PG', bg: '#005596', fg: '#FFFFFF', label: 'PG&E' }],
  [/\bchevron\b/i, { abbr: 'CV', bg: '#0066B2', fg: '#FFFFFF', label: 'Chevron' }],
  [/\bshell\b/i, { abbr: 'SH', bg: '#FBCE07', fg: '#111827', label: 'Shell' }],
  [/\bairbnb\b/i, { abbr: 'AB', bg: '#FF5A5F', fg: '#FFFFFF', label: 'Airbnb' }],
  [/\bdoordash\b/i, { abbr: 'DD', bg: '#FF3008', fg: '#FFFFFF', label: 'DoorDash' }],
  [/\bchipotle\b/i, { abbr: 'CM', bg: '#5C2018', fg: '#FFFFFF', label: 'Chipotle' }],
  [/\bsafeway\b/i, { abbr: 'SW', bg: '#E31837', fg: '#FFFFFF', label: 'Safeway' }],
  [/\bwalmart\b/i, { abbr: 'WM', bg: '#0071CE', fg: '#FFFFFF', label: 'Walmart' }],
  [/\bhome\s*depot\b/i, { abbr: 'HD', bg: '#F96302', fg: '#FFFFFF', label: 'Home Depot' }],
  [/\blowe'?s\b/i, { abbr: 'LW', bg: '#004990', fg: '#FFFFFF', label: "Lowe's" }],
  [/\bcvs\b/i, { abbr: 'CV', bg: '#CC0000', fg: '#FFFFFF', label: 'CVS' }],
  [/\bwalgreens\b/i, { abbr: 'WG', bg: '#E31837', fg: '#FFFFFF', label: 'Walgreens' }],
  [/\bverizon\b/i, { abbr: 'VZ', bg: '#CD040B', fg: '#FFFFFF', label: 'Verizon' }],
  [/\bat&t\b|\batt\b/i, { abbr: 'AT', bg: '#00A8E0', fg: '#FFFFFF', label: 'AT&T' }],
  [/\bt-mobile\b|\btmobile\b/i, { abbr: 'TM', bg: '#E20074', fg: '#FFFFFF', label: 'T-Mobile' }],
  [/\bcomcast\b|\bxfinity\b/i, { abbr: 'XF', bg: '#6138F5', fg: '#FFFFFF', label: 'Xfinity' }],
  [/\bunited\s*air/i, { abbr: 'UA', bg: '#002244', fg: '#FFFFFF', label: 'United Airlines' }],
  [/\bdelta\s*air|\bdelta\b/i, { abbr: 'DL', bg: '#003366', fg: '#FFFFFF', label: 'Delta' }],
  [/\bsouthwest\b/i, { abbr: 'WN', bg: '#304CB2', fg: '#FFFFFF', label: 'Southwest' }],
  [/\bsweetgreen\b/i, { abbr: 'SG', bg: '#1D4B37', fg: '#FFFFFF', label: 'Sweetgreen' }],
  [/\bblue\s*bottle\b/i, { abbr: 'BB', bg: '#00A3E0', fg: '#FFFFFF', label: 'Blue Bottle' }],
  [/\bpeet'?s\b/i, { abbr: 'PC', bg: '#603913', fg: '#FFFFFF', label: "Peet's Coffee" }],
  [/\binstacart\b/i, { abbr: 'IC', bg: '#43B02A', fg: '#FFFFFF', label: 'Instacart' }],
  [/\bpayroll\b|\bdirect\s*dep\b/i, { abbr: 'PR', bg: '#059669', fg: '#FFFFFF', label: 'Payroll' }],
  [/\bmortgage\b/i, { abbr: 'MG', bg: '#8C1515', fg: '#FFFFFF', label: 'Mortgage' }],
  [/\bschwab\b/i, { abbr: 'CS', bg: '#00A0DF', fg: '#FFFFFF', label: 'Schwab' }],
];

const FALLBACK_COLORS = [
  '#2563EB',
  '#0D9488',
  '#7C3AED',
  '#D97706',
  '#059669',
  '#4F46E5',
  '#DB2777',
  '#0891B2',
];

function computeFallbackInitials(name: string): string {
  const words = name
    .replace(/[^a-zA-Z0-9\s]/g, ' ')
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (words.length >= 2) {
    return `${words[0]![0] ?? ''}${words[1]![0] ?? ''}`.toUpperCase();
  }
  if (words.length === 1) {
    return words[0]!.slice(0, 2).toUpperCase();
  }
  return 'TX';
}

function deterministicColor(seed: string): string {
  let hash = 2166136261;
  for (let i = 0; i < seed.length; i++) {
    hash ^= seed.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return FALLBACK_COLORS[Math.abs(hash) % FALLBACK_COLORS.length]!;
}

export function resolveMerchantBadgeMeta(merchant: string | null | undefined): MerchantMeta {
  const clean = (merchant ?? '').trim();
  for (const [pattern, meta] of MERCHANT_CATALOG) {
    if (pattern.test(clean)) return meta;
  }
  return {
    abbr: computeFallbackInitials(clean || 'Merchant'),
    bg: deterministicColor(clean || 'Merchant'),
    fg: '#FFFFFF',
    label: clean || 'Merchant',
  };
}

export function MerchantBadge({
  merchant,
  size = 'sm',
}: {
  merchant: string | null | undefined;
  size?: 'xs' | 'sm';
}) {
  const meta = resolveMerchantBadgeMeta(merchant);
  const dim = size === 'xs' ? 'h-5 w-5 text-[9px]' : 'h-6 w-6 text-[10px]';
  return (
    <span
      data-testid="merchant-badge"
      data-merchant-badge-abbr={meta.abbr}
      title={meta.label}
      aria-hidden="true"
      className={`${dim} rounded-md inline-flex items-center justify-center font-bold tracking-tight shrink-0 select-none`}
      style={{ backgroundColor: meta.bg, color: meta.fg }}
    >
      {meta.abbr}
    </span>
  );
}
