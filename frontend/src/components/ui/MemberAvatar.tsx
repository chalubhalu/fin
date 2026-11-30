interface MemberAvatarProps {
  displayName: string;
  avatarDataUrl?: string | null | undefined;
  avatarColor?: string | null | undefined;
  size?: 'xs' | 'sm' | 'md' | 'lg';
}

const SIZE_CLS: Record<NonNullable<MemberAvatarProps['size']>, string> = {
  xs: 'h-5 w-5 text-[9px]',
  sm: 'h-7 w-7 text-[11px]',
  md: 'h-9 w-9 text-xs',
  lg: 'h-12 w-12 text-base',
};

function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return 'M';
  if (parts.length === 1) return (parts[0]?.slice(0, 2) ?? 'M').toUpperCase();
  return `${parts[0]?.[0] ?? ''}${parts[parts.length - 1]?.[0] ?? ''}`.toUpperCase();
}

export function MemberAvatar({
  displayName,
  avatarDataUrl,
  avatarColor,
  size = 'sm',
}: MemberAvatarProps) {
  const cls = SIZE_CLS[size];
  const bg = avatarColor || '#4f46e5';

  if (avatarDataUrl && /^data:image\/(png|jpeg|webp);base64,/i.test(avatarDataUrl)) {
    return (
      <img
        src={avatarDataUrl}
        alt={displayName}
        className={`${cls} rounded-full object-cover shrink-0 border`}
        style={{ borderColor: 'var(--border-subtle)' }}
      />
    );
  }

  return (
    <span
      title={displayName}
      aria-label={displayName}
      className={`${cls} rounded-full inline-flex items-center justify-center font-semibold text-white shrink-0 select-none`}
      style={{ backgroundColor: bg }}
    >
      {getInitials(displayName)}
    </span>
  );
}

export function OverlappingAvatars({
  owners,
}: {
  owners: {
    user_id: string;
    display_name: string;
    avatar_data_url?: string | null | undefined;
    avatar_color?: string | null | undefined;
  }[];
}) {
  return (
    <div className="inline-flex items-center -space-x-1.5">
      {owners.slice(0, 3).map((o) => (
        <div key={o.user_id} className="ring-2 ring-[var(--bg-surface)] rounded-full">
          <MemberAvatar
            displayName={o.display_name}
            avatarDataUrl={o.avatar_data_url}
            avatarColor={o.avatar_color}
            size="xs"
          />
        </div>
      ))}
    </div>
  );
}
