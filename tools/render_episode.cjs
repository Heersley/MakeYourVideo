// Internal runner. episode.py checks the human gate before creating this plan.
const fs = require('node:fs/promises');
const fsSync = require('node:fs');
const path = require('node:path');
const net = require('node:net');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {pathToFileURL} = require('node:url');
const {performance} = require('node:perf_hooks');


function encoderArgs(plan) {
  const cfg = plan.renderConfig;
  for (const key of ['encoder','profile','level','pixFmt','colorSpace','crf','preset','gop','movflags']) {
    if (cfg?.[key] == null) throw Error('Missing renderConfig.' + key);
  }
  return ['-nostdin', '-hide_banner', '-loglevel', 'error', '-n',
    '-f', 'image2pipe', '-c:v', 'png', '-framerate', String(plan.fps), '-i', 'pipe:0',
    '-vf', 'scale=out_color_matrix='+cfg.colorSpace+':out_range=tv', '-c:v', cfg.encoder,
    '-profile:v', cfg.profile, '-level:v', cfg.level, '-pix_fmt', cfg.pixFmt,
    '-colorspace', cfg.colorSpace, '-color_primaries', cfg.colorSpace, '-color_trc', cfg.colorSpace,
    '-crf', String(cfg.crf), '-preset', cfg.preset, '-g', String(cfg.gop), '-movflags', cfg.movflags,
    '-metadata', 'comment=AI-assisted scientific animation', path.join(plan.work, 'picture.mp4')];
}


function probeLoopback(timeout = 200) {
  return new Promise(resolve => {
    const server = net.createServer();
    let settled = false;
    const finish = (ok, error) => {
      if (settled) return;
      settled = true;
      try {server.close();} catch {}
      resolve({ok, error});
    };
    server.once('error', error => finish(false, String(error.code || error.message)));
    server.listen(0, '127.0.0.1', () => {
      const socket = net.connect({host: '127.0.0.1', port: server.address().port});
      socket.once('connect', () => {socket.destroy(); finish(true, null);});
      socket.once('error', error => finish(false, String(error.code || error.message)));
    });
    setTimeout(() => finish(false, 'ETIMEDOUT'), timeout);
  });
}


function findChrome() {
  // Explicit override first, then Remotion's lightweight bundled headless shell
  // (faster startup, lower RAM, matches the Remotion runtime), then system Chrome/Edge.
  let bundledHeadless = null;
  try {
    const remotionNodeModules = path.resolve(require.resolve('@remotion/renderer/package.json'), '../../..');
    bundledHeadless = path.join(
      remotionNodeModules,
      '.remotion/chrome-headless-shell/win64/chrome-headless-shell-win64/chrome-headless-shell.exe'
    );
  } catch {}
  const candidates = [process.env.VIBE_CHROME,
    bundledHeadless,
    path.join(path.resolve(__dirname, '..'), 'node_modules/.remotion/chrome-headless-shell/win64/chrome-headless-shell-win64/chrome-headless-shell.exe'),
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    path.join(process.env.LOCALAPPDATA || '', 'Google/Chrome/Application/chrome.exe')];
  for (const candidate of candidates) {
    if (candidate && fsSync.existsSync(candidate)) return candidate;
  }
  throw Error('No Chrome/Edge found for cdp-pipe; set VIBE_CHROME');
}


// Chrome fires its Crashpad handler before the first CDP packet. In a restricted
// desktop sandbox that handler cannot write %LOCALAPPDATA%/%TEMP% and the whole
// browser dies with exit 4294930433 (-36863) before any page loads. Every
// writable location is therefore redirected into the run directory, and the
// crash reporter is disabled outright.
const CHROME_SANDBOX_ENV = ['LOCALAPPDATA', 'APPDATA', 'TEMP', 'TMP', 'XDG_CONFIG_HOME', 'XDG_CACHE_HOME'];

async function prepareChromeTemp(plan, workerTag = null) {
  const root = workerTag ? path.join(plan.work, 'chrome_tmp', workerTag) : path.join(plan.work, 'chrome_tmp');
  const dirs = {local: path.join(root, 'local'), roaming: path.join(root, 'roaming'),
    temp: path.join(root, 'tmp'), config: path.join(root, 'config'),
    cache: path.join(root, 'cache'), profile: path.join(root, 'profile'),
    crash: path.join(root, 'crash')};
  for (const dir of Object.values(dirs)) await fs.mkdir(dir, {recursive: true});
  const env = {...process.env, LOCALAPPDATA: dirs.local, APPDATA: dirs.roaming,
    TEMP: dirs.temp, TMP: dirs.temp, XDG_CONFIG_HOME: dirs.config, XDG_CACHE_HOME: dirs.cache};
  return {root, dirs, env};
}

