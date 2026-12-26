export async function attach(py) {
  try {
    const played = { count: 0, refused: 0 };
    const { instance } = await WebAssembly.instantiate(py.FS.readFile('/engine/combat.wasm'));
    const { combat, malloc, free, memory, _initialize } = instance.exports; if (_initialize) _initialize();
    let room = 0, at = 0;
    const run = (values, count, out, size, rows, lines) => {
      const width = 9 * lines, need = (count + size + width) * 8;
      if (need > room) { if (at) free(at); room = need * 2; at = malloc(room); if (!at) { room = 0; return 2; } }
      const from = py._module.HEAPF64, first = at + count * 8, second = first + size * 8;
      new Float64Array(memory.buffer, at, count).set(from.subarray(values / 8, values / 8 + count));
      new Float64Array(memory.buffer, first, size + width).fill(0);
      const bad = combat(at, count, first, size, lines ? second : 0, lines);
      if (bad) { played.refused++; return bad; }
      from.set(new Float64Array(memory.buffer, first, size), out / 8);
      if (lines) from.set(new Float64Array(memory.buffer, second, width), rows / 8);
      played.count++; return 0;
    };
    py.globals.get('web').native(run); return played;
  } catch (error) { console.warn('native engine off', error); return null; }
}
