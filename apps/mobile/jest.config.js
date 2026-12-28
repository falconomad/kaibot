// The checks run once per phone: `ios` and `android` (jest-expo's own presets pick *.ios.tsx / *.android.tsx and Platform.OS).
const shared = {
  setupFilesAfterEnv: ["<rootDir>/jest.setup.ts"],
  moduleNameMapper: {
    // webResolver.js, as Jest's rules
    "^virtual:kb-logo-meta$": "<rootDir>/src/logometa.ts",
    "^virtual:kb-logo-tiles$": "<rootDir>/src/logotiles.ts",
    "^(\\.{1,2}/)+(lib/)?api$": "<rootDir>/src/webapi.ts",
    "^\\.{1,2}/(lib/)?visible$": "<rootDir>/src/visible.ts",
    "^react$": "<rootDir>/node_modules/react",
    "^react/(.*)$": "<rootDir>/node_modules/react/$1",
    "^@tanstack/react-query$": "<rootDir>/node_modules/@tanstack/react-query",
    "^@/(.*)$": "<rootDir>/src/$1",
    "^@kaibot/shared/(.*)$": "<rootDir>/../../packages/shared/src/$1",
  },
  // the web's modules live outside this folder: their imports resolve from here
  moduleDirectories: ["node_modules", "<rootDir>/node_modules"],
  transformIgnorePatterns: [
    "node_modules/(?!((jest-)?react-native|@react-native(-community)?)|expo(nent)?|@expo(nent)?/.*|@expo-google-fonts/.*|react-navigation|standard-navigation|@react-navigation/.*|@sentry/react-native|native-base|react-native-svg|@supabase/.*|test-renderer|react-reconciler)",
  ],
  testPathIgnorePatterns: ["/node_modules/"],
};
module.exports = { projects: [{ ...shared, preset: "jest-expo/ios" }, { ...shared, preset: "jest-expo/android" }] };
