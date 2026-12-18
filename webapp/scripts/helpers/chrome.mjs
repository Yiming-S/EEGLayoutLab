// The WebGL backend the browser checks give Chrome. EEG_BROWSER_ANGLE names an ANGLE backend: `swiftshader`, the default,
// renders on the CPU, so it needs no GPU and draws alike on every machine; `metal` (macOS), `vulkan` or `gl` use the
// machine's GPU where Chrome offers one. EEG_BROWSER_EXECUTABLE chooses the browser itself.

export function angleBackend(env = process.env) {
  const backend = (env.EEG_BROWSER_ANGLE || 'swiftshader').trim();
  if (!/^[a-z][a-z0-9-]*$/.test(backend)) throw new Error(`EEG_BROWSER_ANGLE names no ANGLE backend: ${JSON.stringify(backend)}`);
  return backend;
}

/** The launch arguments of the chosen backend. */
export function chromeArgs(env = process.env) {
  const backend = angleBackend(env);
  return backend === 'swiftshader' ? ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] : [`--use-angle=${backend}`];
}

/** The renderer a page's WebGL reports (WEBGL_debug_renderer_info), or null without WebGL. */
export function webglRenderer(page) {
  return page.evaluate(() => {
    const gl = document.createElement('canvas').getContext('webgl');
    if (!gl) return null;
    const info = gl.getExtension('WEBGL_debug_renderer_info');
    const renderer = gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER);
    gl.getExtension('WEBGL_lose_context')?.loseContext();
    return renderer;
  });
}
