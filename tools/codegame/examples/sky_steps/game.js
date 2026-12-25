// 跳台：踩着云上的石台一步步往前跳，跳到旗子那里。
const STEPS = 22;             // 一共多少个石台 [8..60]
const GAP = 3.6;              // 石台之间隔多远 [2..5.5]
const STEP_SIZE = 3;          // 石台多大 [1.6..5]
const MOVING = 0.35;          // 会动的石台占多少 [0..1]
const LIVES = 3;              // 几条命 [1..9]
const SPEED = 6.5;            // 主角的速度 [4..10]
const JUMP = 9;               // 跳多高 [6..13]
const HERO_COLOR = '#e08a2c'; // 主角衣服的颜色
const STONE_COLOR = '#c9b79c'; // 石台的颜色
const TEXT_COINS = '金币';    // 文字：吃的东西叫什么
const TEXT_LIVES = '命';      // 文字：剩几条命
const TEXT_FALL = '掉下去了，再来'; // 文字：掉下去
const TEXT_WIN = '你到顶了';  // 文字：赢了
const TEXT_LOSE = '没有命了'; // 文字：输了

G.sky({ top: '#2f78d0', horizon: '#dff0fb', below: '#bcd8ee', sunHeight: 46, sunTurn: 30, sun: '#fff2dc', sunPower: 3.1, ambient: '#a9c3e6', fog: '#dcecf8', fogAmount: .008 });

// clouds below and around: round white heaps, soft and far away
for (let i = 0; i < 34; i++) {
  const z = -i * STEPS * GAP * 1.4 / 34 + 14, side = i % 2 ? 1 : -1, x = side * G.random(9, 40), y = G.random(-13, -3), s = G.random(4, 9);
  for (let k = 0; k < 3; k++) {
    const c = G.ball({ at: [x + (k - 1) * s * .55, y + (k === 1 ? s * .14 : 0), z + G.random(-1.5, 1.5)], size: [s, s * .5, s * .8], color: '#ffffff', emit: '#dfeaf5', glow: .35, rough: 1 });
    c.noShadow = true;
  }
}

const steps = [];
let x = 0, y = 0, z = 0;
for (let i = 0; i <= STEPS; i++) {
  const last = i === STEPS, wide = !i || last ? STEP_SIZE * 1.7 : STEP_SIZE * G.random(.85, 1.15);
  const s = G.box({ at: [x, y, z], size: [wide, .7, wide], color: STONE_COLOR, rough: .9, solid: true });
  const top = G.box({ at: [x, y + .37, z], size: [wide * 1.02, .1, wide * 1.02], color: '#7fae5a', rough: .95 });
  const under = G.cone({ at: [x, y - 1.05, z], size: [wide * .92, 1.4, wide * .92], rot: [180, 0, 0], color: '#a8967c', rough: .95 });
  const moves = i > 2 && !last && G.random() < MOVING;
  steps.push({ s, top, under, x, y, z, wide, moves, way: G.random(0, 6), lift: G.random() < .4 });
  if (i && !last) {
    const c = G.cylinder({ at: [x, y + 1.5, z], size: [.62, .1, .62], rot: [90, 0, 0], color: '#ffcf4a', emit: '#c98a10', glow: .5, metal: .4, rough: .3, tag: 'coin' });
    c.on = steps[steps.length - 1];
  }
  const turn = G.random(-.65, .65), far = wide / 2 + STEP_SIZE / 2 + GAP * G.random(.55, .85);
  x += Math.sin(turn) * far;
  z -= Math.cos(turn) * far;
  y += G.random(-.3, 1.05);
}
const goal = steps[STEPS];
G.cylinder({ at: [goal.x, goal.y + 2.4, goal.z], size: [.14, 4.2, .14], color: '#f4f4f5', metal: .3, rough: .4 });
const flag = G.box({ at: [goal.x + .85, goal.y + 3.9, goal.z], size: [1.6, 1, .06], color: '#e0483e', emit: '#8a1f18', glow: .3 });

const hero = G.box({ at: [0, 1, 0], size: .01 });
hero.visible = false;
G.figure({ of: hero, shirt: HERO_COLOR, pants: '#3b4a6b' });
const me = G.walker(hero, { speed: SPEED, jump: JUMP, gravity: 22 });
G.follow(hero, { distance: 8.5, height: 1.4, pitch: 26, lock: true });

const coinsInAll = G.all('coin').length;
let coins = 0, lives = LIVES, safe = 0, time = 0;
const tell = () => {
  G.show('coins', `${TEXT_COINS} ${coins} / ${coinsInAll}`);
  G.show('lives', `${TEXT_LIVES} ${lives}`);
};
tell();

G.update((dt) => {
  time += dt;
  const p = hero.pos;
  for (const st of steps) {
    if (!st.moves) continue;
    const k = Math.sin(time * 1.1 + st.way) - Math.sin(st.way) * .4;
    st.s.pos = st.lift ? [st.x, st.y + k * .9, st.z] : [st.x + k * 1.5, st.y, st.z];
    st.top.pos = G.V.add(st.s.pos, [0, .37, 0]);
    st.under.pos = G.V.add(st.s.pos, [0, -1.05, 0]);
  }
  for (const c of G.all('coin')) {
    c.pos = G.V.add(c.on.s.pos, [0, 1.35 + Math.sin(time * 2.5 + c.on.z) * .12, 0]);
    c.rot = [90, time * 140 % 360, 0];
    if (G.near(c, [p[0], p[1] + 1, p[2]], 1.15)) {
      G.burst(c.pos, { color: '#ffd766', count: 10, size: .1, speed: 4 });
      c.remove();
      coins += 1;
      G.tone('coin');
      tell();
    }
  }
  flag.rot = [0, Math.sin(time * 2) * 9, 0];
  if (me.on) safe = Math.max(safe, steps.findIndex((st) => st.s === me.on));
  G.watch('coins', coins);
  G.watch('step', safe);
  G.watch('lives', lives);
  if (p[1] < steps[safe].y - 14) {
    lives -= 1;
    tell();
    if (lives <= 0) { G.end(TEXT_LOSE, { win: false, score: coins }); return; }
    G.message(TEXT_FALL, 1.4);
    G.tone('hit');
    const back = steps[safe].s.pos;
    hero.pos = [back[0], back[1] + 1.4, back[2]];
    me.vy = 0;
  }
  if (me.on === goal.s) G.end(TEXT_WIN, { win: true, score: coins });
});