function chromeArgs(dirs) {
  // Keep GPU compositing enabled with deterministic CPU Skia rasterization:
  // pure software compositing (--disable-gpu) can shift 256px tile seams under
  // CSS camera transforms, while --disable-gpu-rasterization eliminates tile
  // drift and matches headless-shell's Remotion flags. VIBE_DISABLE_GPU=1 is
  // retained as an explicit escape hatch for GPU-less environments.
  const gpuFlags = process.env.VIBE_DISABLE_GPU === '1'
    ? ['--disable-gpu']
    : ['--disable-skia-graphite', '--disable-gpu-rasterization', '--ignore-gpu-blocklist'];
  return ['--headless', '--no-sandbox', '--disable-crash-reporter-for-testing', '--disable-breakpad',
    '--no-crash-upload', '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--disable-extensions', '--allow-file-access-from-files',
    ...gpuFlags,
    '--font-render-hinting=none', '--force-color-profile=srgb',
    '--hide-scrollbars', '--mute-audio',
    '--user-data-dir=' + dirs.profile, '--crash-dumps-dir=' + dirs.crash,
    '--remote-debugging-pipe', 'about:blank'];
}


class PipeCDP {
  constructor(child, launch = () => null) {
    this.child = child;
    this.buffer = Buffer.alloc(0);
    this.nextId = 0;
    this.pending = new Map();
    this.launch = launch;
    this.failure = null;
    child.stdio[4].on('data', chunk => this.onData(chunk));
    child.stdio[3].on('error', error => this.abort(this.exitError(error?.message || error)));
    child.on('error', error => this.abort(this.exitError(error?.message || error)));
    child.on('exit', code => this.abort(this.exitError(code)));
  }

  // The real code plus the captured stderr tail, never a bare "exited null".
  exitError(code) {
    const info = this.launch() || {};
    const tail = String(info.stderrTail || '').trim().slice(-800);
    const suffix = code === null || code === undefined ? '' : ' ' + code;
    return Error('Chrome exited' + suffix + (tail ? ' | stderr: ' + tail : '') +
      ' | see chrome-launch.json and chrome-stderr.log in the run directory');
  }

  abort(error) {
    if (!this.failure) this.failure = error;
    for (const task of this.pending.values()) {
      clearTimeout(task.timer);
      task.reject(this.failure);
    }
    this.pending.clear();
  }

  onData(chunk) {
    this.buffer = Buffer.concat([this.buffer, chunk]);
    for (;;) {
      const end = this.buffer.indexOf(0);
      if (end < 0) return;
      const text = this.buffer.subarray(0, end).toString('utf8');
      this.buffer = this.buffer.subarray(end + 1);
      let message;
      try {message = JSON.parse(text);} catch {continue;}
      if (message.id && this.pending.has(message.id)) {
        const task = this.pending.get(message.id);
        this.pending.delete(message.id);
        clearTimeout(task.timer);
        if (message.error) task.reject(Error(message.error.message || 'CDP error'));
        else task.resolve(message.result);
      }
    }
  }

  send(method, params = {}, sessionId) {
    if (this.failure) return Promise.reject(this.failure);
    const id = ++this.nextId;
    const payload = {id, method, params};
    if (sessionId) payload.sessionId = sessionId;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(Error('CDP timeout: ' + method));
      }, 60000);
      this.pending.set(id, {resolve, reject, timer});
      this.child.stdio[3].write(JSON.stringify(payload) + '\0');
    });
  }
}


const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

// The exit record is the durable trace of Chrome's real code, so the runner
// waits for it instead of letting the event loop drain first.
function waitExit(child, settled, timeout = 3000) {
  return new Promise(resolve => {
    if (settled()) return resolve();
    const timer = setTimeout(resolve, timeout);
    child.once('exit', () => {clearTimeout(timer); resolve();});
  });
}

async function evaluate(cdp, sessionId, expression) {
  const {result, exceptionDetails} = await cdp.send('Runtime.evaluate',
    {expression, returnByValue: true, awaitPromise: true}, sessionId);
  if (exceptionDetails) throw Error(exceptionDetails.exception?.description || exceptionDetails.text);
  return result.value;
}

