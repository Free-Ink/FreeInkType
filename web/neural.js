// Render the packed masks at display density using the same reader model.
(async function neuralSpecimen() {
  const canvas = document.getElementById('neural-preview');
  const family = document.getElementById('neural-family');
  const bold = document.getElementById('neural-bold');
  const italic = document.getElementById('neural-italic');
  const smooth = document.getElementById('neural-smooth');
  const ctx = canvas.getContext('2d');

  function unavailable() {
    canvas.closest('.neural-live').style.display = 'none';
    document.querySelector('.neural-static').style.display = 'block';
  }

  try {
    if (!window.WebAssembly || !ctx) return unavailable();
    const {instance} = await WebAssembly.instantiate(bytes('NEURAL_WASM'));
    const engine = instance.exports;
    engine._initialize?.();
    // Integrate the reconstructed grid before displaying it on a high-density screen.
    // Use a narrower filter on the second line to preserve gaps in dense strokes.
    function antialias(data) {
      const {width, height, data: rgba} = data;
      const alpha = new Float32Array(width * height);
      const wide = [1, 8, 28, 56, 70, 56, 28, 8, 1];
      const narrow = [1, 4, 6, 4, 1];
      for (const step of [1, width]) {
        for (let i = 0; i < alpha.length; i++) {
          const large = i < 50 * width * 3;
          const kernel = large ? wide : narrow;
          let sum = 0;
          for (let k = 0; k < kernel.length; k++) {
            const j = i + (k - (kernel.length >> 1)) * step;
            sum += kernel[k] * ((step === 1 ? rgba[4 * j + 3] : alpha[j]) || 0);
          }
          const coverage = sum / (large ? 256 : 16);
          if (step === 1) {
            alpha[i] = coverage;
          } else {
            rgba[i * 4 + 3] = 127.5 + (coverage - 127.5) * (large ? 2.1 : 1.35);
          }
        }
      }
    }
    const line = (data, text, px, baseline, flags, scale) => {
      const codes = Array.from(text, c => c.codePointAt(0));
      const face = Number(family.value);
      let x = 4 * scale;
      px *= scale;
      baseline *= scale;
      for (const [i, cp] of codes.entries()) {
        const p = engine.letter(face, flags, px, cp);
        if (!p) throw new Error('Missing letter in live sample');
        const [left, top, width, height] = new Int16Array(engine.memory.buffer, p, 4);
        const mask = new Uint8Array(engine.memory.buffer, p + 8, Math.ceil(width * height / 4));
        for (let n = 0; n < width * height; n++) {
          const ink = (mask[n >> 2] >> (6 - 2 * (n & 3))) & 3;
          const col = Math.round(x) + left + n % width;
          const row = baseline + top + Math.floor(n / width);
          if (col < 0 || col >= canvas.width || row < 0 || row >= canvas.height) {
            if (!ink) continue;
            throw new Error('Clipped live sample');
          }
          const pos = 4 * (row * canvas.width + col);
          data.data.set([23, 24, 28, Math.max(data.data[pos + 3], ink * 85)], pos);
        }
        x += px * engine.spacing(face, flags, px, cp, codes[i + 1] || 0) / 1000;
      }
    };
    function draw() {
      const flags = Number(bold.checked) + 2 * Number(italic.checked);
      const scale = smooth.checked ? 3 : 1;
      canvas.width = 400 * scale;
      canvas.height = 90 * scale;
      const data = ctx.createImageData(canvas.width, canvas.height);
      line(data, 'The first light', 42, 37, flags, scale);
      line(data, 'Aa  123  Ω  Ж  書  한글', 27, 79, flags, scale);
      if (smooth.checked) antialias(data);
      ctx.putImageData(data, 0, 0);
      canvas.setAttribute('aria-label', family.selectedOptions[0].text + ', ' +
        ['Regular', 'Bold', 'Italic', 'Bold Italic'][flags] + '. The first light. Aa 123 Ω Ж 書 한글.');
      canvas.dataset.family = family.value;
      canvas.dataset.flags = flags;
    }
    draw();
    for (const input of [family, bold, italic, smooth]) input.addEventListener('change', draw);
  } catch (err) {
    unavailable();
    console.error(err);
  }
})();
