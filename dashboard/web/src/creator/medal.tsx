import styles from "./medal.module.css";
import { useId } from "react";
import { Crown, Gem, Sprout, Star, Zap } from "lucide-react";

// Each enamel crest has a different cut and its own central insignia.
const cuts = {
  1: { Icon: Sprout, frame: "M50 6 85 20V46Q85 72 50 90Q15 72 15 46V20Z" },
  2: { Icon: Zap, frame: "M50 5 87 26V67L50 90 13 67V26Z" },
  3: { Icon: Star, frame: "M50 4 68 14 87 20 89 45 83 68 50 92 17 68 11 45 13 20 32 14Z" },
  4: { Icon: Crown, frame: "M50 4 67 17 89 13 85 54 76 73 50 91 24 73 15 54 11 13 33 17Z" },
  5: { Icon: Gem, frame: "M50 2 76 12 92 35 83 67 50 94 17 67 8 35 24 12Z" },
};

export function Medal({ tier, size }: { tier: keyof typeof cuts; size: number }) {
  const id = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const { Icon, frame } = cuts[tier];
  const metal = `url(#metal${id})`, enamel = `url(#enamel${id})`;
  return (
    <svg className={styles.medal} width={size} height={size} data-tier={tier} viewBox="0 0 100 100" aria-hidden="true">
      <defs>
        <linearGradient id={`metal${id}`} x2=".55" y2="1">
          <stop stopColor="var(--surface)" />
          <stop offset=".26" stopColor="var(--glint)" />
          <stop offset=".49" stopColor="var(--ink)" />
          <stop offset=".72" stopColor="var(--glint)" />
          <stop offset="1" stopColor="var(--ink)" />
        </linearGradient>
        <linearGradient id={`enamel${id}`} x2=".38" y2="1">
          <stop stopColor="var(--glint)" />
          <stop offset=".52" stopColor="var(--jewel)" />
          <stop offset="1" stopColor="var(--ink)" />
        </linearGradient>
      </defs>
      <path d="M29 59 16 91 32 86 40 98 50 72 60 98 68 86 84 91 71 59Z" fill={enamel} />
      <path d={frame} transform="translate(0 2)" fill="var(--ink)" />
      <path d={frame} fill={metal} stroke="var(--glint)" strokeWidth="2" />
      <path d={frame} transform="translate(7 6.5) scale(.86)" fill={enamel} stroke="var(--surface)" strokeWidth="1.7" />
      <path d="M22 35 50 15 78 35 50 28Z" fill="var(--surface)" opacity=".28" />
      <path d="M24 51 50 78 76 51 66 68 50 80 34 68Z" fill="var(--glint)" opacity=".65" />
      <Icon x="31" y="27" width="38" height="38" color="var(--surface)" strokeWidth={2.5} />
      {size > 50 && <path d="M78 4 81 14 91 17 81 20 78 30 75 20 65 17 75 14Z" fill="var(--surface)" />}
    </svg>
  );
}
