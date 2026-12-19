/** Shared source for the header, login page and browser favicon. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <img
      className={className}
      src={`${import.meta.env.BASE_URL}favicon.svg`}
      width={40}
      height={40}
      alt=""
      aria-hidden="true"
      draggable={false}
    />
  );
}