async function waitReady(cdp, sessionId, timeout = 90000) {
  const start = Date.now();
  while (Date.now() - start < timeout) {
    const error = await evaluate(cdp, sessionId,
      'window.remotion_cancelledError || document.documentElement.getAttribute("data-pipe-error")');
    if (error) throw Error('Pipe page error: ' + error);
    if (await evaluate(cdp, sessionId,
      'window.remotion_renderReady === true && document.fonts.status === "loaded"')) return;
    await sleep(20);
  }
  throw Error('Timed out waiting for the composition');
}

// Single-roundtrip frame seek: remotion_setFrame() synchronously calls
// delayRender() which sets window.remotion_renderReady = false until React
// commits and all delayRender handles resolve. Waiting for renderReady +
// document.fonts.ready + requestAnimationFrame eliminates the old 80ms/frame
// polling spin while staying race-free.
async function seek(cdp, sessionId, frame, composition) {
  const expr = `(new Promise((resolve, reject) => {
    const deadline = Date.now() + 30000;
    try {
      window.remotion_setFrame(${frame}, ${JSON.stringify(composition)}, 0);
    } catch (e) {
      return reject(e);
    }
    const check = () => {
      const err = window.remotion_cancelledError || document.documentElement.getAttribute("data-pipe-error");
      if (err) return reject(new Error(String(err)));
      if (window.remotion_renderReady === true) {
        Promise.resolve(document.fonts.ready).then(() => requestAnimationFrame(() => resolve(true)), reject);
        return;
      }
      if (Date.now() > deadline) return reject(new Error("Frame ${frame} did not settle"));
      setTimeout(check, 2);
    };
    queueMicrotask(check);
  }))`;
  await evaluate(cdp, sessionId, expr);
}

async function writeHarness(plan, serveUrl) {
  const index = await fs.readFile(path.join(serveUrl, 'index.html'), 'utf8');
  const assetRoot = path.join(serveUrl, 'public');
  const entries = fsSync.existsSync(assetRoot)
    ? await fs.readdir(assetRoot, {recursive: true, withFileTypes: true}) : [];
  const localAssets = await Promise.all(entries.filter(item => item.isFile()).map(async item => {
    const file = path.join(item.parentPath, item.name);
    const stat = await fs.stat(file);
    return {name: path.relative(assetRoot, file).split(path.sep).join('/'),
      src: pathToFileURL(file).href, size: stat.size, lastModified: stat.mtimeMs};
  }));
  const prelude = `<script>
window.remotion_inputProps = ${JSON.stringify(JSON.stringify(plan.inputProps)).replaceAll('<', '\\u003c')};
window.remotion_puppeteerTimeout = 90000;
window.process ??= {};
window.process.env ??= {};
window.process.env.NODE_ENV = 'production';
window.remotion_initialFrame = 0;
window.remotion_attempt = 0;
window.remotion_videoEnabled = true;
window.remotion_audioEnabled = false;
window.remotion_logLevel = 'error';
window.remotion_staticFiles = ${JSON.stringify(localAssets).replaceAll('<', '\\u003c')};
window.addEventListener('error', e => document.documentElement.setAttribute('data-pipe-error', String(e.message)));
window.addEventListener('unhandledrejection', e => document.documentElement.setAttribute('data-pipe-error', String(e.reason)));
</script>`;
  let html = index.replace(
    'window.remotion_staticBase = new URL("./public", window.location.href).pathname;',
    'window.remotion_staticBase = new URL("./public", window.location.href).href;');
  const marker = '<script src="./bundle.js"></script>';
  if (!html.includes(marker)) throw Error('Unexpected Remotion bundle markup');
  html = html.replace(marker, prelude + marker);
  const file = path.join(serveUrl, 'pipe-harness.html');
  await fs.writeFile(file, html);
  return file;
}


