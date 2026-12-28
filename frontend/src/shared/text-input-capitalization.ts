// GENERATED from packages/shared by `npm run shared`. Do not edit here: edit packages/shared.
import { initCapText } from './nirmaan-names';

/** InitCap corrects Caps Lock and mixed case using the Suite's company/engineering terms. */
export function capitalizeInput(value: string): string {
  return initCapText(value);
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
    const fieldLabels = Array.from(el.labels || [], label => label.textContent || '');
    const labels = fieldLabels.join(' ');
    if ([el.getAttribute('aria-label') || '', labelledBy, ...fieldLabels]
      .some(label => /^(?:other\s+)?(?:units?|uom)\s*\*?$/i.test(label.trim()))) return false;
    const hints = [el.name, el.id, el.getAttribute('aria-label'), el.placeholder,
      el.autocomplete, labelledBy, labels].join(' ').replace(/([a-z])([A-Z])/g, '$1 $2');
    // Some older forms use type="text" for these case-sensitive or lookup values.
    if (/\b(email|e-mail|password|username|identifier|url|website|link|search|filter|code|model|gst\w*|pan|ifsc|upi|token|secret|slug|domain)\b|employee\s*id|account\s*(number|no\b)|api\s*key|file\s*(path|name)/i.test(hints)) return false;
    return !/^\s*[^\s@]+@[^\s@]*\s*$/u.test(el.value) && !/^(\s*)(https?:\/\/|www\.)/i.test(el.value);
  }

  function normalize(el: TextField, notify: boolean): void {
    if (composing.has(el) || !shouldCapitalize(el)) return;
    const previous = el.value;
    const next = capitalizeInput(previous);
    if (next === previous) return;
    const start = el.selectionStart, end = el.selectionEnd, direction = el.selectionDirection;
    const prototype = el instanceof view!.HTMLTextAreaElement
      ? view!.HTMLTextAreaElement.prototype : view!.HTMLInputElement.prototype;
    // Bypass React's value tracker so its onChange receives the normalized value.
    Object.getOwnPropertyDescriptor(prototype, 'value')?.set?.call(el, next);
    if (start !== null && end !== null) {
      el.setSelectionRange(capitalizeInput(previous.slice(0, start)).length,
        capitalizeInput(previous.slice(0, end)).length, direction || undefined);
    }
    if (notify) el.dispatchEvent(new view!.Event('input', { bubbles: true }));
  }

  const onInput = (event: Event) => {
    const el = field(event.target);
    if (el && !(event as InputEvent).isComposing) normalize(el, false);
  };
  const onFocus = (event: Event) => {
    const el = field(event.target);
    if (el && shouldCapitalize(el)) el.autocapitalize = 'words';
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
