/* action_recorder: снимок состояния страницы и ожидание стабилизации.
 *
 * Ставится как init script рядом с recorder.js. Обе функции вызываются
 * из Python и никогда не бросают исключения наружу.
 */
(() => {
  'use strict';

  const norm = (value) => String(value || '').replace(/\s+/g, ' ').trim();
  const cut = (value, limit) => {
    const text = String(value == null ? '' : value);
    return text.length > limit ? text.slice(0, limit) + '…' : text;
  };

  function serializeDom(limit) {
    const clone = document.documentElement.cloneNode(true);
    const dropped = clone.querySelectorAll('script, style, svg, link, noscript, template, canvas');
    for (let i = 0; i < dropped.length; i += 1) dropped[i].remove();
    const passwords = clone.querySelectorAll('input[type="password"]');
    for (let i = 0; i < passwords.length; i += 1) passwords[i].removeAttribute('value');
    const html = clone.outerHTML;
    if (html.length <= limit) return {html: html, truncated: false};
    return {
      html: html.slice(0, limit) + '\n<!-- обрезано: ' + html.length + ' символов -->',
      truncated: true,
    };
  }

  function tableLabel(table) {
    if (table.id) return '#' + table.id;
    const aria = table.getAttribute('aria-label');
    if (aria) return '[aria-label="' + aria.replace(/"/g, '\\"') + '"]';
    const classes = String(table.className || '').split(/\s+/).filter(Boolean).slice(0, 2);
    const tag = table.tagName.toLowerCase();
    return classes.length ? tag + '.' + classes.join('.') : tag;
  }

  function headerCells(table) {
    const fromHead = table.querySelectorAll('thead th, thead [role="columnheader"]');
    if (fromHead.length) return fromHead;
    return table.querySelectorAll('[role="columnheader"]');
  }

  function rowNodes(table) {
    const body = table.querySelector('tbody');
    const scope = body || table;
    const found = scope.querySelectorAll('tr, [role="row"]');
    const result = [];
    for (let i = 0; i < found.length; i += 1) {
      const row = found[i];
      if (!row.querySelector('td, th, [role="gridcell"], [role="cell"]')) continue;
      result.push(row);
    }
    return result;
  }

  function cellText(cell) {
    return cut(norm(cell.innerText !== undefined ? cell.innerText : cell.textContent), 100);
  }

  function collectTables(maxRows, budget) {
    const tables = document.querySelectorAll('table, [role="grid"], [role="table"]');
    const result = [];
    let spent = 0;
    for (let index = 0; index < tables.length && result.length < 5; index += 1) {
      const table = tables[index];
      const headers = [];
      const headCells = headerCells(table);
      for (let h = 0; h < headCells.length && h < 30; h += 1) {
        const cell = headCells[h];
        headers.push({
          text: cut(norm(cell.innerText || cell.textContent), 80),
          sort: cell.getAttribute('aria-sort') || cell.getAttribute('data-sort') || null,
        });
      }
      const nodes = rowNodes(table);
      const rows = [];
      for (let r = 0; r < nodes.length && rows.length < maxRows; r += 1) {
        const node = nodes[r];
        const cells = node.querySelectorAll('td, th, [role="gridcell"], [role="cell"]');
        const values = [];
        for (let c = 0; c < cells.length && c < 20; c += 1) values.push(cellText(cells[c]));
        const selected = node.getAttribute('aria-selected') === 'true'
          || /\b(selected|active)\b/.test(String(node.className || ''));
        rows.push({cells: values, selected: selected});
        spent += values.length * 20;
        if (spent > budget) break;
      }
      if (!rows.length && !headers.length) continue;
      result.push({
        label: tableLabel(table),
        headers: headers,
        rows: rows,
        rowCount: nodes.length,
        truncated: nodes.length > rows.length,
      });
      if (spent > budget) break;
    }
    return result;
  }

  window.__arSnapshot = function (options) {
    const opt = options || {};
    const maxText = opt.maxText || 200000;
    const maxDom = opt.maxDom || 2097152;
    const maxRows = opt.maxRows || 200;
    const out = {
      url: location.href,
      title: document.title,
      viewport: {
        w: window.innerWidth,
        h: window.innerHeight,
        dpr: window.devicePixelRatio || 1,
        zoom: window.visualViewport ? window.visualViewport.scale : 1,
      },
      scroll: {x: Math.round(window.scrollX), y: Math.round(window.scrollY)},
      text: '',
      html: '',
      truncated: false,
      tables: [],
      elements: 0,
    };
    try {
      out.elements = document.getElementsByTagName('*').length;
    } catch (error) {
      /* счётчик необязателен */
    }
    try {
      const body = document.body;
      let text = body ? (body.innerText || body.textContent || '') : '';
      text = text.replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
      if (text.length > maxText) {
        text = text.slice(0, maxText);
        out.truncated = true;
      }
      out.text = text;
    } catch (error) {
      /* текст необязателен */
    }
    try {
      out.tables = collectTables(maxRows, 500000);
    } catch (error) {
      /* таблицы необязательны */
    }
    try {
      const dom = serializeDom(maxDom);
      out.html = dom.html;
      out.truncated = out.truncated || dom.truncated;
    } catch (error) {
      /* DOM необязателен */
    }
    return out;
  };

  window.__arSettle = function (options) {
    const opt = options || {};
    const quiet = opt.quiet || 300;
    const timeout = opt.timeout || 2000;
    const started = Date.now();
    return new Promise((resolve) => {
      let finished = false;
      let quietTimer = null;
      let hardTimer = null;
      let observer = null;
      const done = (settled) => {
        if (finished) return;
        finished = true;
        if (quietTimer) clearTimeout(quietTimer);
        if (hardTimer) clearTimeout(hardTimer);
        try {
          if (observer) observer.disconnect();
        } catch (error) {
          /* уже отключён */
        }
        resolve({settled: settled, ms: Date.now() - started});
      };
      const reset = () => {
        if (finished) return;
        if (quietTimer) clearTimeout(quietTimer);
        quietTimer = setTimeout(() => done(true), quiet);
      };
      try {
        observer = new MutationObserver(reset);
        observer.observe(document, {
          subtree: true, childList: true, attributes: true, characterData: true,
        });
      } catch (error) {
        done(true);
        return;
      }
      hardTimer = setTimeout(() => done(false), timeout);
      reset();
    });
  };
})();
