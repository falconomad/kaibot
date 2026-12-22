// Metro sees this app, packages/shared and the web's modules without DOM (apps/web/src/lib, profiles, brand, data) that
// packages/shared re-exports, and nothing else of the repo. webResolver.js says how their imports resolve.
const path = require("path");
const { getDefaultConfig } = require("expo/metro-config");
const { webTarget, root } = require("./webResolver");

const config = getDefaultConfig(__dirname);
config.watchFolders = [
  path.join(root, "packages/shared"),
  ...["src/lib", "src/profiles", "src/brand", "src/data", "api"].map((d) => path.join(root, "apps/web", d)),
];
config.resolver.nodeModulesPaths = [path.join(__dirname, "node_modules")];
const here = path.join(__dirname, "package.json");
const before = config.resolver.resolveRequest;
config.resolver.resolveRequest = (context, name, platform) => {
  const next = before ?? context.resolveRequest;
  const t = webTarget(context.originModulePath, name);
  if (typeof t === "string") return { type: "sourceFile", filePath: t };
  if (t) return next({ ...context, originModulePath: here }, t.package, platform);
  return next(context, name, platform);
};
module.exports = config;
