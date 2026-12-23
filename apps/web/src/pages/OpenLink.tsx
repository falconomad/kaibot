// /open: the page behind a sign-in e-mail's button (lib/openlink.ts). A computer never sees it: it goes on to the
// website at once. A phone is asked to open the kaibo app, with the website one tap away.
import { useEffect, useRef, useState } from "react";
import { NAME } from "../brand/brand";
import { Logo } from "../components/Logo";
import { Skeleton } from "../components/Skeleton";
import { supa } from "../lib/api";
import { useGlow } from "../lib/glow";
import { type OpenLink as Link, appAddress, opensByItself, phoneOf, readLink, staysOnWeb, webAddress } from "../lib/openlink";

/** What moves the browser; replaced in tests. */
export const browser = { go: (to: string) => window.location.replace(to) };

/** Goes on to the website. A `token_hash` signs in here first; a browser that is signed in already leaves it unused. */
async function toWebsite(l: Link) {
  if (!l.tokenHash) return browser.go(webAddress(l));
  const { data } = await supa.auth.getSession();
  if (data.session) return browser.go("/");
  const { error } = await supa.auth.verifyOtp({ token_hash: l.tokenHash, type: "email" });
  browser.go(error ? "/?error=link" : "/?from=signin");
}

export function OpenLink() {
  useGlow("signin");
  const [link] = useState(() => readLink(window.location.search, window.location.hash));
  const [phone] = useState(() => (staysOnWeb(window.location.search) ? null : phoneOf(navigator)));
  const [leaving, setLeaving] = useState(!phone);
  const began = useRef(false);
  const auto = opensByItself(link, phone);
  const leave = () => { setLeaving(true); void toWebsite(link).catch(() => browser.go("/?error=link")); };
  useEffect(() => {
    if (began.current) return;
    began.current = true;
    if (!phone) leave();
    else if (auto) browser.go(appAddress(link, phone, window.location.origin));
  });
  if (!phone || leaving) return <Skeleton variant="center" />;
  return (
    <div className="center" role="main">
      <div className="card">
        <div className="brand-row"><Logo large /><span className="pill">PAPER</span></div>
        <h1 style={{ margin: 0, fontSize: "var(--t-lg)" }}>Open {NAME}</h1>
        <p className="muted" style={{ margin: 0 }}>{auto ? `The ${NAME} app should open now. If it doesn't, tap the button.` : `Is the ${NAME} app on this phone? Tap the button to go on there.`}</p>
        <a className="btn primary" style={{ textAlign: "center", textDecoration: "none" }} href={appAddress(link, phone, window.location.origin)}>Open the {NAME} app</a>
        <button type="button" onClick={leave}>Use the website instead</button>
        {link.app && link.code && <p className="muted" style={{ margin: 0, fontSize: "var(--t-cap)" }}>This email was asked for in the app, so its link signs in there. The website will ask you for a new one.</p>}
      </div>
    </div>
  );
}