async function startPipeWorker(plan, harness, chrome, index, totalWorkers) {
  const tag = totalWorkers > 1 && index > 0 ? 'w' + index : null;
  const sandbox = await prepareChromeTemp(plan, tag);
  const launch = {executable: chrome, args: chromeArgs(sandbox.dirs), startedAt: new Date().toISOString(),
    tempRoot: sandbox.root, sandboxEnv: Object.fromEntries(CHROME_SANDBOX_ENV.map(key => [key, sandbox.env[key]])),
    exitCode: null, signal: null, spawnError: null, stderrTail: ''};
  const suffix = index === 0 ? '' : '-w' + index;
  const launchFile = path.join(plan.work, 'chrome-launch' + suffix + '.json');
  const stderrFile = path.join(plan.work, 'chrome-stderr' + suffix + '.log');
  const record = () => {
    try {fsSync.writeFileSync(launchFile, JSON.stringify(launch, null, 2));} catch {}
  };
  fsSync.writeFileSync(stderrFile, '');
  record();
  const child = spawn(chrome, launch.args, {stdio: ['ignore', 'ignore', 'pipe', 'pipe', 'pipe'],
    env: sandbox.env, cwd: plan.work, windowsHide: true});
  child.stderr.setEncoding('utf8');
  child.stderr.on('data', text => {
    launch.stderrTail = (launch.stderrTail + text).slice(-8192);
    try {fsSync.appendFileSync(stderrFile, text);} catch {}
  });
  child.on('error', error => {
    launch.spawnError = String(error?.message || error);
    launch.exitCode = launch.exitCode ?? -1;
    launch.endedAt = launch.endedAt || new Date().toISOString();
    record();
  });
  child.on('exit', (code, signal) => {
    launch.exitCode = code;
    launch.signal = signal;
    launch.endedAt = new Date().toISOString();
    record();
  });
  const cdp = new PipeCDP(child, () => launch);
  const close = async () => {
    try {await cdp.send('Browser.close');} catch {}
    await waitExit(child, () => Boolean(launch.endedAt));
    if (!launch.endedAt) {
      try {child.kill();} catch {}
      await waitExit(child, () => Boolean(launch.endedAt), 5000);
    }
  };
  try {
    const {targetInfos} = await cdp.send('Target.getTargets');
    const page = targetInfos.find(target => target.type === 'page') ||
      {targetId: (await cdp.send('Target.createTarget', {url: 'about:blank'})).targetId};
    const {sessionId} = await cdp.send('Target.attachToTarget',
      {targetId: page.targetId, flatten: true});
    await cdp.send('Page.enable', {}, sessionId);
    await cdp.send('Runtime.enable', {}, sessionId);
    await cdp.send('Emulation.setDeviceMetricsOverride', {width: plan.width, height: plan.height,
      deviceScaleFactor: plan.scale, mobile: false}, sessionId);
    const navigation = await cdp.send('Page.navigate', {url: pathToFileURL(harness).href}, sessionId);
    if (navigation.errorText) throw Error(navigation.errorText);
    const boot = Date.now();
    while (await evaluate(cdp, sessionId, 'typeof window.remotion_setBundleMode') !== 'function') {
      if (Date.now() - boot > 30000) {
        const info = await evaluate(cdp, sessionId,
          'JSON.stringify({error:document.documentElement.getAttribute("data-pipe-error"),' +
          'scripts:[...document.scripts].map(s=>s.src),ready:window.remotion_renderReady,' +
          'keys:Object.keys(window).filter(k=>k.indexOf("remotion_")===0).slice(0,12)})');
        throw Error('Remotion bundle did not expose setBundleMode: ' + info);
      }
      await sleep(20);
    }
    await evaluate(cdp, sessionId, 'window.remotion_setBundleMode(' + JSON.stringify({
      type: 'composition', compositionName: plan.composition,
      serializedResolvedPropsWithSchema: JSON.stringify(plan.inputProps),
      compositionDurationInFrames: plan.frames, compositionFps: plan.fps,
      compositionHeight: plan.height, compositionWidth: plan.width}) + ')');
    await waitReady(cdp, sessionId);
    return {index, cdp, sessionId, close, launch};
  } catch (error) {
    await close();
    throw error;
  }
}

async function withPipePool(plan, workerCount, usePool) {
  const {bundle} = require('@remotion/bundler');
  const serveUrl = await bundle({entryPoint: plan.entry, publicDir: plan.publicDir,
    outDir: path.join(plan.work, 'bundle')});
  const harness = await writeHarness(plan, serveUrl);
  const chrome = findChrome();
  const count = Math.max(1, workerCount || 1);
  const started = [];
  const results = await Promise.allSettled(
    Array.from({length: count}, (_, i) => startPipeWorker(plan, harness, chrome, i, count).then(w => {
      started.push(w);
      return w;
    }))
  );
  const rejected = results.find(item => item.status === 'rejected');
  if (rejected) {
    await Promise.allSettled(started.map(w => w.close()));
    throw rejected.reason;
  }
  const pool = results.map(item => item.value);
  try {
    return await usePool(pool);
  } finally {
    await Promise.allSettled(pool.map(w => w.close()));
  }
}

