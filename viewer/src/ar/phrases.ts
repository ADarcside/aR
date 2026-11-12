/**
 * Namma Space AR: every line of text the AR page shows (and later speaks), in English and Hindi.
 * One table per language with the same keys, so the TypeScript compiler catches a missing line.
 * English is the default; the choice is remembered on this phone.
 */

export type Lang = 'en' | 'hi';

const en = {
  checking: 'Checking this phone…',
  unsupportedTitle: 'AR needs Chrome on an Android phone',
  unsupportedInsecure: 'This page is not on a secure address (https or localhost), so the browser blocks AR.',
  unsupportedNoWebxr: 'This browser has no web AR (WebXR). Open the link in Chrome on an Android phone.',
  unsupportedNoAr:
    'This phone or browser cannot start AR. Check that "Google Play Services for AR" is installed and up to date, then reload.',
  backToRoom: 'Back to the 3D room',
  readyTitleTo: 'AR guide to {place}',
  readyTitleNone: 'AR guide',
  readyNoPlace: 'No place picked yet. This test only finds the floor.',
  placeNotFound: 'The place in the link was not found in this room.',
  sceneLoaded: '{scene} · {n} places',
  sceneMissing: 'Room data could not be loaded, so places are not shown. The floor test still works.',
  startAr: 'Start AR',
  starting: 'Starting the camera…',
  safety: 'Watch where you walk. The camera image stays on this phone and nothing is recorded.',
  startFailed: 'AR could not start: {reason}',
  cameraDenied: 'Camera permission was refused. Allow the camera for this site in Chrome, then try again.',
  arClosed: 'AR closed. Tap Start AR to try again.',
  findFloor: 'Move the phone slowly and point it at the floor',
  floorFound: 'Floor found. The ring should stay stuck to the floor as you move.',
  phase1Note: 'Two-tap alignment comes in the next update.',
  heightAbove: 'Phone is {m} m above the ring',
  exit: 'Exit',
  langSwitch: 'हिंदी',
};

export type PhraseKey = keyof typeof en;

const hi: Record<PhraseKey, string> = {
  checking: 'फ़ोन की जाँच हो रही है…',
  unsupportedTitle: 'AR के लिए Android फ़ोन पर Chrome चाहिए',
  unsupportedInsecure: 'यह पेज सुरक्षित पते (https या localhost) पर नहीं है, इसलिए ब्राउज़र AR रोक देता है।',
  unsupportedNoWebxr: 'इस ब्राउज़र में वेब AR (WebXR) नहीं है। लिंक को Android फ़ोन पर Chrome में खोलें।',
  unsupportedNoAr:
    'यह फ़ोन या ब्राउज़र AR शुरू नहीं कर पा रहा। देखें कि "Google Play Services for AR" इंस्टॉल और अपडेट है, फिर पेज रीलोड करें।',
  backToRoom: '3D कमरे पर वापस जाएँ',
  readyTitleTo: '{place} तक AR गाइड',
  readyTitleNone: 'AR गाइड',
  readyNoPlace: 'अभी कोई जगह नहीं चुनी गई। यह टेस्ट सिर्फ़ ज़मीन ढूँढता है।',
  placeNotFound: 'लिंक वाली जगह इस कमरे में नहीं मिली।',
  sceneLoaded: '{scene} · {n} जगहें',
  sceneMissing: 'कमरे का डेटा लोड नहीं हुआ, इसलिए जगहें नहीं दिखेंगी। ज़मीन वाला टेस्ट फिर भी चलेगा।',
  startAr: 'AR शुरू करें',
  starting: 'कैमरा शुरू हो रहा है…',
  safety: 'चलते समय आसपास ध्यान रखें। कैमरे की तस्वीर इसी फ़ोन पर रहती है, कुछ भी रिकॉर्ड नहीं होता।',
  startFailed: 'AR शुरू नहीं हो पाया: {reason}',
  cameraDenied: 'कैमरे की अनुमति नहीं मिली। Chrome में इस साइट के लिए कैमरा चालू करें, फिर दोबारा कोशिश करें।',
  arClosed: 'AR बंद हो गया। दोबारा कोशिश के लिए "AR शुरू करें" दबाएँ।',
  findFloor: 'फ़ोन को धीरे-धीरे घुमाएँ और ज़मीन की ओर रखें',
  floorFound: 'ज़मीन मिल गई। फ़ोन हिलाने पर रिंग ज़मीन पर टिकी रहनी चाहिए।',
  phase1Note: 'दो-टैप अलाइनमेंट अगले अपडेट में आएगा।',
  heightAbove: 'फ़ोन रिंग से {m} मी ऊपर है',
  exit: 'बाहर निकलें',
  langSwitch: 'English',
};

export const PHRASES: Readonly<Record<Lang, Readonly<Record<PhraseKey, string>>>> = { en, hi };

/** The line `key` in `lang`, with {name} placeholders filled from `vars`. */
export function phrase(lang: Lang, key: PhraseKey, vars: Record<string, string | number> = {}): string {
  return PHRASES[lang][key].replace(/\{(\w+)\}/g, (m, name: string) => (name in vars ? String(vars[name]) : m));
}

const LANG_KEY = 'namma.ar.lang';

/** The language saved on this phone, English when none (or storage is blocked). */
export function loadLang(): Lang {
  try {
    return localStorage.getItem(LANG_KEY) === 'hi' ? 'hi' : 'en';
  } catch {
    return 'en';
  }
}

export function saveLang(lang: Lang): void {
  try {
    localStorage.setItem(LANG_KEY, lang);
  } catch {
    // Private mode or blocked storage: the choice lasts until the page closes
  }
}
