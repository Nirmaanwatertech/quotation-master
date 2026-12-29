// GENERATED from packages/shared by `npm run shared`. Do not edit here: edit packages/shared.
import { initCapText } from './nirmaan-names';

/** InitCap corrects Caps Lock and mixed case using the Suite's company/engineering terms. */
export function capitalizeInput(value: string): string {
  return initCapText(value);
}

type TextField = HTMLInputElement | HTMLTextAreaElement;
type InstalledDocument = Document & { __nirmaanTextCapitalization?: () => void };

/** Identify name inputs consistently for typing, blur formatting and keyboard hints. */
export function isNameInputField(el: TextField): boolean {
  if (el.disabled || el.readOnly || el.closest('[data-keep-case]') ||
      ['none', 'off'].includes(el.getAttribute('autocapitalize') || '') ||
      el.getAttribute('role') === 'combobox' || el.inputMode === 'email' || el.inputMode === 'url') return false;
  if (el.dataset.name === 'person' || el.dataset.name === 'company') return true;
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
  if (/\b(email|e\s*mail|password|user\s*name|identifier|url|website|link|search|filter|code|model|gst\w*|pan|ifsc|upi|token|secret|slug|domain|phone|mobile|address|city|state|designation|notes|remarks|description)\b|employee\s*id|account\s*(number|no\b)|api\s*key|file\s*(path|name)/i.test(hints)) return false;
  return /\bname\b|\bcontact\s*person\b|\bsite\s*representative\b/i.test(hints);
}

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

  function normalize(el: TextField, notify: boolean): void {
    if (composing.has(el) || !isNameInputField(el)) return;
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
    if (el) el.autocapitalize = isNameInputField(el) ? 'words' : 'none';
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
