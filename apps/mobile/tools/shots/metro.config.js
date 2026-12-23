// DEV ONLY. The app drawn in a browser with react-native-web, so that a screen can be photographed beside the live web
// app (shoot.py, README.md here). Used only through EXPO_OVERRIDE_METRO_CONFIG: the app's own metro.config.js never
// reads this file, and nothing here is in what a phone loads (check_bundle.py proves it in CI).
const path = require("path");
const config = require("../../metro.config.js");

const SHIMS = { "expo-secure-store": path.join(__dirname, "secure-store.ts") };
const app = config.resolver.resolveRequest;
config.resolver.resolveRequest = (context, name, platform) =>
  platform === "web" && SHIMS[name] ? { type: "sourceFile", filePath: SHIMS[name] }
    : app ? app(context, name, platform) : context.resolveRequest(context, name, platform);
module.exports = config;
