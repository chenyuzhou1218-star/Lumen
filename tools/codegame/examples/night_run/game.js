// 跑酷：在夜里的公路上一直往前跑，左右换道，跳过矮的，躲开高的。
const START_SPEED = 13;       // 开始时跑多快 [8..25]
const FASTER = 0.22;          // 每秒快多少 [0..1]
const TOP_SPEED = 34;         // 最快跑多快 [15..60]
const CROWDED = 1;            // 障碍多密 [0.5..2]
const JUMP = 8.6;             // 跳多高 [6..12]
const HERO_COLOR = '#f0f0f2'; // 主角衣服的颜色
const LIGHT_COLOR = '#ff9a3d'; // 路灯的颜色
const TEXT_METERS = ' 米';    // 文字：距离的单位
const TEXT_COINS = '星星';    // 文字：吃的东西叫什么
const TEXT_LEFT = '左';       // 文字：向左的按钮
const TEXT_RIGHT = '右';      // 文字：向右的按钮
const TEXT_JUMP = '跳';       // 文字：跳的按钮
const TEXT_END = '撞上了';    // 文字：输了

G.sky({ top: '#0b1230', horizon: '#3b3f73', below: '#0e1020', sunHeight: 34, sunTurn: 210, sun: '#b9c5ff', sunPower: 2.3, ambient: '#7c86c6', fog: '#23264a', fogAmount: .014 });
const LANE = 2.5, FAR = 130;
G.camera.fov = 62;
G.shadowReach = 26;

// the road is ten slabs that go round and round; so are the lamps and the houses beside it
const again = [];
const round = (n, length, count) => { again.push({ n, whole: length * count }); return n; };
const field = G.box({ at: [0, -.72, -60], size: [220, .2, 260], color: '#141a2c', rough: 1 });
for (let i = 0; i < 10; i++) {
  round(G.box({ at: [0, -.3, -i * 16], size: [LANE * 3 + 1.6, .6, 16.02], color: i % 2 ? '#2b2e3d' : '#292c3a', rough: .92 }), 16, 10);
  for (const s of [-1, 1]) round(G.box({ at: [s * (LANE * 1.5 + .75), .02, -i * 16], size: [.16, .12, 16.02], color: '#e8e8ee', emit: '#8f93b0', glow: .35 }), 16, 10);
}
for (let i = 0; i < 40; i++) for (const s of [-.5, .5]) round(G.box({ at: [s * LANE, .012, -i * 4], size: [.09, .02, 1.7], color: '#c9cbe0', emit: '#7c80a4', glow: .3 }), 4, 40);
for (let i = 0; i < 8; i++) {
  const s = i % 2 ? 1 : -1, z = -i * 20;
  round(G.cylinder({ at: [s * 5.9, 2.6, z], size: [.14, 5.2, .14], color: '#4a4f66' }), 20, 8);
  round(G.box({ at: [s * 5.1, 5.15, z], size: [1.7, .1, .14], color: '#4a4f66' }), 20, 8);
  round(G.box({ at: [s * 4.4, 5.05, z], size: [.6, .1, .3], color: LIGHT_COLOR, emit: LIGHT_COLOR, glow: 2.6 }), 20, 8);
}
for (let i = 0; i < 26; i++) {
  const s = i % 2 ? 1 : -1, h = G.random(5, 17), w = G.random(5, 9), z = -i * 6, x = s * G.random(13, 26);
  round(G.box({ at: [x, h / 2 - .6, z], size: [w, h, G.random(5, 8)], color: ['#1d2340', '#232a4b', '#1a1f38'][i % 3], rough: .95 }), 6, 26);
  for (let k = 0; k < 3; k++) round(G.box({ at: [x - s * (w / 2 + .03), G.random(1, Math.max(1.5, h - 1.5)), z + (k - 1) * 1.7], size: [.05, .7, .9], color: '#ffdf9a', emit: '#ffcf78', glow: G.random() < .6 ? .9 : .06 }), 6, 26);
}

const hero = G.box({ at: [0, 0, 0], size: .01 });
hero.visible = false;
hero.rot = [0, 180, 0];
G.figure({ of: hero, shirt: HERO_COLOR, pants: '#1c2030', hair: '#2a2430', shoes: '#ff6a3d', glow: .16 });
G.control('KeyA', TEXT_LEFT);
G.control('KeyD', TEXT_RIGHT);
G.control('Space', TEXT_JUMP);

let lane = 0, vy = 0, speed = START_SPEED, far = 0, stars = 0, next = 34, turn = 0;
const rnd = () => Math.random();   // another road every time

