import { useEffect, useState } from 'react';
import { CreditCard, Home, Landmark, ShieldCheck, TrendingUp } from 'lucide-react';

/**
 * Local bundled monogram badges for priority & custom institutions.
 * Zero remote bank-logo hotlinking (aligned with strict CSP & SEC-07).
 */
const INSTITUTION_META: Record<string, { abbr: string; bg: string; fg: string; label: string }> = {
  chase: { abbr: 'CH', bg: '#117ACA', fg: '#FFFFFF', label: 'Chase' },
  amex: { abbr: 'AX', bg: '#006FCF', fg: '#FFFFFF', label: 'American Express' },
  schwab: { abbr: 'CS', bg: '#00A0DF', fg: '#FFFFFF', label: 'Charles Schwab' },
  vanguard: { abbr: 'VG', bg: '#96151D', fg: '#FFFFFF', label: 'Vanguard' },
  robinhood_brokerage: { abbr: 'RH', bg: '#00C805', fg: '#0B0E14', label: 'Robinhood' },
  robinhood_banking: { abbr: 'RB', bg: '#00C805', fg: '#0B0E14', label: 'Robinhood Bank' },
  stanford_fcu: { abbr: 'SF', bg: '#8C1515', fg: '#FFFFFF', label: 'Stanford FCU' },
  my529: { abbr: '529', bg: '#0D9488', fg: '#FFFFFF', label: 'my529' },
  healthequity: { abbr: 'HQ', bg: '#7C3AED', fg: '#FFFFFF', label: 'HealthEquity' },
  fidelity: { abbr: 'FD', bg: '#16803C', fg: '#FFFFFF', label: 'Fidelity' },
  bofa: { abbr: 'BA', bg: '#E31837', fg: '#FFFFFF', label: 'Bank of America' },
  wells_fargo: { abbr: 'WF', bg: '#D71E28', fg: '#FFFFFF', label: 'Wells Fargo' },
  citi: { abbr: 'CT', bg: '#003B70', fg: '#FFFFFF', label: 'Citi' },
  capital_one: { abbr: 'C1', bg: '#004977', fg: '#FFFFFF', label: 'Capital One' },
  discover: { abbr: 'DC', bg: '#FF6000', fg: '#FFFFFF', label: 'Discover' },
  sofi: { abbr: 'SF', bg: '#00A3E0', fg: '#FFFFFF', label: 'SoFi' },
  ally: { abbr: 'AL', bg: '#650360', fg: '#FFFFFF', label: 'Ally' },
  bilt: { abbr: 'BT', bg: '#111827', fg: '#FFFFFF', label: 'Bilt' },
  apple_card: { abbr: 'AP', bg: '#1F2937', fg: '#FFFFFF', label: 'Apple Card' },
  morgan_stanley: { abbr: 'MS', bg: '#002B5C', fg: '#FFFFFF', label: 'Morgan Stanley' },
  etrade: { abbr: 'ET', bg: '#6633CC', fg: '#FFFFFF', label: 'E*TRADE' },
  wealthfront: { abbr: 'WF', bg: '#4840BB', fg: '#FFFFFF', label: 'Wealthfront' },
  betterment: { abbr: 'BM', bg: '#1E3A8A', fg: '#FFFFFF', label: 'Betterment' },
  coinbase: { abbr: 'CB', bg: '#0052FF', fg: '#FFFFFF', label: 'Coinbase' },
  marcus: { abbr: 'MC', bg: '#0F172A', fg: '#FFFFFF', label: 'Marcus' },
  us_bank: { abbr: 'US', bg: '#0C2074', fg: '#FFFFFF', label: 'U.S. Bank' },
  pnc: { abbr: 'PN', bg: '#F48024', fg: '#FFFFFF', label: 'PNC' },
  td_bank: { abbr: 'TD', bg: '#34B233', fg: '#FFFFFF', label: 'TD Bank' },
  hsbc: { abbr: 'HS', bg: '#DB0011', fg: '#FFFFFF', label: 'HSBC' },
  paypal: { abbr: 'PP', bg: '#003087', fg: '#FFFFFF', label: 'PayPal' },
  venmo: { abbr: 'VM', bg: '#008CFF', fg: '#FFFFFF', label: 'Venmo' },
};

const KEYWORD_RULES: [RegExp, string][] = [
  [/\bchase\b|\bjpmorgan\b/i, 'chase'],
  [/\bamex\b|\bamerican express\b/i, 'amex'],
  [/\bschwab\b/i, 'schwab'],
  [/\bvanguard\b/i, 'vanguard'],
  [/\brobinhood bank/i, 'robinhood_banking'],
  [/\brobinhood\b/i, 'robinhood_brokerage'],
  [/\bstanford fcu\b|\bstanford federal\b/i, 'stanford_fcu'],
  [/\bmy529\b/i, 'my529'],
  [/\bhealthequity\b/i, 'healthequity'],
  [/\bfidelity\b/i, 'fidelity'],
  [/\bbank of america\b|\bbofa\b/i, 'bofa'],
  [/\bwells fargo\b/i, 'wells_fargo'],
  [/\bcitibank\b|\bciti\b/i, 'citi'],
  [/\bcapital one\b/i, 'capital_one'],
  [/\bdiscover\b/i, 'discover'],
  [/\bsofi\b/i, 'sofi'],
  [/\bally\b/i, 'ally'],
  [/\bbilt\b/i, 'bilt'],
  [/\bapple card\b/i, 'apple_card'],
  [/\bmorgan stanley\b/i, 'morgan_stanley'],
  [/\betrade\b|e\*trade/i, 'etrade'],
  [/\bwealthfront\b/i, 'wealthfront'],
  [/\bbetterment\b/i, 'betterment'],
  [/\bcoinbase\b/i, 'coinbase'],
  [/\bmarcus\b/i, 'marcus'],
  [/\bu\.?s\.? bank\b/i, 'us_bank'],
  [/\bpnc\b/i, 'pnc'],
  [/\btd bank\b/i, 'td_bank'],
  [/\bhsbc\b/i, 'hsbc'],
  [/\bpaypal\b/i, 'paypal'],
  [/\bvenmo\b/i, 'venmo'],
];

