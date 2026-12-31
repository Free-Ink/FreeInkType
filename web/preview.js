// Native vector paths survive serialization and remain sharp before WASM loads.
() => {
  const fonts = readingFonts().map(({family, weight, data, style}) =>
    [family.replace('FreeInk', 'Preview'), weight, data.toBase64(), style]);
  return [document.querySelector('header').outerHTML, document.querySelector('.hero').outerHTML, fonts];
}