async function withPipePage(plan, usePage) {
  return withPipePool(plan, 1, ([worker]) => usePage(worker.cdp, worker.sessionId));
}


async function capture(cdp, sessionId) {
  const shot = await cdp.send('Page.captureScreenshot',
    {format: 'png', fromSurface: true, captureBeyondViewport: false, optimizeForSpeed: true}, sessionId);
  return Buffer.from(shot.data, 'base64');
}


// Deadlock-free sliding-window ordered pipe feeding one continuous FFmpeg
// process in exact frame order (0 .. totalFrames-1). Any frame inside the
// active window [next, next + windowSize) is accepted immediately without
// blocking, strictly bounding memory to <= windowSize PNGs (~20-35 MB at 2K)
// while guaranteeing the producer of `next` can never stall.
function createOrderedPipe(ffmpeg, totalFrames, samples, workDir, expectedDims, windowSize = 32, onAbort = null) {
  let next = 0;
  const waiting = new Map();
  let draining = false;
  let failure = null;
  const pressureWaiters = [];
  let finishWaiter = null;
  const startTime = performance.now();
  let lastLog = startTime;

  const wakeEligible = () => {
    for (let i = pressureWaiters.length - 1; i >= 0; i--) {
      if (pressureWaiters[i].frame < next + windowSize) {
        const item = pressureWaiters.splice(i, 1)[0];
        item.resolve();
      }
    }
  };

  const abort = error => {
    if (failure) return;
    failure = error;
    while (pressureWaiters.length) pressureWaiters.shift().reject(error);
    if (finishWaiter) {
      const w = finishWaiter;
      finishWaiter = null;
      w.reject(error);
    }
    if (onAbort) {
      try {onAbort(error);} catch {}
    }
  };
  ffmpeg.stdin.on('error', abort);
  ffmpeg.on('error', abort);
  ffmpeg.on('exit', code => {if (code !== 0) abort(Error('FFmpeg exited: ' + code));});

  function maybeLogProgress() {
    if (totalFrames < 60) return;
    const now = performance.now();
    if (now - lastLog < 5000) return;
    lastLog = now;
    const elapsedSec = (now - startTime) / 1000;
    const fps = next / Math.max(elapsedSec, 0.001);
    const pct = ((next / totalFrames) * 100).toFixed(1);
    const etaSec = (totalFrames - next) / Math.max(fps, 0.001);
    const eta = etaSec >= 60 ? (etaSec / 60).toFixed(1) + 'm' : Math.round(etaSec) + 's';
    console.error(`[render] ${next}/${totalFrames} (${pct}%) ${fps.toFixed(1)} fps ETA ${eta}`);
  }

  async function drain() {
    if (draining) return;
    draining = true;
    try {
      while (!failure && waiting.has(next)) {
        const frame = next;
        const buffer = waiting.get(frame);
        waiting.delete(frame);
        next++;
        wakeEligible();
        if (frame === 0 && expectedDims && (buffer.readUInt32BE(16) !== expectedDims[0] ||
            buffer.readUInt32BE(20) !== expectedDims[1])) {
          throw Error('Pipe frame ' + buffer.readUInt32BE(16) + 'x' + buffer.readUInt32BE(20) +
            ' != ' + expectedDims[0] + 'x' + expectedDims[1]);
        }
        if (samples.has(frame)) {
          await fs.writeFile(path.join(workDir, 'frame-' + frame + '.png'), buffer);
        }
        const ok = ffmpeg.stdin.write(buffer);
        if (!ok) {
          await new Promise((resolve, reject) => {
            const onDrain = () => {ffmpeg.stdin.off('error', onErr); resolve();};
            const onErr = err => {ffmpeg.stdin.off('drain', onDrain); reject(err);};
            ffmpeg.stdin.once('drain', onDrain);
            ffmpeg.stdin.once('error', onErr);
          });
        }
        maybeLogProgress();
      }
    } catch (error) {
      abort(error);
    } finally {
      draining = false;
      if (!failure && waiting.has(next)) {
        drain();
      } else if (finishWaiter && (failure || (waiting.size === 0 && next === totalFrames))) {
        const w = finishWaiter;
        finishWaiter = null;
        if (failure) w.reject(failure);
        else w.resolve();
      }
    }
  }

  return {
    get failed() {return Boolean(failure);},
    get error() {return failure;},
    get written() {return next;},
    abort,
    async push(frame, buffer) {
      if (failure) throw failure;
      while (!failure && frame >= next + windowSize) {
        await new Promise((resolve, reject) => pressureWaiters.push({frame, resolve, reject}));
      }
      if (failure) throw failure;
      waiting.set(frame, buffer);
      drain();
    },
    async end() {
      if (failure) throw failure;
      if (waiting.size > 0 || draining || next < totalFrames) {
        if (waiting.size > 0 || draining) {
          await new Promise((resolve, reject) => {
            finishWaiter = {resolve, reject};
            drain();
          });
        }
      }
      if (failure) throw failure;
      if (next !== totalFrames) throw Error('Incomplete frame stream: ' + next + '/' + totalFrames);
      ffmpeg.stdin.end();
      if (totalFrames >= 60) {
        const elapsedSec = (performance.now() - startTime) / 1000;
        console.error(`[render] done ${totalFrames} frames in ${elapsedSec.toFixed(1)}s (${(totalFrames / Math.max(elapsedSec, 0.001)).toFixed(1)} fps)`);
      }
    }
  };
}


