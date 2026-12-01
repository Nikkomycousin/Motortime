// Trasforma le schede HTML di build/social/ in immagini PNG dentro social/ (usato dal workflow Instagram).
// Le schede che finiscono in -reel.html diventano video MP4 verticali (Reel): le animazioni CSS
// vengono fermate fotogramma per fotogramma e montate con ffmpeg.
// Musica: se esiste tools/reel_audio.mp3 (o .m4a/.wav) viene usata come sottofondo, altrimenti traccia muta.
const {chromium} = require('playwright');
const fs = require('fs'), path = require('path');
const {spawn} = require('child_process');

const FPS = 30, SECONDS = 9;

function audioArgs() {
  for (const ext of ['mp3', 'm4a', 'wav']) {
    const a = path.join(__dirname, 'reel_audio.' + ext);
    if (fs.existsSync(a)) return ['-i', a, '-af', `afade=t=out:st=${SECONDS - 1.5}:d=1.5`];
  }
  return ['-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=stereo'];
}

async function reel(browser, file, out) {
  const p = await browser.newPage({viewport: {width: 1080, height: 1920}});
  await p.goto('file://' + file);
  await p.evaluate(() => document.fonts.ready);
  await p.waitForTimeout(300);
  const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(FPS), '-i', '-',
    ...audioArgs(), '-map', '0:v', '-map', '1:a', '-t', String(SECONDS),
    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', '-r', String(FPS),
    '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', '-shortest', out], {stdio: ['pipe', 'inherit', 'inherit']});
  const done = new Promise((ok, ko) => ff.on('close', c => c === 0 ? ok() : ko(new Error('ffmpeg ' + c))));
  for (let i = 0; i < FPS * SECONDS; i++) {
    await p.evaluate(t => document.getAnimations().forEach(a => { a.pause(); a.currentTime = t; }), i * 1000 / FPS);
    const buf = await p.screenshot({type: 'jpeg', quality: 92});
    if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
  }
  ff.stdin.end();
  await done;
  await p.close();
}

(async () => {
  const src = path.resolve(process.argv[2] || 'build/social'), out = path.resolve(process.argv[3] || 'social');
  fs.mkdirSync(out, {recursive: true});
  const b = await chromium.launch();
  for (const f of fs.readdirSync(src).filter(x => x.endsWith('.html'))) {
    if (f.endsWith('-reel.html')) {
      try {
        await reel(b, path.join(src, f), path.join(out, f.replace(/\.html$/, '.mp4')));
        console.log('video:', f.replace(/\.html$/, '.mp4'));
      } catch (e) {
        console.error('video non creato:', f, e.message);  // il post esce comunque come immagine
      }
      continue;
    }
    const h = f.endsWith('-story.html') ? 1920 : 1350;
    const p = await b.newPage({viewport: {width: 1080, height: h}});
    await p.goto('file://' + path.join(src, f));
    await p.waitForTimeout(500);
    await p.screenshot({path: path.join(out, f.replace(/\.html$/, '.png'))});
    await p.close();
    console.log('immagine:', f.replace(/\.html$/, '.png'));
  }
  await b.close();
})();
