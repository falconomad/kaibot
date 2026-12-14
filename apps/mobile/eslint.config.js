// Expo's flat config (eslint-config-expo), plus: no console output left in the app.
const { defineConfig } = require("eslint/config");
const expo = require("eslint-config-expo/flat");

module.exports = defineConfig([
  expo,
  { ignores: ["node_modules/*", ".expo/*", "dist/*", "android/*", "ios/*"] },
  { rules: { "no-console": ["error", { allow: ["warn", "error"] }] } },
]);
