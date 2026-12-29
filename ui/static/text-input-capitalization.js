// GENERATED from packages/shared by npm run shared.
(() => {
const names = {};
((exports) => {
"use strict";
/**
 * How names and other short text are written in the whole Nirmaan software: the first letter of every word is a
 * capital and the rest are small, however they were typed ("HARSH MOHITE" and "harsh mohite" are both "Harsh Mohite").
 * Longer notes start with a capital instead, like a sentence.
 */
Object.defineProperty(exports, "__esModule", { value: true });
exports.keepsTyping = void 0;
exports.initCapText = initCapText;
exports.personName = personName;
exports.companyName = companyName;
exports.sentence = sentence;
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
const spaces = (value) => (typeof value === 'string' ? value.trim().replace(/\s+/g, ' ') : '');
const vowelless = (word) => !/[aeiouy]/i.test(word);
/** "o'brien" is O'Brien but "men's" is Men's. */
const initCap = (word) => {
    const lower = word.toLowerCase();
    return lower.replace(/^(['’]*)(\p{L})(['’]?)(\p{L}?)/u, (_, quote, first, mark, next) => quote + first.toUpperCase() + mark + (mark ? next.toUpperCase() : next));
};
const eachWord = (value, change) => value.replace(/[\p{L}\p{M}\p{N}'’]+/gu, (word, at) => change(word, value.slice(0, at)));
const isUnit = (word, before) => UNITS.has(word.toLowerCase()) && /[\p{N}/]\s*$/u.test(before) && /\p{N}[^\s]*\s*\S*$/u.test(before);
const shortForm = (word) => { const upper = word.toUpperCase(); return SHORT_FORMS.has(upper) && (word === upper || !ALSO_WORDS.has(upper)) ? upper : ''; };
/** InitCap while typing: correct mixed case/Caps Lock, retaining spacing, addresses and technical terms. */
function initCapText(value) {
    return value.replace(/(?:https?:\/\/|www\.)\S+|[\p{L}\p{N}._%+-]+@[\p{L}\p{N}.-]+|[\p{L}\p{M}\p{N}'’]+/giu, (word, at) => {
        if (word.includes('@') || /^(https?:\/\/|www\.)/i.test(word))
            return word;
        if (TITLES.has(word.toLowerCase()))
            return initCap(word);
        if (/\p{N}/u.test(word) || isUnit(word, value.slice(0, at)))
            return word;
        if (shortForm(word))
            return shortForm(word);
        if (word.toLowerCase() === 'ph')
            return 'pH';
        if (word.length > 1 && word === word.toUpperCase() && vowelless(word))
            return word;
        return initCap(word);
    });
}
/** A person's name: "HARSH mohite" is "Harsh Mohite", "DR. A.K. SHARMA" is "Dr. A.K. Sharma", "RK Sharma" keeps its initials. */
function personName(value) {
    return eachWord(spaces(value), (word) => {
        if (TITLES.has(word.toLowerCase()))
            return initCap(word);
        const capitals = word === word.toUpperCase(), small = word === word.toLowerCase();
        if (capitals && word.length <= 3 && vowelless(word))
            return word; // initials, e.g. RK or KVS
        // Written with its own capitals (McDonald, DeSouza): only the first letter is made sure of
        const capsLock = /^\p{Ll}\p{Lu}+$/u.test(word); // hARSH
        return capitals || small || capsLock ? initCap(word) : word.charAt(0).toUpperCase() + word.slice(1);
    });
}
/**
 * A company, site or plant name, and any other short text: "MARICO LIMITED" is "Marico Limited". Short forms stay in capitals: the known ones
 * (RO, STP, MIDC), ones without a vowel (NGPL), and up to 3 letters when the rest is not all in capitals ("ACG Pharma").
 */
function companyName(value) {
    const name = spaces(value);
    const shouted = name.includes(' ') && name === name.toUpperCase();
    return eachWord(name, (word, before) => {
        if (TITLES.has(word.toLowerCase()))
            return initCap(word);
        if (/\p{N}/u.test(word) || isUnit(word, before))
            return word; // 250KLD, 3M, 90 mm
        if (shortForm(word))
            return shortForm(word);
        if (word.toLowerCase() === 'ph')
            return 'pH';
        if (word.length > 1 && word === word.toUpperCase())
            return vowelless(word) || (!shouted && word.length <= 3 && !EVERYDAY.has(word.toLowerCase())) ? word : initCap(word);
        return word.charAt(0).toUpperCase() + word.slice(1);
    });
}
/** Remarks and notes: "VISIT DONE. RO PLANT OK" is "Visit done. RO plant ok", "visit done" is "Visit done". */
function sentence(value) {
    const text = typeof value === 'string' ? value : '';
    const words = text.match(/\p{L}{2,}/gu) || [];
    // Written in capitals throughout, not just a short form or two
    const shouted = text === text.toUpperCase() && words.some((word) => word.length > 4 && !SHORT_FORMS.has(word));
    const calm = shouted ? eachWord(text, (word) => (/\p{N}/u.test(word) || SHORT_FORMS.has(word) || (word.length <= 4 && vowelless(word)) ? word : word.toLowerCase())) : text;
    const start = /^([^\p{L}\p{N}]*)(\p{Ll})(?!\p{Lu})/u;
    const upper = (_, before, letter) => before + letter.toUpperCase();
    return (shouted ? calm.replace(/([.!?]\s+|\n\s*)(\p{Ll})/gu, upper) : calm).replace(start, upper);
}
// Boxes whose text must stay exactly as typed: sign-in, search, addresses on the internet, codes, numbers and units.
const KEEP = /\b(password|search|filter|e-?mails?|url|link|website|codes?|gst|gstin|pan|ids?|nos?|numbers?|ref|reference|utr|cheque|units?|confirm|username|login|batch|serial|prefix|result)\b/i;
const keepsTyping = (label, placeholder = '') => KEEP.test(label) || /@|:\/\/|\b(search|filter|password|gstin?)\b/i.test(placeholder);
exports.keepsTyping = keepsTyping;

})(names);
const require = () => names;
const exports = {};
"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.capitalizeInput = capitalizeInput;
exports.isNameInputField = isNameInputField;
exports.installTextCapitalization = installTextCapitalization;
const nirmaan_names_1 = require("./nirmaan-names");
/** InitCap corrects Caps Lock and mixed case using the Suite's company/engineering terms. */
function capitalizeInput(value) {
    return (0, nirmaan_names_1.initCapText)(value);
}
/** Identify name inputs consistently for typing, blur formatting and keyboard hints. */
function isNameInputField(el) {
    if (el.disabled || el.readOnly || el.closest('[data-keep-case]') ||
        ['none', 'off'].includes(el.getAttribute('autocapitalize') || '') ||
        el.getAttribute('role') === 'combobox' || el.inputMode === 'email' || el.inputMode === 'url')
        return false;
    if (el.dataset.name === 'person' || el.dataset.name === 'company')
        return true;
    const doc = el.ownerDocument;
    const labelledBy = (el.getAttribute('aria-labelledby') || '').split(/\s+/)
        .map(id => doc.getElementById(id)?.textContent || '').join(' ');
    const labels = Array.from(el.labels || [], label => label.textContent || '').join(' ');
    // Older forms have a sibling label without a for/id association.
    const container = el.closest('div');
    const siblingLabel = !labels && container?.querySelectorAll('input, textarea, select').length === 1
        ? container.querySelector('label')?.textContent || '' : '';
    const hints = [el.name, el.id, el.getAttribute('aria-label'), el.placeholder,
        el.autocomplete, labelledBy, labels, siblingLabel].join(' ')
        .replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[_-]/g, ' ');
    if (/\b(email|e\s*mail|password|user\s*name|identifier|url|website|link|search|filter|code|model|gst\w*|pan|ifsc|upi|token|secret|slug|domain|phone|mobile|address|city|state|designation|notes|remarks|description)\b|employee\s*id|account\s*(number|no\b)|api\s*key|file\s*(path|name)/i.test(hints))
        return false;
    return /\bname\b|\bcontact\s*person\b|\bsite\s*representative\b/i.test(hints);
}
/** Install once per document, including dynamically mounted dialogs and embedded apps. */
function installTextCapitalization(doc = document) {
    const installed = doc;
    if (installed.__nirmaanTextCapitalization)
        return () => { };
    const view = doc.defaultView;
    if (!view)
        return () => { };
    const composing = new WeakSet();
    function field(target) {
        // Use the document's own constructors: Streamlit installs this from a component iframe.
        if (target instanceof view.HTMLTextAreaElement)
            return target;
        if (target instanceof view.HTMLInputElement && target.type === 'text')
            return target;
        return null;
    }
    function normalize(el, notify) {
        if (composing.has(el) || !isNameInputField(el))
            return;
        const previous = el.value;
        if (/^\s*[^\s@]+@[^\s@]*\s*$/u.test(previous) || /^\s*(https?:\/\/|www\.)/i.test(previous))
            return;
        const next = capitalizeInput(previous);
        if (next === previous)
            return;
        const start = el.selectionStart, end = el.selectionEnd, direction = el.selectionDirection;
        const prototype = el instanceof view.HTMLTextAreaElement
            ? view.HTMLTextAreaElement.prototype : view.HTMLInputElement.prototype;
        // Bypass React's value tracker so its onChange receives the normalized value.
        Object.getOwnPropertyDescriptor(prototype, 'value')?.set?.call(el, next);
        if (start !== null && end !== null) {
            el.setSelectionRange(capitalizeInput(previous.slice(0, start)).length, capitalizeInput(previous.slice(0, end)).length, direction || undefined);
        }
        if (notify)
            el.dispatchEvent(new view.Event('input', { bubbles: true }));
    }
    const onInput = (event) => {
        const el = field(event.target);
        if (el && !event.isComposing)
            normalize(el, false);
    };
    const onFocus = (event) => {
        const el = field(event.target);
        if (el)
            el.autocapitalize = isNameInputField(el) ? 'words' : 'none';
    };
    const onBlur = (event) => {
        const el = field(event.target);
        if (el)
            normalize(el, true);
    };
    const onCompositionStart = (event) => {
        const el = field(event.target);
        if (el)
            composing.add(el);
    };
    const onCompositionEnd = (event) => {
        const el = field(event.target);
        if (el) {
            composing.delete(el);
            normalize(el, true);
        }
    };
    const onSubmit = (event) => {
        if (event.target instanceof view.HTMLFormElement) {
            event.target.querySelectorAll('input, textarea').forEach(target => {
                const el = field(target);
                if (el)
                    normalize(el, true);
            });
        }
    };
    const handlers = [
        ['input', onInput], ['focusin', onFocus], ['focusout', onBlur],
        ['compositionstart', onCompositionStart], ['compositionend', onCompositionEnd], ['submit', onSubmit],
    ];
    handlers.forEach(([name, handler]) => doc.addEventListener(name, handler, true));
    const cleanup = () => {
        handlers.forEach(([name, handler]) => doc.removeEventListener(name, handler, true));
        delete installed.__nirmaanTextCapitalization;
    };
    installed.__nirmaanTextCapitalization = cleanup;
    return cleanup;
}

exports.installTextCapitalization(window.parent.document);
})();
