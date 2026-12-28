'use strict';
// The Android app wrapper (android/) and the "Get the Android app" / "Update available" link in the menu.
(() => {
  const C = window.Capacitor;
  const app = C && C.isNativePlatform && C.isNativePlatform() ? C.Plugins.App : null;
  const newer = (a, b) => a.localeCompare(b, undefined, {numeric: true}) > 0;
  let label = '';

  // The menu's link, or nothing: no APK on the server yet, or the app is already current.
  window.shedAndroidLink = () => label ? el('a', {class: 'plain link', href: '/android/SheepShed.apk'}, label) : null;

  async function check() {
    try {
      const r = await fetch('/android/version.json', {cache: 'no-store'});
      if (!r.ok) return;
      const {version} = await r.json();
      if (!app) label = 'Get the Android app';
      else if (newer(version, (await app.getInfo()).version)) {
        label = 'Update available';
        toast('Update available', 'Update', () => { location.href = '/android/SheepShed.apk'; });
      }
    } catch (e) { /* offline: try again next time */ }
  }

  // Back closes an open sheet (app.js listens for the history change), then leaves the app.
  if (app) app.addListener('backButton', ({canGoBack}) => { if (canGoBack) history.back(); else app.exitApp(); });
  check();
})();
