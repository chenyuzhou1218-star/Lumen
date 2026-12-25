// 守塔：敌人一波一波来拆塔，把他们打退。
const TOWER_HEALTH = 100;     // 塔有多少血 [40..300]
const DAMAGE = 10;            // 一个敌人撞上来掉多少血 [2..40]
const WAVE_SECONDS = 11;      // 每隔几秒来一波 [5..25]
const FIRST_WAVE = 3;         // 第一波几个敌人 [1..10]
const ENEMY_SPEED = 2.4;      // 敌人的速度 [1..6]
const SPEED = 9;              // 主角的速度 [4..14]
const SHOTS_PER_SECOND = 4;   // 一秒最多打几发 [1..10]
const HERO_COLOR = '#3f6fd0'; // 主角衣服的颜色
const ENEMY_COLOR = '#7a2f3a'; // 敌人衣服的颜色
const TEXT_FIRE = '开火';     // 文字：开火按钮
const TEXT_SCORE = '击退';    // 文字：成绩叫什么
const TEXT_TOWER = '塔';      // 文字：要守的东西叫什么
const TEXT_WAVE = '第 {n} 波'; // 文字：新的一波来了
const TEXT_END = '塔倒了';    // 文字：输了

G.sky({ top: '#27406f', horizon: '#e6a97c', below: '#6a5b4e', sunHeight: 18, sunTurn: 70, sun: '#ffc48c', sunPower: 3, ambient: '#7f8fb5', fogAmount: .009 });
const land = (x, z) => G.noise(x * .05, z * .05, 2.2) * 1.4 + Math.max(0, Math.hypot(x, z) - 58) * .3;
G.ground({ size: 170, cells: 90, height: land, tint: (x, z, y, s) => (Math.hypot(x, z) < 9 ? '#8b7d66' : s > .1 ? '#6a6250' : y > .4 ? '#7d8a4e' : '#5d7d42') });

// the tower: a base, a shaft, a gallery with teeth, a roof
const y0 = land(0, 0);
const tower = G.cylinder({ at: [0, y0 + 4, 0], size: [4.6, 8, 4.6], color: '#9a968e', rough: .85, solid: true, tag: 'tower' });
G.cylinder({ at: [0, y0 + .4, 0], size: [6, 1.6, 6], color: '#7f7b73', rough: .9 });
G.cylinder({ at: [0, y0 + 8.2, 0], size: [5.8, .7, 5.8], color: '#87837b', rough: .9 });
for (let i = 0; i < 10; i++) {
  const a = i / 10 * Math.PI * 2;
  G.box({ at: [Math.sin(a) * 2.6, y0 + 9, Math.cos(a) * 2.6], size: [.7, .9, .5], turn: a * 180 / Math.PI, color: '#87837b', rough: .9 });
}
G.cylinder({ at: [0, y0 + 9.6, 0], size: [3.4, 2, 3.4], color: '#9a968e', rough: .85 });
G.cone({ at: [0, y0 + 12, 0], size: [5, 3, 5], color: '#8a3b2b' });
G.ball({ at: [0, y0 + 13.6, 0], size: .4, color: '#ffd27a', emit: '#ffb84a', glow: 1.6 });
for (let i = 0; i < 26; i++) {
  const a = G.random(0, 6.28), r = G.random(24, 60), x = Math.cos(a) * r, z = Math.sin(a) * r, t = G.random(3, 5.4);
  G.cylinder({ at: [x, land(x, z) + t * .16, z], size: [.4, t * .4, .4], color: '#53402f' });
  G.cone({ at: [x, land(x, z) + t * .55, z], size: [t * .6, t * .6, t * .6], color: '#3c5a3a' });
  G.cone({ at: [x, land(x, z) + t * .88, z], size: [t * .42, t * .5, t * .42], color: '#476a42' });
}

const hero = G.box({ at: [0, land(0, 15), 15], size: .01 });
hero.visible = false;
G.figure({ of: hero, shirt: HERO_COLOR, hat: '#2b3f6b' });
G.walker(hero, { speed: SPEED, jump: 0 });
G.control('Space', TEXT_FIRE);
G.follow(hero, { distance: 9, height: 2.4, pitch: 16, lock: true });
G.minimap({ enemy: '#d2452f', tower: '#111113' }, 60);

let health = TOWER_HEALTH, score = 0, wave = 0, ready = 0;
const tell = () => G.show('score', `${TEXT_SCORE} ${score}`);
G.show('tower', TEXT_TOWER);
G.bar('tower', health, TOWER_HEALTH);
tell();

function spawn() {
  wave += 1;
  G.message(TEXT_WAVE.replace('{n}', wave), 1.4);
  G.tone('warn', .5);
  for (let i = 0; i < Math.min(14, FIRST_WAVE + wave - 1); i++) {
    const a = G.random(0, Math.PI * 2), x = Math.cos(a) * 46, z = Math.sin(a) * 46;
    const e = G.box({ at: [x, land(x, z), z], size: [1.2, 1.9, 1.2], tag: 'enemy' });
    e.visible = false;
    G.figure({ of: e, tall: 1.8, shirt: ENEMY_COLOR, pants: '#2d2426', skin: '#a58a72', hair: '#191516' });
    G.chaser(e, tower, { speed: ENEMY_SPEED + wave * .2, sight: 300, reach: 5.2, lift: 0, onReach: (n) => {
      n.remove();
      health -= DAMAGE;
      G.tone('boom', .6);
      G.burst(G.V.add(n.pos, [0, 1, 0]), { color: '#e0654a' });
    } });
  }
}
spawn();
G.every(WAVE_SECONDS, spawn);

// help for the aim: the nearest enemy roughly ahead, or straight on
function aim() {
  const from = G.V.add(hero.pos, [0, 1.25, 0]);
  const c = G.camera.yaw * Math.PI / 180;
  const ahead = [-Math.sin(c), 0, -Math.cos(c)];
  let best = null, most = G.touch ? .6 : .93;
  for (const e of G.all('enemy')) {
    const way = G.V.norm(G.V.sub(G.V.add(e.pos, [0, 1, 0]), from));
    const k = G.V.dot(way, ahead);
    if (k > most && G.V.dist(e.pos, hero.pos) < 42) { most = k; best = way; }
  }
  return [from, best || ahead];
}

G.update((dt) => {
  ready -= dt;
  if ((G.key('Space') || G.mouse.clicked || (G.mouse.down && G.camera.lock && document.pointerLockElement)) && ready <= 0) {
    ready = 1 / SHOTS_PER_SECOND;
    const [from, way] = aim();
    hero.rot = [0, Math.atan2(way[0], way[2]) * 180 / Math.PI, 0];
    G.tone('shoot', .8);
    G.shoot(from, way, { speed: 34, tag: 'enemy', aim: 1, hit: (t) => {
      t.remove();
      score += 1;
      G.tone('hit');
      G.burst(G.V.add(t.pos, [0, 1, 0]), { color: '#ffb070' });
      tell();
    } });
  }
  G.bar('tower', health, TOWER_HEALTH, health < TOWER_HEALTH * .35 ? '#e34948' : '#2fa66a');
  G.watch('health', health);
  G.watch('score', score);
  G.watch('wave', wave);
  if (health <= 0) G.end(TEXT_END, { win: false, score });
});
