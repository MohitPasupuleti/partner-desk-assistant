/* Runs the exported design as a normal page: turns its <x-dc> template into React elements.
   Supports what index.html uses: {{ path }} values, <sc-if>, <sc-for>, style strings and events. */
document.head.append(Object.assign(document.createElement('style'), { textContent: 'x-dc{display:none}' }));

const NAMES = { class: 'className', for: 'htmlFor', tabindex: 'tabIndex', onclick: 'onClick', onchange: 'onChange', onsubmit: 'onSubmit', onkeydown: 'onKeyDown', onpointerdown: 'onPointerDown', onpointermove: 'onPointerMove' };
const WHOLE = /^\{\{\s*([^{}]+?)\s*\}\}$/;
const look = (path, scope) => (path === 'true' ? true : path === 'false' ? false : path.split('.').reduce((v, k) => v?.[k], scope));
const fill = (text, scope) => { const m = text.match(WHOLE); return m ? look(m[1], scope) : text.replace(/\{\{\s*([^{}]+?)\s*\}\}/g, (_, p) => look(p, scope) ?? ''); };
const styles = (text) => Object.fromEntries(text.split(';').filter((s) => s.includes(':')).map((s) => {
  const i = s.indexOf(':'); return [s.slice(0, i).trim().replace(/-([a-z])/g, (_, c) => c.toUpperCase()), s.slice(i + 1).trim()];
}));

function draw(node, scope, key) {
  if (node.nodeType === Node.TEXT_NODE) return fill(node.data, scope);
  if (node.nodeType !== Node.ELEMENT_NODE) return null;
  const children = (inner) => [...node.childNodes].map((child, i) => draw(child, inner, i));
  const tag = node.localName;
  if (tag === 'helmet') return null;
  if (tag === 'sc-if') return fill(node.getAttribute('value'), scope) ? React.createElement(React.Fragment, { key }, ...children(scope)) : null;
  if (tag === 'sc-for') return fill(node.getAttribute('list'), scope).map((item, i) =>
    React.createElement(React.Fragment, { key: item.id ?? i }, ...children({ ...scope, [node.getAttribute('as')]: item })));
  const props = { key };
  for (const { name, value } of node.attributes) props[NAMES[name] || name] = name === 'style' ? styles(String(fill(value, scope))) : fill(value, scope);
  return React.createElement(tag, props, ...children(scope));
}

document.addEventListener('DOMContentLoaded', () => {
  const page = document.querySelector('x-dc');
  document.head.append(...page.querySelector('helmet').children);
  const template = [...page.children].find((el) => el.localName !== 'helmet');
  page.remove();
  class DCLogic extends React.Component { render() { return draw(template, this.renderVals()); } }
  const Component = new Function('DCLogic', document.querySelector('[data-dc-script]').textContent + '\nreturn Component;')(DCLogic);
  const root = document.body.appendChild(document.createElement('div'));
  ReactDOM.createRoot(root).render(React.createElement(Component));
});
