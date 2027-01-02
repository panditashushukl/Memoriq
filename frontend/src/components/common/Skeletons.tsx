export function PageSkeleton() {
  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 p-4 sm:p-6 lg:p-8" aria-busy="true">
      <div className="h-8 w-52 animate-pulse rounded-lg bg-[var(--bg-muted)]" />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="surface-card h-28 animate-pulse p-5" />
        ))}
      </div>
      <div className="surface-card h-72 animate-pulse p-6" />
    </div>
  );
}

export function CardSkeleton() {
  return (
    <div className="surface-card mx-auto w-full max-w-3xl space-y-5 p-6 sm:p-8" aria-busy="true">
      <div className="h-5 w-36 animate-pulse rounded-md bg-[var(--bg-muted)]" />
      <div className="h-16 w-full animate-pulse rounded-xl bg-[var(--bg-muted)]" />
      <div className="grid gap-3 sm:grid-cols-2">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="h-14 animate-pulse rounded-xl bg-[var(--bg-muted)]" />
        ))}
      </div>
    </div>
  );
}
