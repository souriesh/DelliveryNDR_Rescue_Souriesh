const TINTS = [
  "bg-[#cce0ff] text-[#09326c]",
  "bg-[#dfd8fd] text-[#352c63]",
  "bg-[#c6edfb] text-[#164555]",
  "bg-[#fedec8] text-[#702e00]",
  "bg-[#baf3db] text-[#164b35]",
  "bg-[#f8e6a0] text-[#533f04]",
];
const SIZES = { sm: "size-7 text-xs", md: "size-10 text-sm" };

/** Initials in a circle. */
export function Avatar({ name, size = "md" }: { name: string; size?: keyof typeof SIZES }) {
  const letters = name
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => [...word][0].toUpperCase());
  const tint = TINTS[[...name].reduce((sum, char) => sum + char.codePointAt(0)!, 0) % TINTS.length];
  return (
    <span
      aria-hidden="true"
      className={`flex shrink-0 items-center justify-center rounded-full font-semibold ${SIZES[size]} ${tint}`}
    >
      {letters.length > 1 ? letters[0] + letters.at(-1) : (letters[0] ?? "?")}
    </span>
  );
}
