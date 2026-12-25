// 收集：在天黑之前找齐所有水晶，躲开石卫士。
const CRYSTALS = 12;          // 水晶数量 [4..30]
const DAYLIGHT = 150;         // 天黑前有多少秒 [40..400]
const WARDENS = 5;            // 石卫士数量 [0..12]
const WARDEN_SPEED = 5.2;     // 石卫士追人的速度 [2..9]
const SPEED = 7.5;            // 主角的速度 [4..12]
const JUMP = 8;               // 跳多高 [4..14]
const HERO_COLOR = '#c44b3a'; // 主角衣服的颜色
const CRYSTAL_COLOR = '#7fe6ff'; // 水晶的颜色
const TEXT_CRYSTAL = '水晶';  // 文字：要找的东西叫什么
const TEXT_LEFT = '还差 {n} 颗'; // 文字：找到一颗时
const TEXT_TIME = '天黑还有 {n} 秒'; // 文字：剩下的时间
const TEXT_WIN = '你找到了所有水晶'; // 文字：赢了
const TEXT_CAUGHT = '被石卫士抓住了'; // 文字：被抓住
const TEXT_DARK = '天黑了';   // 文字：时间到了
const TEXT_SECONDS = ' 秒';   // 文字：成绩的单位

G.sky({ top: '#3a6fc0', horizon: '#f2d7b0', below: '#7d7464', sunHeight: 36, sunTurn: 40, sun: '#ffe6c4', sunPower: 3.2, ambient: '#90a7cf', fogAmount: .006 });

const hills = (x, z) => {
  const edge = Math.max(0, Math.hypot(x, z) - 60) * .35;   // the valley rises at its rim, so that nobody walks out of it
  return G.noise(x * .035, z * .035, 1.3) * 5 + G.noise(x * .12, z * .12, 4.2) * .9 + edge;
};
G.ground({
  size: 220, cells: 130, height: hills,
  tint: (x, z, y, slope) => (slope > .13 ? '#7c7468' : y > 5 ? '#8a9a58' : y < -2 ? '#4f7e45' : '#65914a'),
});
const place = (x, z, lift = 0) => [x, hills(x, z) + lift, z];

// pines of three tiers, and a few broad trees between them
for (let i = 0; i < 58; i++) {
  const x = G.random(-58, 58), z = G.random(-58, 58);
  if (Math.hypot(x, z) < 8) continue;
  const tall = G.random(3.4, 6), turn = G.random(0, 90);
  G.cylinder({ at: place(x, z, tall * .16), size: [.4, tall * .4, .4], color: '#5b4231', solid: true });
  if (i % 4) {
    G.cone({ at: place(x, z, tall * .52), size: [tall * .62, tall * .5, tall * .62], turn, color: '#2c5937' });
    G.cone({ at: place(x, z, tall * .78), size: [tall * .48, tall * .44, tall * .48], turn, color: '#35693f' });
    G.cone({ at: place(x, z, tall), size: [tall * .32, tall * .38, tall * .32], turn, color: '#417a48' });
  } else {
    G.ball({ at: place(x, z, tall * .62), size: [tall * .68, tall * .58, tall * .68], color: '#5d8f3f', rough: .95 });
    G.ball({ at: place(x + tall * .18, z, tall * .82), size: tall * .42, color: '#6da049', rough: .95 });
  }
}
for (let i = 0; i < 26; i++) {
  const s = G.random(1, 2.8);
  G.box({ at: place(G.random(-55, 55), G.random(-55, 55), s * .3), size: [s, s * .8, s * 1.1], rot: [G.random(-14, 14), G.random(0, 360), G.random(-14, 14)], color: '#807a70', solid: true });
}

const hero = G.box({ at: place(0, 0), size: .01 });
hero.visible = false;
G.figure({ of: hero, shirt: HERO_COLOR, hat: '#e0c48a' });
G.walker(hero, { speed: SPEED, jump: JUMP });
G.follow(hero, { distance: 8, height: 1.5, pitch: 20, lock: true });
G.minimap({ crystal: '#1ea7e0', warden: '#d2452f' }, 62);

