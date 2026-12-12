export function SkeletonCard({ height = "h-32" }: { height?: string }) {
  return (
    <div className={`glass-card rounded-xl p-5 animate-pulse ${height}`}>
      <div className="h-3 w-28 rounded bg-[rgba(150,190,210,0.16)] mb-4" />
      <div className="h-7 w-20 rounded bg-[rgba(150,190,210,0.2)] mb-3" />
      <div className="h-2.5 w-36 rounded bg-[rgba(150,190,210,0.12)]" />
    </div>
  );
}