const FALLBACK_PALETTE = ['#2563EB', '#0D9488', '#7C3AED', '#D97706', '#059669', '#4F46E5'];

function resolveInstitutionKey(
  institutionId: string | null | undefined,
  customName?: string | null,
  accountName?: string | null,
): string | null {
  if (institutionId && INSTITUTION_META[institutionId]) {
    return institutionId;
  }
  const candidates = [institutionId, customName, accountName]
    .filter((v): v is string => typeof v === 'string' && v.trim().length > 0);

  for (const text of candidates) {
    for (const [re, key] of KEYWORD_RULES) {
      if (re.test(text)) return key;
    }
  }
  return null;
}

function computeInitials(label: string): string {
  const words = label.trim().split(/\s+/).filter(Boolean);
  if (words.length >= 2) {
    return `${words[0]![0] ?? ''}${words[1]![0] ?? ''}`.toUpperCase();
  }
  if (words.length === 1 && words[0]!.length > 0) {
    return words[0]!.slice(0, 2).toUpperCase();
  }
  return 'OT';
}

function deterministicColor(label: string): string {
  let hash = 0;
  for (let i = 0; i < label.length; i += 1) {
    hash = (hash * 31 + label.charCodeAt(i)) >>> 0;
  }
  return FALLBACK_PALETTE[hash % FALLBACK_PALETTE.length] ?? '#2563EB';
}

export function AccountTypeIcon({
  accountClass,
  className = 'h-3.5 w-3.5',
}: {
  accountClass: string | null | undefined;
  className?: string;
}) {
  const cls = (accountClass ?? '').toLowerCase();
  if (cls === 'credit' || cls === 'credit_card') {
    return <CreditCard className={className} aria-hidden="true" />;
  }
  if (cls === 'investment' || cls === 'brokerage') {
    return <TrendingUp className={className} aria-hidden="true" />;
  }
  if (cls === 'retirement') {
    return <ShieldCheck className={className} aria-hidden="true" />;
  }
  if (cls === 'liability' || cls === 'loan' || cls === 'mortgage') {
    return <Home className={className} aria-hidden="true" />;
  }
  return <Landmark className={className} aria-hidden="true" />;
}

export function InstitutionBadge({
  institutionId,
  customName,
  accountName,
  accountClass,
  logoDataUrl,
  size = 'md',
}: {
  institutionId: string | null | undefined;
  customName?: string | null | undefined;
  accountName?: string | null | undefined;
  accountClass?: string | null | undefined;
  logoDataUrl?: string | null | undefined;
  size?: 'xs' | 'sm' | 'md';
}) {
  const resolvedKey = resolveInstitutionKey(institutionId, customName, accountName);
  const displayLabel = (customName || accountName || 'Other Institution').trim();

  const meta = resolvedKey
    ? INSTITUTION_META[resolvedKey]!
    : {
        abbr: computeInitials(displayLabel),
        bg: deterministicColor(displayLabel),
        fg: '#FFFFFF',
        label: displayLabel,
      };

  const dims =
    size === 'xs'
      ? 'h-4 w-4 text-[8px] rounded'
      : size === 'sm'
        ? 'h-7 w-7 text-[10px] rounded-lg'
        : 'h-9 w-9 text-xs rounded-lg';

  const [imgFailed, setImgFailed] = useState(false);

  const isSafeRasterLogo =
    typeof logoDataUrl === 'string' &&
    (logoDataUrl.startsWith('data:image/png;base64,') ||
      logoDataUrl.startsWith('data:image/jpeg;base64,'));

  const bundledLogoFile = resolvedKey
    ? resolvedKey === 'robinhood_brokerage' || resolvedKey === 'robinhood_banking'
      ? 'robinhood.png'
      : `${resolvedKey}.png`
    : null;

  const logoSrc = isSafeRasterLogo
    ? logoDataUrl
    : bundledLogoFile
      ? `/logos/${bundledLogoFile}`
      : null;

  useEffect(() => {
    setImgFailed(false);
  }, [logoSrc]);

  return (
    <span className="relative inline-flex shrink-0">
      {logoSrc && !imgFailed ? (
        <span
          title={meta.label}
          aria-label={meta.label}
          className={`inline-flex shrink-0 items-center justify-center overflow-hidden border bg-white p-0.5 ${dims}`}
          style={{ borderColor: 'var(--border-subtle)' }}
        >
          <img
            key={logoSrc}
            src={logoSrc}
            alt={meta.label}
            className="w-full h-full object-contain rounded"
            onError={() => setImgFailed(true)}
          />
        </span>
      ) : (
        <span
          title={meta.label}
          aria-label={meta.label}
          className={`inline-flex shrink-0 items-center justify-center font-bold tracking-tight ${dims}`}
          style={{ backgroundColor: meta.bg, color: meta.fg }}
        >
          {meta.abbr}
        </span>
      )}
      {accountClass && size !== 'xs' && (
        <span
          className="absolute -bottom-1 -right-1 rounded-full p-0.5 border"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--text-secondary)',
          }}
        >
          <AccountTypeIcon accountClass={accountClass} className="h-2.5 w-2.5" />
        </span>
      )}
    </span>
  );
}
