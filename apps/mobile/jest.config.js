module.exports = {
  preset: "jest-expo",
  setupFilesAfterEnv: ["<rootDir>/jest.setup.ts"],
  moduleNameMapper: {
    "^@/(.*)$": "<rootDir>/src/$1",
    "^@kaibot/shared/(.*)$": "<rootDir>/../../packages/shared/src/$1",
  },
  // the web's modules live outside this folder: their imports resolve from here
  moduleDirectories: ["node_modules", "<rootDir>/node_modules"],
  transformIgnorePatterns: [
    "node_modules/(?!((jest-)?react-native|@react-native(-community)?)|expo(nent)?|@expo(nent)?/.*|@expo-google-fonts/.*|react-navigation|@react-navigation/.*|@sentry/react-native|native-base|react-native-svg|@supabase/.*)",
  ],
  testPathIgnorePatterns: ["/node_modules/"],
};
