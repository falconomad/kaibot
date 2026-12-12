// Metro sees this app, packages/shared and the web's pure modules (apps/web/src/lib, brand, data, api/_*.ts) that
// packages/shared re-exports, and nothing else of the repo. A package a file outside this folder imports is looked
// for in this app's node_modules too; the shared modules import no package at run time (decision 29, "What is shared").
const path = require("path");
const { getDefaultConfig } = require("expo/metro-config");

const root = path.resolve(__dirname, "../..");
const config = getDefaultConfig(__dirname);
config.watchFolders = [
  path.join(root, "packages/shared"),
  path.join(root, "apps/web/src/lib"),
  path.join(root, "apps/web/src/brand"),
  path.join(root, "apps/web/src/data"),
  path.join(root, "apps/web/api"),
];
config.resolver.nodeModulesPaths = [path.join(__dirname, "node_modules")];
module.exports = config;
