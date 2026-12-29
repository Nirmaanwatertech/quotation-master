// GENERATED from packages/shared by `npm run shared`. Do not edit here: edit packages/shared.
/** First letter of a name, leaving the rest (including acronyms) as entered. */
export function capitalizeInput(value: string): string {
  return value.replace(/^(\s*["'“‘(\[]*)(\p{Ll})/u, (_, prefix: string, letter: string) => prefix + letter.toUpperCase());
}

type TextField = HTMLInputElement | HTMLTextAreaElement;
type InstalledDocument = Document & { __nirmaanTextCapitalization?: () => void };

/** Install once per document, including dynamically mounted dialogs and embedded apps. */
export function installTextCapitalization(doc: Document = document): () => void {
  const installed = doc as InstalledDocument;
  if (installed.__nirmaanTextCapitalization) return () => {};
  const view = doc.defaultView;
  if (!view) return () => {};
  const composing = new WeakSet<Element>();

  function field(target: EventTarget | null): TextField | null {
    // Use the document's own constructors: Streamlit installs this from a component iframe.
    if (target instanceof view!.HTMLTextAreaElement) return target;
    if (target instanceof view!.HTMLInputElement && target.type === 'text') return target;
    return null;
  }

  function shouldCapitalize(el: TextField): boolean {
    if (el.disabled || el.readOnly || el.closest('[data-keep-case]') ||
        ['none', 'off'].includes(el.getAttribute('autocapitalize') || '') ||
        el.getAttribute('role') === 'combobox' || el.inputMode === 'email' || el.inputMode === 'url') return false;
    const labelledBy = (el.getAttribute('aria-labelledby') || '').split(/\s+/)
      .map(id => doc.getElementById(id)?.textContent || '').join(' ');
    const labels = Array.from(el.labels || [], label => label.textContent || '').join(' ');
    const hints = [el.name, el.id, el.getAttribute('aria-label'), el.placeholder,
      el.autocomplete, labelledBy, labels].join(' ').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[_-]/g, ' ');
    // Some older forms use type="text" for these case-sensitive or lookup values.
    if (/\b(email|e\s*mail|password|user\s*name|identifier|url|website|link|search|filter|code|gst\w*|pan|ifsc|upi|token|secret|slug|domain)\b|employee\s*id|account\s*(number|no\b)|api\s*key|file\s*(path|name)|\b(phone|mobile|address|city|state|designation|notes|remarks|description)\b/i.test(hints)) return false;
    // Only named entities and people: ordinary text fields keep the case entered.
    if (!/\bname\b|\bcontact\s*person\b|\bsite\s*representative\b/i.test(hints)) return false;
    return true;
  }

  function normalize(el: TextField, notify: boolean): void {
    if (composing.has(el) || !shouldCapitalize(el)) return;
    const previous = el.value;
    if (/^\s*[^\s@]+@[^\s@]*\s*$/u.test(previous) || /^\s*(https?:\/\/|www\.)/i.test(previous)) return;
    const next = capitalizeInput(previous);
    if (next === previous) return;
    const start = el.selectionStart, end = el.selectionEnd, direction = el.selectionDirection;
    const prototype = el instanceof view!.HTMLTextAreaElement
      ? view!.HTMLTextAreaElement.prototype : view!.HTMLInputElement.prototype;
    // Bypass React's value tracker so its onChange receives the normalized value.
    Object.getOwnPropertyDescriptor(prototype, 'value')?.set?.call(el, next);
    if (start !== null && end !== null) {
      const shift = next.length - previous.length;
      el.setSelectionRange(start === 0 ? 0 : start + shift, end === 0 ? 0 : end + shift, direction || undefined);
    }
    if (notify) el.dispatchEvent(new view!.Event('input', { bubbles: true }));
  }

  const onInput = (event: Event) => {
    const el = field(event.target);
    if (el && !(event as InputEvent).isComposing) normalize(el, false);
  };
  const onFocus = (event: Event) => {
    const el = field(event.target);
    if (el) el.autocapitalize = shouldCapitalize(el) ? 'sentences' : 'none';
  };
  const onBlur = (event: Event) => {
    const el = field(event.target);
    if (el) normalize(el, true);
  };
  const onCompositionStart = (event: Event) => {
    const el = field(event.target);
    if (el) composing.add(el);
  };
  const onCompositionEnd = (event: Event) => {
    const el = field(event.target);
    if (el) { composing.delete(el); normalize(el, true); }
  };
  const onSubmit = (event: Event) => {
    if (event.target instanceof view!.HTMLFormElement) {
      event.target.querySelectorAll('input, textarea').forEach(target => {
        const el = field(target);
        if (el) normalize(el, true);
      });
    }
  };
  const handlers: [string, EventListener][] = [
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
