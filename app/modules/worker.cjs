// Only this trusted adapter sees Node APIs. Guest code receives a JSON buffer.
'use strict';
const {readFileSync} = require('node:fs');
const request = JSON.parse(readFileSync(0, 'utf8'));
const binary = Buffer.from(request.binary, 'base64');
const compiled = new WebAssembly.Module(binary);
if (WebAssembly.Module.imports(compiled).length) throw Error('Guest imports are forbidden');
const symbols = WebAssembly.Module.exports(compiled);
function exported(name, kind) {
  return symbols.some(symbol => symbol.name === name && symbol.kind === kind);
}
if (!exported('memory', 'memory') || !request.names.every(name => exported(name, 'function'))) {
  throw Error('Missing exports');
}
if (request.tool) {
  const guest = new WebAssembly.Instance(compiled, {}).exports;
  const input = Buffer.from(JSON.stringify(request.input));
  const offset = 65536;
  if (guest.memory.buffer.byteLength < offset * 2 || input.length > offset) throw Error('Bad buffer');
  new Uint8Array(guest.memory.buffer, offset, input.length).set(input);
  const size = guest[request.tool](offset, input.length);
  if (!Number.isInteger(size) || size < 1 || size > offset) throw Error('Bad output size');
  process.stdout.write(Buffer.from(guest.memory.buffer, offset, size));
}
