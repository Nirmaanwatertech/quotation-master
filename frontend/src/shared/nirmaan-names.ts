// GENERATED from packages/shared by `npm run shared`. Do not edit here: edit packages/shared.
/**
 * How names and other short text are written in the whole Nirmaan software: the first letter of every word is a
 * capital and the rest are small, however they were typed ("HARSH MOHITE" and "harsh mohite" are both "Harsh Mohite").
 * Longer notes start with a capital instead, like a sentence.
 */

const TITLES = new Set(['mr', 'mrs', 'ms', 'dr', 'jr', 'sr', 'smt', 'shri', 'pvt', 'ltd', 'st']);
// Short forms used in company, site and plant names; these always stay in capitals.
const SHORT_FORMS = new Set(('AMC RO STP ETP WTP CETP UF NF DM MB MBR MBBR SBR ZLD MEE ATFD CIP HVAC UV PLC KLD MLD LPH LPD TPH TPD TDS MIDC GIDC SIDC RIICO SEZ EPC LLP '
  + 'LLC USA UK UAE II III IV VI VII VIII IX XI XII ABB ACG BASF IOCL ONGC BHEL SAIL NTPC HPCL BPCL ITC LIC IIT AIIMS ISRO DRDO IPCA JSW MRF TCS UPL USV').split(' '));

// Ordinary words too, so only taken as a short form when typed in capitals
const ALSO_WORDS = new Set(['SAIL']);
// Short everyday words, never a short form: "GOA" is Goa
const EVERYDAY = new Set('goa diu new old the and for of to in on at by is all one two six ten oil gas air bus car van box bag set kit cap key tap lab day pin sea bay east west'.split(' '));
// Units after a number stay as typed: "90 mm", "25 m³/hr"
const UNITS = new Set('mm cm m km kg g gm mg l ltr ltrs litre litres ml hr hrs day nos pcs inch ft kw hp bar psi micron microns ppm ppb v w amp x'.split(' '));

const spaces = (value: unknown) => (typeof value === 'string' ? value.trim().replace(/\s+/g, ' ') : '');
const vowelless = (word: string) => !/[aeiouy]/i.test(word);
/** "o'brien" is O'Brien but "men's" is Men's. */
const initCap = (word: string) => {
  const lower = word.toLowerCase();
  return lower.replace(/^(['’]*)(\p{L})(['’]?)(\p{L}?)/u, (_, quote: string, first: string, mark: string, next: string) => quote + first.toUpperCase() + mark + (mark ? next.toUpperCase() : next));
};
const eachWord = (value: string, change: (word: string, before: string) => string) => value.replace(/[\p{L}\p{M}\p{N}'’]+/gu, (word, at: number) => change(word, value.slice(0, at)));
const isUnit = (word: string, before: string) => UNITS.has(word.toLowerCase()) && /[\p{N}/]\s*$/u.test(before) && /\p{N}[^\s]*\s*\S*$/u.test(before);
const shortForm = (word: string) => { const upper = word.toUpperCase(); return SHORT_FORMS.has(upper) && (word === upper || !ALSO_WORDS.has(upper)) ? upper : ''; };

/** InitCap while typing: correct mixed case/Caps Lock, retaining spacing, addresses and technical terms. */
export function initCapText(value: string): string {
  return value.replace(/(?:https?:\/\/|www\.)\S+|[\p{L}\p{N}._%+-]+@[\p{L}\p{N}.-]+|[\p{L}\p{M}\p{N}'’]+/giu, (word: string, at: number) => {
    if (word.includes('@') || /^(https?:\/\/|www\.)/i.test(word)) return word;
    if (TITLES.has(word.toLowerCase())) return initCap(word);
    if (/\p{N}/u.test(word) || isUnit(word, value.slice(0, at))) return word;
    if (shortForm(word)) return shortForm(word);
    if (word.toLowerCase() === 'ph') return 'pH';
    if (word.length > 1 && word === word.toUpperCase() && vowelless(word)) return word;
    return initCap(word);
  });
}

/** A person's name: "HARSH mohite" is "Harsh Mohite", "DR. A.K. SHARMA" is "Dr. A.K. Sharma", "RK Sharma" keeps its initials. */
export function personName(value: unknown): string {
  return eachWord(spaces(value), (word) => {
    if (TITLES.has(word.toLowerCase())) return initCap(word);
    const capitals = word === word.toUpperCase(), small = word === word.toLowerCase();
    if (capitals && word.length <= 3 && vowelless(word)) return word; // initials, e.g. RK or KVS
    // Written with its own capitals (McDonald, DeSouza): only the first letter is made sure of
    const capsLock = /^\p{Ll}\p{Lu}+$/u.test(word); // hARSH
    return capitals || small || capsLock ? initCap(word) : word.charAt(0).toUpperCase() + word.slice(1);
  });
}

/**
 * A company, site or plant name, and any other short text: "MARICO LIMITED" is "Marico Limited". Short forms stay in capitals: the known ones
 * (RO, STP, MIDC), ones without a vowel (NGPL), and up to 3 letters when the rest is not all in capitals ("ACG Pharma").
 */
export function companyName(value: unknown): string {
  const name = spaces(value);
  const shouted = name.includes(' ') && name === name.toUpperCase();
  return eachWord(name, (word, before) => {
    if (TITLES.has(word.toLowerCase())) return initCap(word);
    if (/\p{N}/u.test(word) || isUnit(word, before)) return word; // 250KLD, 3M, 90 mm
    if (shortForm(word)) return shortForm(word);
    if (word.toLowerCase() === 'ph') return 'pH';
    if (word.length > 1 && word === word.toUpperCase()) return vowelless(word) || (!shouted && word.length <= 3 && !EVERYDAY.has(word.toLowerCase())) ? word : initCap(word);
    return word.charAt(0).toUpperCase() + word.slice(1);
  });
}

/** Remarks and notes: "VISIT DONE. RO PLANT OK" is "Visit done. RO plant ok", "visit done" is "Visit done". */
export function sentence(value: unknown): string {
  const text = typeof value === 'string' ? value : '';
  const words = text.match(/\p{L}{2,}/gu) || [];
  // Written in capitals throughout, not just a short form or two
  const shouted = text === text.toUpperCase() && words.some((word) => word.length > 4 && !SHORT_FORMS.has(word));
  const calm = shouted ? eachWord(text, (word) => (/\p{N}/u.test(word) || SHORT_FORMS.has(word) || (word.length <= 4 && vowelless(word)) ? word : word.toLowerCase())) : text;
  const start = /^([^\p{L}\p{N}]*)(\p{Ll})(?!\p{Lu})/u;
  const upper = (_: string, before: string, letter: string) => before + letter.toUpperCase();
  return (shouted ? calm.replace(/([.!?]\s+|\n\s*)(\p{Ll})/gu, upper) : calm).replace(start, upper);
}

// Boxes whose text must stay exactly as typed: sign-in, search, addresses on the internet, codes, numbers and units.
const KEEP = /\b(password|search|filter|e-?mails?|url|link|website|codes?|gst|gstin|pan|ids?|nos?|numbers?|ref|reference|utr|cheque|units?|confirm|username|login|batch|serial|prefix|result)\b/i;
export const keepsTyping = (label: string, placeholder = '') => KEEP.test(label) || /@|:\/\/|\b(search|filter|password|gstin?)\b/i.test(placeholder);
