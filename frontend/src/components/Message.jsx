export const PRIMARY_BUTTON =
  "inline-block rounded-full bg-accent px-5 py-2 text-sm font-semibold text-black transition-colors hover:bg-accent-bright";
const SECONDARY_BUTTON = "inline-block rounded-full bg-white px-5 py-2 text-sm font-semibold text-black transition-colors hover:bg-gray-200";

// A centred box for when there's nothing to list: something to do first, the end of a list, or a problem.
export default function Message({ title, children, action, onAction, primary = false, alert = false }) {
  return (
    <div role={alert ? "alert" : undefined} className="rounded-2xl border border-white/10 bg-white/[0.03] px-6 py-10 text-center">
      <p className="font-semibold">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-md text-sm text-gray-400">{children}</p>}
      {action && (
        <button type="button" onClick={onAction} className={`mt-5 ${primary ? PRIMARY_BUTTON : SECONDARY_BUTTON}`}>
          {action}
        </button>
      )}
    </div>
  );
}
