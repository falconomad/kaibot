// Every screen, read as code (#1411), so a new one is covered the day it is written: whatever is tapped has a role and a
// name for VoiceOver and TalkBack, every field has a name, text may grow, and the two phones differ in one file only.
// Layout, contrast and the size of what is tapped are measured on the drawn screens: tools/shots/shoot.py --a11y.
import { readFileSync, readdirSync, statSync } from "fs";
import { join, relative } from "path";
import * as ts from "typescript";

const root = join(__dirname, "../..");
const walk = (d: string): string[] => readdirSync(d).flatMap((n) => { const p = join(d, n); return statSync(p).isDirectory() ? (n === "__tests__" || n === "testkit" ? [] : walk(p)) : /\.tsx?$/.test(n) ? [p] : []; });
type El = ts.JsxOpeningElement | ts.JsxSelfClosingElement;

/** What is wrong in one file, as "line: problem". */
function problems(name: string, text: string): string[] {
  const f = ts.createSourceFile(name, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX), out: string[] = [];
  const say = (n: ts.Node, what: string) => out.push(`${f.getLineAndCharacterOfPosition(n.getStart()).line + 1}: ${what}`);
  const visit = (n: ts.Node): void => {
    if (ts.isJsxOpeningElement(n) || ts.isJsxSelfClosingElement(n)) check(n);
    if (ts.isPropertyAccessExpression(n) && n.getText() === "Platform.OS" && !name.endsWith("ui/platform.ts")) say(n, "asks which phone this is: put the difference in ui/platform.ts");
    if (ts.isPropertyAssignment(n) && ["fontWeight", "elevation"].includes(n.name.getText()) && !name.endsWith("ui/platform.ts")) say(n, `${n.name.getText()}: ${n.name.getText() === "elevation" ? "cards are drawn with borders" : "a weight is its own font file (T weight=)"}`);
    ts.forEachChild(n, visit);
  };
  const check = (n: El) => {
    const tag = n.tagName.getText(), attrs = n.attributes.properties;
    const has = (k: string) => attrs.some((a) => ts.isJsxAttribute(a) && a.name.getText() === k), spread = attrs.some(ts.isJsxSpreadAttribute);
    const value = (k: string) => attrs.filter(ts.isJsxAttribute).find((a) => a.name.getText() === k)?.initializer?.getText();
    if (/^Touchable|^Switch$/.test(tag)) say(n, `${tag}: use Press or Toggle`);
    if (tag === "TextInput" && !has("accessibilityLabel")) say(n, "a field without a name");
    if (["Pressable", "T", "Text", "View"].includes(tag) && has("onPress") && !has("accessibilityRole") && !spread) say(n, `${tag} is tapped and has no role`);
    if (["Pressable", "Press"].includes(tag) && !has("accessibilityLabel") && !spread && !wordsIn(n)) say(n, `${tag} without words or a name`);
    // the letters standing in for a company's logo are a picture: its size is the tile's, and the name is beside it
    if (value("allowFontScaling") === "{false}" && !name.endsWith("ui/CompanyTile.tsx")) say(n, "text that does not grow with the phone's own size");
  };
  /** The tapped thing has words of its own (a T, a Figure), or its content comes from somewhere else. */
  const wordsIn = (n: El): boolean => {
    if (ts.isJsxSelfClosingElement(n)) return false;
    const seen = (k: ts.Node): boolean => (ts.isJsxOpeningElement(k) || ts.isJsxSelfClosingElement(k) ? /^(T|Text|Figure|Field)$/.test(k.tagName.getText()) : false) || (ts.isJsxExpression(k) && !!k.expression && /children|body|content|inner|inside|words/i.test(k.expression.getText())) || !!ts.forEachChild(k, (x) => seen(x) || undefined);
    return (n.parent as ts.JsxElement).children.some(seen);
  };
  visit(f);
  return out;
}

test("the reader finds each mistake", () => {
  const bad = (s: string) => problems("x.tsx", `const a = ${s};`);
  expect(bad("<Pressable onPress={f}><Icon /></Pressable>")).toEqual(["1: Pressable is tapped and has no role", "1: Pressable without words or a name"]);
  expect(bad("<Press onPress={f}><Icon d=\"x\" /></Press>")).toEqual(["1: Press without words or a name"]);
  expect(bad("<T onPress={f}>go</T>")).toEqual(["1: T is tapped and has no role"]);
  expect(bad("<TextInput value={v} />")).toEqual(["1: a field without a name"]);
  expect(bad("<T allowFontScaling={false}>x</T>")).toHaveLength(1);
  expect(bad("Platform.OS === \"ios\"")).toHaveLength(1);
  expect(bad("({ fontWeight: \"700\", elevation: 3 })")).toHaveLength(2);
  expect(bad("<TouchableOpacity />")).toHaveLength(1);
  expect(bad("<Press onPress={f}><View><T>Save</T></View></Press>")).toEqual([]);
  expect(bad("<Press onPress={f} accessibilityLabel=\"Close\"><Icon d=\"x\" /></Press>")).toEqual([]);
});
test("every screen and part of the app", () => {
  const files = [...walk(join(root, "app")), ...walk(join(root, "src"))];
  expect(files.length).toBeGreaterThan(30);
  expect(files.flatMap((p) => problems(p, readFileSync(p, "utf8")).map((x) => `${relative(root, p)}:${x}`))).toEqual([]);
});
