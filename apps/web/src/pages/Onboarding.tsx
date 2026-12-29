// Start a new paper run (decision 31, profiles_v1.md section 3.1, F1 #1911): the four profile cards, left to right on
// desktop and a vertical stack on the phone. kaibo default opens its sheet (every net in words, the pot, Side or Main
// run, start); Guided and Flexible open their page (F2, #1912); Custom opens its set-up (F3, #1913) once that page is in
// this build. With no profiles on the server yet (migration 0103 not applied) the picker is read-only apart from
// kaibo default, which starts as runs did before profiles.
import { Back } from "../components/Back";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Logo } from "../components/Logo";
import { useGlow } from "../lib/glow";
import { BRAND } from "../brand/brand";
import { ErrorState } from "../components/States";
import { isLazyRoute } from "../routes";
import { PICKER_WORDS } from "../profiles/cards";
import { ProfilePicker } from "../profiles/Picker";
import { DefaultSheet } from "../profiles/DefaultSheet";
import { useFirstRun } from "../profiles/useFirstRun";
import { useProfileStart, type ProfileStart } from "../profiles/useStart";
import { LevelPage } from "../profiles/LevelPage";
import type { ProfileKind } from "../profiles/types";
import "../profiles/profiles.css";

/** The Custom set-up's address (#1913 builds it; until its route is in this build the card says it is coming). */
export const CUSTOM_PATH = "/profiles/custom";
const SOON = PICKER_WORDS.soon;

/** The pages that follow a card, by kind; a kind without one is shown but cannot be chosen yet. */
export type KindPage = (s: ProfileStart, back: () => void) => ReactNode;
export const KIND_PAGES: Partial<Record<ProfileKind, KindPage>> = {
  guided: (s, back) => <LevelPage kind="guided" s={s} back={back} />,
  flexible: (s, back) => <LevelPage kind="flexible" s={s} back={back} />,
};

export function Onboarding() {
  useGlow("start");
  const nav = useNavigate();
  const s = useProfileStart(() => nav("/")), started = useFirstRun(s, () => nav("/", { replace: true }));
  const [kind, setKind] = useState<ProfileKind>("default");
  const [sheet, setSheet] = useState(false);
  // the page of a kind is in the address, so the browser's Back leaves it for the cards, not the whole start
  const here = useLocation(), kindOf = useSearchParams()[0].get("kind"), asked = kindOf === "guided" || kindOf === "flexible" ? kindOf : null, fromCards = (here.state as { cards?: boolean } | null)?.cards === true;
  const first = s.runs.data !== undefined && s.runs.data.length === 0;
  const customReady = isLazyRoute(CUSTOM_PATH);

  const unavailable: Partial<Record<ProfileKind, string>> = {};
  if (!s.profilesLive) for (const k of ["guided", "flexible", "custom"] as const) unavailable[k] = SOON;
  else {
    for (const k of ["guided", "flexible"] as const) if (!KIND_PAGES[k]) unavailable[k] = SOON;
    if (!customReady) unavailable.custom = SOON;
  }

  // two clicks in one moment (before the next page is drawn) are one step; any page that came sets it free
  const left = useRef(false);
  useEffect(() => { left.current = false; }, [here.key]);
  const next = () => {
    if (unavailable[kind] || left.current) return;
    if (kind === "default") { setSheet(true); return; }
    left.current = true;
    if (kind === "custom") nav(CUSTOM_PATH);
    else nav(`?kind=${kind}`, { state: { cards: true } });
  };
  const kindPage = asked && !started.queued && !unavailable[asked] ? KIND_PAGES[asked] : undefined, open = kindPage ? asked : null;
  // a screen reader hears the title of the page that came
  const main = useRef<HTMLElement>(null), was = useRef(open);
  useEffect(() => {
    if (was.current === open) return;
    was.current = open;
    window.scrollTo?.(0, 0);
    const h = main.current?.querySelector("h1");
    if (h) { h.tabIndex = -1; h.focus({ preventScroll: true }); }
  }, [open]);

  return (
    <div className="shell">
      <header className="top">
        <div className="brand-lockup"><Link to="/" className="brand" aria-label={`${BRAND} home`}><Logo animate idle /></Link><span className="pill">PAPER</span></div>
      </header>
      <main className="pf-main" ref={main}>
        {s.runs.isPending || started.unread || (s.caps.isPending && !started.queued) ? <PickerSkeleton />
          : started.queued ? <section className="card pf-queued" role="status">
            <h1 className="pf-h1">{started.queued.title}</h1><p>{started.queued.sent}</p><p>{started.queued.text}</p><p className="pf-cap">{started.queued.then}</p></section>
          : s.runs.isError ? <ErrorState what="Your runs" error={s.runs.error} retry={() => { void s.runs.refetch(); }} />
          : s.caps.isError ? <ErrorState what="The profiles" error={s.caps.error} retry={() => { void s.caps.refetch(); }} />
          : kindPage ? kindPage(s, () => (fromCards ? nav(-1) : nav("/start", { replace: true })))
          : <>
            {first ? <h1 id="pf-h" className="pf-h1">{PICKER_WORDS.first}</h1>
              : <Back onClick={() => nav(-1)} label="Cancel" name="Cancel"><h1 id="pf-h" className="pf-h1">{PICKER_WORDS.more}</h1></Back>}
            <p className="pf-lead">{first ? `${PICKER_WORDS.more} ` : ""}{PICKER_WORDS.lead}</p>
            {started.note && <p role="status">{started.note}</p>}
            {!s.profilesLive && <p className="pf-cap" role="note">{PICKER_WORDS.notLive}</p>}
            <ProfilePicker selected={kind} onSelect={setKind} unavailable={unavailable} labelledBy="pf-h" />
            <div className="pf-next">
              <button type="button" className="primary" onClick={next} disabled={!!unavailable[kind]}>{kind === "custom" ? "Next: set it up" : "Next"}</button>
            </div>
            <DefaultSheet open={sheet} onClose={() => setSheet(false)} s={s} />
          </>}
      </main>
    </div>
  );
}

/** Page-shaped loading (motion_loading_v5.md section 2): four card shapes. */
function PickerSkeleton() {
  return (
    <div role="status" aria-label="Loading the profiles" className="pf-skel">
      <span className="sk pf-sk-h" />
      <div className="pf-cards">{[0, 1, 2, 3].map((i) => <span key={i} className="sk pf-sk-card" />)}</div>
    </div>
  );
}
