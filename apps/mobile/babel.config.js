// Expo's preset. Files outside this folder (packages/shared and the web's pure modules it re-exports) are compiled
// with this config too: a babel.config.js applies to every file Metro or Jest hands it, wherever it lives.
module.exports = function (api) {
  api.cache(true);
  return { presets: ["babel-preset-expo"] };
};
