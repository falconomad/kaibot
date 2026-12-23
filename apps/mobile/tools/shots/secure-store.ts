// DEV ONLY (metro.config.js here): a browser has no keychain, so the made-up session of the screenshots lives in
// localStorage. Never bundled for a phone; there expo-secure-store is the real one.
export const AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY = 0;
export type SecureStoreOptions = Record<string, unknown>;
export const getItemAsync = async (k: string) => localStorage.getItem(`ss.${k}`);
export const setItemAsync = async (k: string, v: string) => { localStorage.setItem(`ss.${k}`, v); };
export const deleteItemAsync = async (k: string) => { localStorage.removeItem(`ss.${k}`); };
export const isAvailableAsync = async () => true;
