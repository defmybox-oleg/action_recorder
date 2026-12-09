/* action_recorder: слушатели действий пользователя.
 *
 * Ставится через add_init_script, поэтому выполняется в каждом фрейме
 * до кода страницы. Никогда не бросает исключения наружу: запись
 * не должна ломать записываемый сайт.
 */
(() => {
  'use strict';
  if (window.__arRecorder) return;
  window.__arRecorder = true;

  const LIMIT_TEXT = 300;
  const LIMIT_VALUE = 500;
  const LIMIT_ATTRS = 40;
  const LIMIT_ATTR_VALUE = 300;
  const SCROLL_THROTTLE_MS = 250;

  const SECRET_TOKENS = new Set([
    'password', 'passwd', 'passphrase', 'pwd', 'pin', 'secret',
    'token', 'otp', 'sms', 'cvv', 'cvc', 'пароль', 'пин', 'смс',
  ]);

  const INTERACTIVE = [
    'a', 'button', 'input', 'select', 'textarea', 'label', 'summary',
    '[role="button"]', '[role="link"]', '[role="menuitem"]', '[role="tab"]',
    '[role="checkbox"]', '[role="radio"]', '[role="option"]', '[onclick]',
  ].join(',');

  const MODIFIER_KEYS = new Set([
    'Shift', 'Control', 'Alt', 'Meta', 'CapsLock', 'NumLock', 'ScrollLock', 'ContextMenu',
  ]);

  const IMPLICIT_ROLES = {
    a: 'link', button: 'button', select: 'combobox', textarea: 'textbox',
    table: 'table', tr: 'row', td: 'cell', th: 'columnheader',
    nav: 'navigation', form: 'form', img: 'img', ul: 'list', li: 'listitem',
  };

  const TAG_RE = /^[a-z][a-z0-9-]*$/;
  const IDENT_RE = /^-?[A-Za-z_][A-Za-z0-9_-]*$/;
  const DATA_ATTRS = ['data-testid', 'data-qa', 'data-test', 'data-action', 'data-id', 'data-name'];

  const norm = (value) => String(value || '').replace(/\s+/g, ' ').trim();

  function cut(value, limit) {
    const text = String(value == null ? '' : value);
    return text.length > limit ? text.slice(0, limit) + '…' : text;
  }

  function tokens(name) {
    if (!name) return [];
    const found = String(name).match(/[A-ZА-Я]+(?![a-zа-я])|[A-ZА-Я]?[a-zа-я0-9]+/g) || [];
    return found.map((token) => token.toLowerCase());
  }

  function secretByNames() {
    for (let i = 0; i < arguments.length; i += 1) {
      const name = arguments[i];
      if (!name) continue;
      const parts = tokens(name);
      for (let j = 0; j < parts.length; j += 1) {
        if (SECRET_TOKENS.has(parts[j])) return true;
      }
    }
    return false;
  }

  function labelText(el) {
    try {
      if (el.labels && el.labels.length) return norm(el.labels[0].innerText);
    } catch (error) {
      /* элементы без labels */
    }
    return '';
  }

  function accessibleName(el) {
    const aria = el.getAttribute('aria-label');
    if (aria) return cut(norm(aria), 200);
    const labelled = el.getAttribute('aria-labelledby');
    if (labelled) {
      const parts = labelled.split(/\s+/)
        .map((id) => document.getElementById(id))
        .filter(Boolean)
        .map((node) => norm(node.innerText));
      if (parts.length) return cut(parts.join(' '), 200);
    }
    const label = labelText(el);
    if (label) return cut(label, 200);
    const title = el.getAttribute('title');
    if (title) return cut(norm(title), 200);
    const placeholder = el.getAttribute('placeholder');
    if (placeholder) return cut(norm(placeholder), 200);
    const alt = el.getAttribute('alt');
    if (alt) return cut(norm(alt), 200);
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (el.tagName === 'INPUT' && ['button', 'submit', 'reset'].includes(type)) {
      return cut(norm(el.value), 200);
    }
    return cut(norm(el.innerText !== undefined ? el.innerText : el.textContent), 200);
  }

  function implicitRole(el) {
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (tag === 'input') {
      if (type === 'checkbox') return 'checkbox';
      if (type === 'radio') return 'radio';
      if (['button', 'submit', 'reset'].includes(type)) return 'button';
      if (type === 'search') return 'searchbox';
      if (type === 'file') return 'file';
      return 'textbox';
    }
    return IMPLICIT_ROLES[tag] || null;
  }

  function roleOf(el) {
    return el.getAttribute('role') || implicitRole(el);
  }

  function cssString(value) {
    return String(value).replace(/\\/g, '\\\\').replace(/"/g, '\\"');
  }

  function idSelector(id) {
    return IDENT_RE.test(String(id)) ? '#' + id : '[id="' + cssString(id) + '"]';
  }

  function selectorCount(selector) {
    try {
      return document.querySelectorAll(selector).length;
    } catch (error) {
      return null;
    }
  }

  function countsFor(el, d) {
    const counts = {css: {}, text: null, role: null};
    try {
      if (d.id) {
        counts.css[idSelector(d.id)] = selectorCount(idSelector(d.id));
      }
      const tag = TAG_RE.test(d.tag) ? d.tag : '';
      if (d.name) {
        const selector = tag + '[name="' + cssString(d.name) + '"]';
        counts.css[selector] = selectorCount(selector);
      }
      for (let i = 0; i < DATA_ATTRS.length; i += 1) {
        const attr = DATA_ATTRS[i];
        const value = d.attrs ? d.attrs[attr] : null;
        if (!value) continue;
        const selector = '[' + attr + '="' + cssString(value) + '"]';
        counts.css[selector] = selectorCount(selector);
      }
      const aria = d.attrs ? d.attrs['aria-label'] : null;
      if (aria) {
        const selector = tag + '[aria-label="' + cssString(aria) + '"]';
        counts.css[selector] = selectorCount(selector);
      }
      let classSelector = tag;
      for (let i = 0; i < (d.classes || []).length && i < 3; i += 1) {
        const cls = d.classes[i];
        if (!IDENT_RE.test(String(cls))) break;
        classSelector += '.' + cls;
        counts.css[classSelector] = selectorCount(classSelector);
      }
      const text = String(d.text || '').trim();
      if (text && text.length <= 40) {
        counts.text = {};
        let total = 0;
        const nodes = document.getElementsByTagName(d.tag);
        for (let i = 0; i < nodes.length; i += 1) {
          if (norm(nodes[i].textContent) === text) total += 1;
        }
        counts.text[text] = total;
      }
      if (d.role && d.accName) {
        counts.role = {};
        let total = 0;
        const nodes = document.getElementsByTagName(d.tag);
        for (let i = 0; i < nodes.length; i += 1) {
          if (roleOf(nodes[i]) === d.role && accessibleName(nodes[i]) === d.accName) total += 1;
        }
        counts.role[d.role + '|' + d.accName] = total;
      }
    } catch (error) {
      /* проверка уникальности необязательна */
    }
    return counts;
  }

  function isVisible(el) {
    try {
      const rect = el.getBoundingClientRect();
      if (rect.width < 1 || rect.height < 1) return false;
      const style = getComputedStyle(el);
      if (style.display === 'none' || style.visibility === 'hidden') return false;
      if (parseFloat(style.opacity) === 0) return false;
      return true;
    } catch (error) {
      return false;
    }
  }

  function siblingIndex(el) {
    const parent = el.parentElement;
    if (!parent) return 0;
    const tag = el.tagName;
    let index = 0;
    for (let i = 0; i < parent.children.length; i += 1) {
      const child = parent.children[i];
      if (child === el) break;
      if (child.tagName === tag) index += 1;
    }
    return index;
  }

  function ancestors(el) {
    const chain = [];
    let node = el.parentElement;
    while (node && chain.length < 8) {
      const parent = node.parentElement;
      let index = 0;
      if (parent) {
        const tag = node.tagName;
        for (let i = 0; i < parent.children.length; i += 1) {
          const child = parent.children[i];
          if (child === node) break;
          if (child.tagName === tag) index += 1;
        }
      }
      const classes = Array.from(node.classList || []).slice(0, 4);
      chain.push({tag: node.tagName.toLowerCase(), id: node.id || null, cls: classes, n: index});
      node = parent;
    }
    return chain;
  }

  function elementValue(el, secret) {
    const out = {value: null, valueLength: 0, selectedText: null, checked: null};
    try {
      if (typeof el.checked === 'boolean') out.checked = el.checked;
      if (typeof el.value === 'string') {
        out.valueLength = el.value.length;
        out.value = secret ? null : cut(el.value, LIMIT_VALUE);
      }
      if (el.tagName === 'SELECT') {
        const options = Array.from(el.selectedOptions || []).slice(0, 5);
        out.selectedText = options.map((option) => cut(norm(option.text), 100)).join(', ') || null;
      }
    } catch (error) {
      /* не все элементы поддерживают value */
    }
    return out;
  }

  function describe(el) {
    if (!el || typeof el.getBoundingClientRect !== 'function') return null;
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    const label = labelText(el);
    const secret = type === 'password' || secretByNames(
      el.getAttribute('name'),
      el.id,
      el.getAttribute('autocomplete'),
      el.getAttribute('placeholder'),
      el.getAttribute('aria-label'),
      el.getAttribute('data-field'),
      label,
    );

    const attrs = {};
    let count = 0;
    for (const attr of el.attributes) {
      if (count >= LIMIT_ATTRS) break;
      const name = attr.name;
      if (name === 'style' || name === 'srcset' || name === 'd') continue;
      if (name === 'value' && secret) continue;
      attrs[name] = cut(attr.value, LIMIT_ATTR_VALUE);
      count += 1;
    }

    const rect = el.getBoundingClientRect();
    const values = elementValue(el, secret);
    return {
      tag: tag,
      type: type || null,
      id: el.id || null,
      name: el.getAttribute('name'),
      classes: Array.from(el.classList || []).slice(0, 12),
      role: roleOf(el),
      accName: accessibleName(el),
      label: label || null,
      placeholder: el.getAttribute('placeholder'),
      text: cut(norm(el.innerText !== undefined ? el.innerText : el.textContent), LIMIT_TEXT),
      attrs: attrs,
      bbox: [Math.round(rect.x), Math.round(rect.y), Math.round(rect.width), Math.round(rect.height)],
      index: siblingIndex(el),
      visible: isVisible(el),
      enabled: el.disabled !== true && el.getAttribute('aria-disabled') !== 'true',
      checked: values.checked,
      secret: secret,
      value: values.value,
      valueLength: values.valueLength,
      selectedText: values.selectedText,
      ancestors: ancestors(el),
    };
  }

  function docState() {
    return {
      w: window.innerWidth,
      h: window.innerHeight,
      sx: Math.round(window.scrollX),
      sy: Math.round(window.scrollY),
      dpr: window.devicePixelRatio || 1,
    };
  }

  function emit(kind, data) {
    try {
      if (typeof window.__ar_emit !== 'function') return;
      const payload = Object.assign({
        kind: kind,
        t: performance.now(),
        href: location.href,
        title: document.title,
        doc: docState(),
      }, data || {});
      window.__ar_emit(payload);
    } catch (error) {
      /* запись не должна ломать страницу */
    }
  }

  function safe(handler) {
    return function (event) {
      try {
        handler(event);
      } catch (error) {
        /* тихо */
      }
    };
  }

  function firstElement(event) {
    const path = event.composedPath ? event.composedPath() : [event.target];
    const node = path && path.length ? path[0] : event.target;
    return node instanceof Element ? node : null;
  }

  function onPointer(event) {
    const target = firstElement(event);
    if (!target) return;
    const control = target.closest(INTERACTIVE) || target;
    const data = {
      target: describe(target),
      button: event.button,
      clicks: event.detail,
      x: Math.round(event.clientX),
      y: Math.round(event.clientY),
    };
    if (data.target) data.target.counts = countsFor(target, data.target);
    if (control !== target) {
      data.control = describe(control);
      if (data.control) data.control.counts = countsFor(control, data.control);
    }
    emit(event.type, data);
  }

  function onInput(event) {
    const target = firstElement(event);
    if (!target) return;
    const tag = target.tagName.toLowerCase();
    const type = (target.getAttribute('type') || '').toLowerCase();
    if (tag === 'select' || type === 'checkbox' || type === 'radio' || type === 'file') return;
    emit('input', {target: describe(target)});
  }

  function onKeyDown(event) {
    if (MODIFIER_KEYS.has(event.key)) return;
    const target = firstElement(event);
    const editable = isEditable(target);
    const isPrintable = typeof event.key === 'string' && event.key.length === 1;
    // Печатные символы в полях не пишем: их видно в событии input.
    if (editable && isPrintable && !event.ctrlKey && !event.altKey && !event.metaKey) return;
    const control = target ? describe(target) : null;
    if (control) control.counts = countsFor(target, control);
    emit('key', {
      key: event.key,
      code: event.code,
      ctrl: event.ctrlKey,
      alt: event.altKey,
      shift: event.shiftKey,
      meta: event.metaKey,
      repeat: event.repeat,
      editable: editable,
      control: control,
    });
  }

  function isEditable(el) {
    if (!el) return false;
    const tag = el.tagName.toLowerCase();
    if (tag === 'textarea' || tag === 'select') return true;
    if (tag === 'input') {
      const type = (el.getAttribute('type') || 'text').toLowerCase();
      return !['checkbox', 'radio', 'button', 'submit', 'reset', 'file', 'image', 'range', 'color']
        .includes(type);
    }
    return el.isContentEditable === true;
  }

  function onChange(event) {
    const target = firstElement(event);
    if (!target) return;
    const tag = target.tagName.toLowerCase();
    const type = (target.getAttribute('type') || '').toLowerCase();
    const watched = tag === 'select' || ['checkbox', 'radio', 'file'].includes(type);
    if (!watched) return;
    const data = {control: describe(target)};
    if (data.control) data.control.counts = countsFor(target, data.control);
    if (type === 'file' && target.files) {
      data.files = Array.from(target.files).slice(0, 10).map((file) => ({
        name: file.name, size: file.size, type: file.type,
      }));
    }
    emit('change', data);
  }

  const lastScroll = new WeakMap();

  function onScroll(event) {
    const node = event.target;
    const element = node instanceof Element ? node : null;
    const isDocument = !element || element === document.documentElement || element === document.body;
    const key = element || document;
    const now = performance.now();
    if (now - (lastScroll.get(key) || 0) < SCROLL_THROTTLE_MS) return;
    lastScroll.set(key, now);
    emit('scroll', {
      target: isDocument ? null : describe(element),
      doc: isDocument,
      x: Math.round(isDocument ? window.scrollX : element.scrollLeft),
      y: Math.round(isDocument ? window.scrollY : element.scrollTop),
    });
  }

  function onSubmit(event) {
    const form = firstElement(event);
    emit('submit', {
      control: form ? describe(form) : null,
      valid: form && typeof form.checkValidity === 'function' ? form.checkValidity() : null,
    });
  }

  document.addEventListener('click', safe(onPointer), true);
  document.addEventListener('dblclick', safe(onPointer), true);
  document.addEventListener('input', safe(onInput), true);
  document.addEventListener('change', safe(onChange), true);
  document.addEventListener('keydown', safe(onKeyDown), true);
  document.addEventListener('scroll', safe(onScroll), true);
  document.addEventListener('submit', safe(onSubmit), true);
})();
