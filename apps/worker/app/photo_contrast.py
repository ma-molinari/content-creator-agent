"""Sample the rendered backdrop and protect text that lacks contrast."""

# The temporary spans isolate text nodes, so a corrective background does not
# replace a photograph applied to a parent container.
PREPARE_TEXT_SAMPLING_JS = r"""() => {
  const nodes = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode, parent = node.parentElement;
    if (!node.textContent.trim() || !parent || ['STYLE', 'SCRIPT', 'NOSCRIPT'].includes(parent.tagName)) continue;
    const cs = getComputedStyle(parent);
    if (cs.display === 'none' || cs.visibility !== 'visible' || Number(cs.opacity) === 0) continue;
    const range = document.createRange(); range.selectNodeContents(node);
    const rects = [...range.getClientRects()].filter(r => r.width > 2 && r.height > 2)
      .map(r => ({x:r.x, y:r.y, width:r.width, height:r.height}));
    if (!rects.length) continue;
    const color = cs.color.match(/rgba?\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+)/);
    if (!color) continue;
    nodes.push({node, rects, color:color.slice(1,4).map(Number), size:parseFloat(cs.fontSize), weight:parseInt(cs.fontWeight,10) || 400});
    if (nodes.length >= 300) break;
  }
  window.__contrastSamples = nodes.map((item, index) => {
    const span = document.createElement('span');
    span.setAttribute('data-pipeline-sample', String(index));
    item.node.parentNode.insertBefore(span, item.node); span.appendChild(item.node);
    return {...item, node:undefined, span};
  });
  const style = document.createElement('style'); style.id = '__pipeline_sampling';
  style.textContent = '[data-pipeline-sample]{color:transparent!important;-webkit-text-fill-color:transparent!important;text-shadow:none!important}';
  document.head.appendChild(style);
  return nodes.length;
}"""

APPLY_TEXT_SAMPLING_JS = r"""async (dataUrl) => {
  const samples = window.__contrastSamples || [];
  try {
    const image = new Image(); image.src = dataUrl; await image.decode();
    const canvas = document.createElement('canvas'); canvas.width=image.naturalWidth; canvas.height=image.naturalHeight;
    const ctx=canvas.getContext('2d', {willReadFrequently:true}); ctx.drawImage(image,0,0);
    const lum = rgb => rgb.map(v => {v/=255; return v <= 0.04045 ? v/12.92 : Math.pow((v+0.055)/1.055,2.4)}).reduce((n,v,i)=>n+v*[0.2126,0.7152,0.0722][i],0);
    const ratio = (a,b) => (Math.max(a,b)+0.05)/(Math.min(a,b)+0.05);
    let fixed = 0;
    for (const item of samples) {
      const foreground = lum(item.color), threshold = item.size >= 24 || (item.size >= 18.67 && item.weight >= 700) ? 3 : 4.5;
      let failed = false, count = 0, whiteMin = Infinity, blackMin = Infinity;
      for (const r of item.rects) {
        for (const x of [0.1,0.3,0.5,0.7,0.9]) for (const y of [0.2,0.5,0.8]) {
          const px=Math.floor((r.x+r.width*x)*image.naturalWidth/innerWidth), py=Math.floor((r.y+r.height*y)*image.naturalHeight/innerHeight);
          if (px<0 || py<0 || px>=canvas.width || py>=canvas.height) continue;
          const pixel=ctx.getImageData(px,py,1,1).data; count++;
          const background = lum([pixel[0],pixel[1],pixel[2]]);
          if (ratio(foreground,background) < threshold) failed=true;
          whiteMin=Math.min(whiteMin,ratio(1,background)); blackMin=Math.min(blackMin,ratio(0,background));
        }
      }
      if (failed && count) {
        const light = whiteMin >= threshold ? true : blackMin >= threshold ? false : foreground > 0.4;
        item.span.style.setProperty('color', light ? '#fff' : '#000', 'important');
        item.span.style.setProperty('-webkit-text-fill-color', light ? '#fff' : '#000', 'important');
        if (whiteMin < threshold && blackMin < threshold) {
          item.span.style.setProperty('background', light ? '#000' : '#fff', 'important');
          item.span.style.setProperty('box-decoration-break', 'clone');
        }
        item.span.setAttribute('data-photo-contrast-fix', '');
        fixed++;
      } else {
        item.span.replaceWith(...item.span.childNodes);
      }
    }
    return fixed;
  } finally {
    document.getElementById('__pipeline_sampling')?.remove();
    for (const item of samples) if (item.span.isConnected && !item.span.hasAttribute('data-photo-contrast-fix')) item.span.replaceWith(...item.span.childNodes);
    delete window.__contrastSamples;
  }
}"""
