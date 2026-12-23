// Re-export of apps/web/src/lib/signinwords.ts (decision 29: shared in place).
export * from "../../../apps/web/src/lib/signinwords";

// The phone app's own: the web never says these.
/** The phone app: a tap on the e-mail's button opens it (lib/openlink.ts); the code stays the way in from another device. */
export const PHONE_NOTE = "On this phone, tap Sign in in the email and this app opens. Or type the code here.";
export const BAD_LINK = "That link didn't work. A link works once, for an hour, and only the newest one does. Type the code from the newest email, or ask for a new email.";