async function renderCdp(plan, args, samples) {
  const workers = Math.max(1, Math.min(plan.concurrency || 1, plan.frames));
  if (plan.frames >= 60) {
    console.error(`[render] cdp-pipe starting ${workers} browser process(es) for ${plan.frames} frames`);
  }
  await withPipePool(plan, workers, async pool => {
    const ffmpeg = spawn(plan.ffmpeg, args, {stdio: ['pipe', 'ignore', 'inherit'], windowsHide: true});
    const finished = once(ffmpeg, 'close');
    finished.catch(() => {});
    const expected = [Math.round(plan.width * plan.scale), Math.round(plan.height * plan.scale)];
    const pipe = createOrderedPipe(ffmpeg, plan.frames, samples, plan.work, expected,
      Math.max(24, workers * 8), () => {if (ffmpeg.exitCode === null) ffmpeg.kill();});
    let nextFrame = 0;
    try {
      await Promise.all(pool.map(async worker => {
        while (!pipe.failed) {
          const frame = nextFrame++;
          if (frame >= plan.frames) return;
          await seek(worker.cdp, worker.sessionId, frame, plan.composition);
          const buffer = await capture(worker.cdp, worker.sessionId);
          await pipe.push(frame, buffer);
        }
      }));
      await pipe.end();
      const [code] = await finished;
      if (code !== 0 || pipe.failed) throw pipe.error || Error('FFmpeg exited: ' + code);
    } catch (error) {
      pipe.abort(error);
      throw error;
    } finally {
      if (ffmpeg.exitCode === null) ffmpeg.kill();
    }
  });
}


