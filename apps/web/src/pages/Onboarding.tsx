// Start a new paper run (decision 31, profiles_v1.md section 3.1, F1 #1911): the four profile cards, left to right on
// desktop and a vertical stack on the phone. kaibo default opens its sheet (every net in words, the pot, Side or Main
// run, start); Guided and Flexible open their page (F2, #1912); Custom opens its set-up (F3, #1913) once that page is in
// this build. With no profiles on the server yet (migration 0103 not applied) the picker is read-only apart from
// kaibo default, which starts as runs did before profiles.
import { Back } from "../components/Back";
import { NAME } from "../brand/brand";
import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Logo } from "../components/Logo";
import { useGlow } from "../lib/glow";
import { BRAND } from "../brand/brand";
import { ErrorState } from "../components/States";
import { isLazyRoute } from "../routes";
import { ProfilePicker } from "../profiles/Picker";
import { DefaultSheet } from "../profiles/DefaultSheet";
import { useProfileStart, type ProfileStart } from "../profiles/useStart";
import { LevelPage } from "../profiles/LevelPage";
import type { ProfileKind } from "../profiles/types";
import "../profiles/profiles.css";

/** The Custom set-up's address (#1913 builds it; until its route is in this build the card says it is coming). */
export const CUSTOM_PATH = "/profiles/custom";
const SOON = `Arrives with the next ${NAME} release.`;

/** The pages that follow a card, by kind; a kind without one is shown but cannot be chosen yet. */
export type KindPage = (s: ProfileStart, back: () => void) => ReactNode;
export const KIND_PAGES: Partial<Record<ProfileKind, KindPage>> = {
  guided: (s, back) => <LevelPage kind="guided" s={s} back={back} />,
  flexible: (s, back) => <LevelPage kind="flexible" s={s} back={back} />,
};

export function Onboarding() {
  useGlow("start");
  const nav = useNavigate();
  const s = useProfileStart(() => nav("/"));
  const [kind, setKind] = useState<ProfileKind>("default");
  const [sheet, setSheet] = useState(false);
  const [page, setPage] = useState<ProfileKind | null>(null);
  const first = s.runs.data !== undefined && s.runs.data.length === 0;
  const customReady = isLazyRoute(CUSTOM_PATH);

  const unavailable: Partial<Record<ProfileKind, string>> = {};
  if (!s.profilesLive) for (const k of ["guided", "flexible", "custom"] as const) unavailable[k] = SOON;
  else {
    for (const k of ["guided", "flexible"] as const) if (!KIND_PAGES[k]) unavailable[k] = SOON;
    if (!customReady) unavailable.custom = SOON;
  }

  const next = () => {
    if (unavailable[kind]) return;
    if (kind === "default") setSheet(true);
    else if (kind === "custom") nav(CUSTOM_PATH);
    else setPage(kind);
  };
  const kindPage = page ? KIND_PAGES[page] : undefined;

  return (
    <div className="shell">
      <header className="top">
        <div className="brand-lockup"><Link to="/" className="brand" aria-label={`${BRAND} home`}><Logo animate idle /></Link><span className="pill">PAPER</span></div>
      </header>
      <main className="pf-main">
        {s.runs.isPending || s.caps.isPending ? <PickerSkeleton />
          : s.runs.isError ? <ErrorState what="Your runs" error={s.runs.error} retry={() => { void s.runs.refetch(); }} />
          : s.caps.isError ? <ErrorState what="The profiles" error={s.caps.error} retry={() => { void s.caps.refetch(); }} />
          : kindPage ? kindPage(s, () => setPage(null))
          : <>
            {first ? <h1 id="pf-h" className="pf-h1">Start your first paper run</h1>
              : <Back onClick={() => nav(-1)} label="Cancel" name="Cancel"><h1 id="pf-h" className="pf-h1">How much do you want to choose?</h1></Back>}
            <p className="pf-lead">{first ? "How much do you want to choose? " : ""}All four trade paper money only. You can add another profile later and run it side by side.</p>
            {!s.profilesLive && <p className="pf-cap" role="note">Guided, Flexible and Custom arrive with the next {NAME} release. {NAME} default can start now.</p>}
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
