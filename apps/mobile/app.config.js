// app.json, with one thing that differs per Mac: the iPhone app's name at Apple. It is unique in the world and belongs to
// whoever registers it first, so scripts/phone.sh makes one for this Mac, once, and hands it over here.
module.exports = ({ config }) => ({ ...config, ios: { ...config.ios, bundleIdentifier: process.env.KAIBO_IOS_ID || config.ios.bundleIdentifier } });