// what stands in the way: a low barrier to jump, a van to go round, and stars
function put(z) {
  const free = Math.floor(rnd() * 3) - 1;
  for (const l of [-1, 0, 1]) {
    if (l === free) {
      if (rnd() < .75) for (let k = 0; k < 4; k++) G.ball({ at: [l * LANE, .9, z - 3 - k * 1.8], size: .46, color: '#ffe27a', emit: '#ffc832', glow: 1.1, tag: 'star' }).noShadow = true;
      continue;
    }
    const kind = rnd();
    if (kind < .42) {
      const b = G.box({ at: [l * LANE, .55, z], size: [2.1, .28, .2], color: '#ff5b45', emit: '#a0281a', glow: .6, tag: 'low' });
      b.also = [-.85, .85].map((dx) => G.box({ at: [l * LANE + dx, .3, z], size: [.12, .7, .12], color: '#d9dbe6' }));
      b.also.push(G.box({ at: [l * LANE, .22, z], size: [2.1, .16, .16], color: '#f0f0f4' }));
    } else if (kind < .84) {
      const b = G.box({ at: [l * LANE, 1.25, z - 1.4], size: [2, 1.9, 4], color: ['#3f6fd0', '#d0a23f', '#4d8f6a', '#8a8fa8'][Math.floor(rnd() * 4)], rough: .45, metal: .2, tag: 'high' });
      b.also = [G.box({ at: [l * LANE, 1.6, z + .61], size: [1.7, .62, .04], color: '#10131f', rough: .2 }), G.box({ at: [l * LANE, .55, z + .63], size: [1.8, .14, .06], color: '#ff4a3a', emit: '#ff2a1a', glow: 1.6 })];
      for (const dx of [-.86, .86]) for (const dz of [-2.6, -.3]) b.also.push(G.cylinder({ at: [l * LANE + dx, .34, z + dz], size: [.66, .3, .66], rot: [0, 0, 90], color: '#0d0e14' }));
    }
  }
}

G.lookFrom([0, 3.6, 6.2], [0, 1.3, -7]);
G.show('far', `0${TEXT_METERS}`);

G.update((dt) => {
  speed = Math.min(TOP_SPEED, speed + FASTER * dt);
  const go = speed * dt;
  far += go;
  if (G.pressed('KeyA') || G.pressed('ArrowLeft') || G.pressed('SwipeLeft')) { if (lane > -1) G.tone('click', .5); lane = Math.max(-1, lane - 1); }
  if (G.pressed('KeyD') || G.pressed('ArrowRight') || G.pressed('SwipeRight')) { if (lane < 1) G.tone('click', .5); lane = Math.min(1, lane + 1); }
  const p = hero.pos;
  if ((G.pressed('Space') || G.pressed('ArrowUp') || G.pressed('KeyW') || G.pressed('SwipeUp')) && p[1] <= .02) { vy = JUMP; G.tone('jump', .7); }
  vy -= 24 * dt;
  const wasUp = p[1] > .02;
  p[1] = Math.max(0, p[1] + vy * dt);
  if (p[1] === 0) { vy = 0; if (wasUp) G.tone('land', .6); }
  const side = lane * LANE - p[0];
  p[0] += side * Math.min(1, dt * 13);
  turn += (side * 14 - turn) * Math.min(1, dt * 12);
  hero.rot = [0, 180 - turn, 0];
  hero.pos = [p[0], p[1], -far];     // the runner moves, so the legs do; the world is carried along with them

  field.pos[2] = -60 - far;
  for (const a of again) if (a.n.pos[2] > -far + 16) a.n.pos[2] -= a.whole;
  for (const n of G.all('low').concat(G.all('high'), G.all('star'))) {
    const dz = n.pos[2] + far;
    if (dz > 9) { (n.also || []).forEach((q) => q.remove()); n.remove(); continue; }
    if (n.tags.has('star')) {
      if (Math.abs(dz) < .8 && Math.abs(n.pos[0] - p[0]) < 1 && p[1] < 1.6) { n.remove(); stars += 1; G.tone('coin', .8); }
      continue;
    }
    const near = Math.abs(n.pos[0] - p[0]) < n.size[0] / 2 + .22 && Math.abs(dz) < n.size[2] / 2 + .25;
    if (near && p[1] < n.pos[1] + n.size[1] / 2 - .12) {
      G.tone('boom');
      G.burst([p[0], p[1] + 1, -far], { color: '#ffb070', count: 26 });
      G.end(TEXT_END, { win: false, score: Math.round(far), unit: TEXT_METERS });
      return;
    }
  }
  while (next < far + FAR) {
    put(-next);
    next += (15 + speed * .62) / CROWDED;
  }
  G.lookFrom([p[0] * .55, 3.6 + p[1] * .25, 6.2 - far], [p[0] * .7, 1.3 + p[1] * .3, -7 - far]);
  G.show('far', `${Math.round(far)}${TEXT_METERS}`);
  G.show('stars', `${TEXT_COINS} ${stars}`);
  G.watch('far', Math.round(far));
  G.watch('stars', stars);
  G.watch('lane', lane);
});