async function run(plan) {
  const {bundle} = require('@remotion/bundler');
  const {renderFrames, selectComposition, makeCancelSignal} = require('@remotion/renderer');
  const args = encoderArgs(plan);
  const serveUrl = await bundle({entryPoint:plan.entry, publicDir:plan.publicDir,
    outDir:path.join(plan.work, 'bundle')});
  const composition = await selectComposition({serveUrl, id:plan.composition, inputProps:plan.inputProps});
  for (const key of ['width','height','fps']) {
    if (composition[key] !== plan[key]) throw Error('Composition mismatch: ' + key);
  }
  if (composition.durationInFrames !== plan.frames) throw Error('Composition duration mismatch');
  const samples = new Set(plan.timeline?.frames || []);
  await fs.writeFile(path.join(plan.work, 'encoder.json'), JSON.stringify(args));
  const child = spawn(plan.ffmpeg, args, {stdio:['pipe','ignore','inherit'], windowsHide:true});
  const finished = once(child, 'close');
  finished.catch(() => {});
  const requested = Math.max(1, plan.concurrency || 1);
  // Single-browser renderFrames bottlenecks on one Chromium screenshot/PNG
  // encoder thread (~15 fps at 2K). Fanning out across independent Chromium
  // browser processes (striped in lockstep into one ordered FFmpeg pipe)
  // scales linearly to ~35-40 fps with zero segment-concatenation artifacts.
  const browsers = plan.frames < 16 ? 1 : Math.min(requested, plan.frames);
  const tabsPerBrowser = browsers === 1 ? requested : (browsers <= 4 ? 2 : 1);
  const chromiumOptions = process.env.VIBE_DISABLE_GPU === '1'
    ? {flags: {'disable-gpu': true}}
    : {flags: {'disable-gpu-rasterization': true}};
  const signals = Array.from({length: browsers}, () => makeCancelSignal());
  const pipe = createOrderedPipe(child, plan.frames, samples, plan.work, null,
    Math.max(24, browsers * tabsPerBrowser * 6), () => {
      for (const s of signals) {try {s.cancel();} catch {}}
      if (child.exitCode === null) child.kill();
    });
  if (plan.frames >= 60) {
    console.error(`[render] remotion starting ${browsers} browser process(es) x ${tabsPerBrowser} tab(s) for ${plan.frames} frames`);
  }
  try {
    if (browsers === 1) {
      await renderFrames({serveUrl, composition, inputProps:plan.inputProps, outputDir:null, imageFormat:'png',
        scale:plan.scale, concurrency:tabsPerBrowser, muted:true, chromiumOptions,
        cancelSignal:signals[0].cancelSignal, onStart:()=>{}, onFrameUpdate:()=>{},
        onFrameBuffer:async (buffer, frame) => {
          await pipe.push(frame, buffer);
        }});
    } else {
      const buckets = Array.from({length: browsers}, () => []);
      for (let frame = 0; frame < plan.frames; frame++) {
        buckets[frame % browsers].push(frame);
      }
      await Promise.all(buckets.map((frames, idx) => renderFrames({
        serveUrl, composition, inputProps:plan.inputProps, outputDir:null, imageFormat:'png',
        scale:plan.scale, concurrency:tabsPerBrowser, muted:true, frames, chromiumOptions,
        cancelSignal:signals[idx].cancelSignal, onStart:()=>{}, onFrameUpdate:()=>{},
        onFrameBuffer:async (buffer, frame) => {
          await pipe.push(frame, buffer);
        }})));
    }
    await pipe.end();
    const [code] = await finished;
    if (code !== 0 || pipe.failed) throw pipe.error || Error('Incomplete frame stream');
  } catch (error) {
    pipe.abort(error);
    throw error;
  } finally {
    pipe.abort(Error('Renderer stopped'));
    if (child.exitCode === null) child.kill();
  }
}


async function main() {
  const argv = process.argv.slice(2);
  const planPath = argv.find(item => !item.startsWith('--'));
  const index = argv.findIndex(item => item === '--transport' || item.startsWith('--transport='));
  let transport = null;
  if (index >= 0) {
    transport = argv[index].includes('=') ? argv[index].split('=')[1] : argv[index + 1];
  }
  const plan = JSON.parse(await fs.readFile(planPath, 'utf8'));
  const requested = transport || process.env.VIBE_RENDER_TRANSPORT || plan.transport || 'auto';
  const automatic = requested === 'auto';
  const args = encoderArgs(plan);
  const samples = new Set(plan.timeline?.frames || []);
  await fs.writeFile(path.join(plan.work, 'encoder.json'), JSON.stringify(args));
  let resolved = requested;
  if (automatic) {
    const probe = await probeLoopback();
    resolved = probe.ok ? 'remotion' : 'cdp-pipe';
    console.error('[render] loopback ' + (probe.ok ? 'ok' : 'blocked (' + probe.error + ')') +
      '; transport=' + resolved);
  }
  if (resolved === 'cdp-pipe') {
    await renderCdp(plan, args, samples);
    return;
  }
  try {
    await run(plan);
  } catch (error) {
    const code = String(error.code || '');
    if (!automatic || !/EACCES|EPERM/.test(code + ' ' + String(error.message))) throw error;
    console.error('[render] remotion blocked (' + code + '); falling back to cdp-pipe');
    await renderCdp(plan, args, samples);
  }
}

module.exports = {encoderArgs, probeLoopback, withPipePage, withPipePool, createOrderedPipe, evaluate, seek, capture};
if (require.main === module) {
  main().catch(error => {
    console.error(error);
    process.exitCode = 1;
  });
}