for (let i = 0; i < CRYSTALS; i++) {
  const a = i / CRYSTALS * Math.PI * 2 + G.random(-.2, .2), r = G.random(14, 50);
  const c = G.cone({ at: place(Math.cos(a) * r, Math.sin(a) * r, 1.3), size: [.7, 1, .7], color: CRYSTAL_COLOR, emit: CRYSTAL_COLOR, glow: .5, rough: .15, tag: 'crystal' });
  const under = G.cone({ at: c.pos, size: [.7, 1, .7], rot: [180, 0, 0], color: CRYSTAL_COLOR, emit: CRYSTAL_COLOR, glow: .3, rough: .15 });
  c.base = c.pos[1];
  c.under = under;
}

// the wardens wander, and come for you when you are close
for (let i = 0; i < WARDENS; i++) {
  const a = i / WARDENS * Math.PI * 2 + .3;
  const w = G.box({ at: place(Math.cos(a) * 34, Math.sin(a) * 34), size: .01, tag: 'warden' });
  w.visible = false;
  w.way = G.random(0, Math.PI * 2);
  G.figure({ of: w, tall: 2.6, shirt: '#6d6a73', pants: '#55525b', skin: '#7d7984', hair: '#55525b', shoes: '#3b3941' });
  w.eye = G.ball({ size: [.34, .12, .2], color: '#ff5a2e', emit: '#ff5a2e', glow: 2.4 });
}

const say = (text, n) => text.replace('{n}', n);
let found = 0, daylight = DAYLIGHT, warned = 0;
G.show('crystals', `${TEXT_CRYSTAL} 0 / ${CRYSTALS}`);

G.update((dt) => {
  const p = hero.pos;
  daylight -= dt;
  G.show('time', say(TEXT_TIME, Math.max(0, Math.ceil(daylight))));
  G.watch('crystals', found);
  G.watch('daylight', Math.round(daylight));
  if (daylight < 10 && Math.ceil(daylight) !== warned) {
    warned = Math.ceil(daylight);
    G.tone('warn', .6);
  }
  for (const c of G.all('crystal')) {
    c.rot[1] += 70 * dt;
    c.pos[1] = c.base + Math.sin(G.time * 2 + c.base) * .18;
    c.under.pos = [c.pos[0], c.pos[1] - 1, c.pos[2]];
    c.under.rot = [180, -c.rot[1], 0];
    if (G.near(c, [p[0], p[1] + 1, p[2]], 1.7)) {
      G.burst(c.pos, { color: CRYSTAL_COLOR });
      c.under.remove();
      c.remove();
      found += 1;
      G.tone('coin');
      G.show('crystals', `${TEXT_CRYSTAL} ${found} / ${CRYSTALS}`);
      if (found < CRYSTALS) G.message(say(TEXT_LEFT, CRYSTALS - found), 1.2);
    }
  }
  for (const w of G.all('warden')) {
    const d = G.V.dist(w.pos, p);
    if (d < 16) w.way = Math.atan2(p[0] - w.pos[0], p[2] - w.pos[2]);
    else if (Math.hypot(w.pos[0], w.pos[2]) > 54) w.way = Math.atan2(-w.pos[0], -w.pos[2]);
    else if (G.random() < .01) w.way += G.random(-1.2, 1.2);
    const speed = d < 16 ? WARDEN_SPEED : 2;
    w.pos[0] += Math.sin(w.way) * speed * dt;
    w.pos[2] += Math.cos(w.way) * speed * dt;
    w.pos[1] = hills(w.pos[0], w.pos[2]);
    w.rot[1] = w.way * 180 / Math.PI;
    w.eye.pos = [w.pos[0] + Math.sin(w.way) * .2, w.pos[1] + 2.62, w.pos[2] + Math.cos(w.way) * .2];
    w.eye.rot = [0, w.rot[1], 0];
    if (d < 1.5) G.end(TEXT_CAUGHT, { win: false });
  }
  if (found === CRYSTALS) G.end(TEXT_WIN, { win: true, score: Math.round(DAYLIGHT - daylight), unit: TEXT_SECONDS, less: true });
  else if (daylight <= 0) G.end(TEXT_DARK, { win: false });
});
