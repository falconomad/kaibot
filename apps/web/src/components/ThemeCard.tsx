// Settings, "Theme" (#720; lib/theme.ts): System, Dark or Light. A row of the Appearance list.
import { ListRow } from "./Cards";
import { THEME_WORDS } from "../lib/settingsview";
import { RadioGroup } from "./ConfigControls";
import { THEME_CHOICES, setTheme, useThemeChoice } from "../lib/theme";

/** "Theme": a radio group (arrow keys move and choose). System, the default, follows the device as it changes. */
export function ThemeCard() {
  const choice = useThemeChoice();
  return (<>
    <ListRow icon="palette" tone="violet" title={<span id="theme-h">{THEME_WORDS.title}</span>} sub={THEME_WORDS.text} />
    <li className="set-theme"><RadioGroup labelledBy="theme-h" className="seg" value={choice} onChange={setTheme}
      options={THEME_CHOICES.map((c) => ({ value: c, label: THEME_WORDS.label[c] }))} /></li>
  </>);
}
