# Making a game with CodeGame

A project is a folder: `project.json`, `game.js`, `assets/`. `game.js` is one JavaScript file that talks to the global `G`. It runs inside an async function, so `await` works at the top. There are no libraries and no build tools: `build` puts everything in one web page.

Games are original. Never remake an existing game, its characters, names or look.

## The way of working

1. One sentence: what does the player do, what is the goal, how can they lose? A small game that is finished beats a big one that is not.
2. First a player that moves on ground, and the camera. `play` it, look at the picture. When a `--kind` is close to what is wanted, begin with that.
3. Add the goal, then the danger, then the ending. `play` after each one.
4. Look at every picture from `play`. Read `played`: did the player move, did the score change?
5. Only then make it beautiful: sky, colours, models from Code3D, sounds from CodeSound.

A game that loads proves nothing. It is done when `play` reaches the goal or the player was seen to lose. Write your own steps for that (below). Say in your report what the machine player did and did not reach. Whether it is fun is for the user.

## G

```js
G.sky({top, horizon, below, sunHeight, sunTurn, sun, sunPower, ambient, fog, fogAmount})
G.ground({size, cells, height: (x, z) => y, tint: (x, z, y, slope) => '#rrggbb', color})
G.heightAt(x, z)     G.noise(x, z, seed)    // smooth -1..1

G.box(o)  G.ball(o)  G.cylinder(o)  G.cone(o)
// o: at [x,y,z], size number or [x,y,z], turn degrees, rot [pitch,yaw,roll], color, emit, glow, rough, metal, opacity, unlit, solid true, tag 'name'
await G.model('house.glb', {at, size, turn, solid})   // from assets/; the result has .copy({at}) for more of the same
await G.texture('wood.png')    // then node.mat.map = texture; node.mat.tile = 4

node.at(x, y, z)  node.pos  node.rot  node.size  node.visible  node.mat  node.tag('x')  node.remove()  node.solid()

G.walker(node, {speed, jump, gravity, radius, height})   // WASD or arrows relative to the camera, Space to jump, ground and solid things. node.pos is at its feet
G.follow(node, {distance, height, pitch, yaw, lock})     // lock: true, the mouse turns the camera after a click
G.lookFrom(eye, at)                                      // a fixed camera
G.camera.fov

G.update((dt) => {...})        // every frame; stops when the game has ended
G.after(2, fn)  G.every(.5, fn)
G.chaser(node, target, {speed, sight, reach, onReach, lift})     // walks after a target over the ground
G.shoot(from, dir, {speed, size, color, life, tag, hit})         // hit(thing) when it touches something with that tag
G.burst(at, {count, color, speed, life, size})                   // small things flying apart
G.bar('health', value, max, color)   G.minimap({enemy: '#f55', goal: '#5df'}, range)
G.save('best', n)  G.load('best', 0)                             // stays between plays
G.key('KeyW')  G.pressed('Space')  G.mouse.x .y .dx .dy .down .clicked
G.near(a, b, distance)  G.all('tag')  G.ray(from, dir, far, tag)  G.random(lo, hi)
G.V: add sub mul dot cross len norm dist lerp

G.show('score', '分数 3')  G.message('text', seconds)  G.end('你赢了')    // R restarts after an end
G.watch('score', n)        // a number the machine player sees: watch everything that matters
await G.sound('hit.wav', {volume, loop})
G.shadowReach = 34         // how far around the camera shadows reach (the sharpness of the picture follows the machine by itself)

G.figure({of: node, tall: 1.75, shirt, pants, skin, hair, shoes, hat: '#e0c48a', lift, glow})   // a person of a dozen parts who walks when `of` moves (a walker's or a chaser's node)
G.control('KeyE', '开门')   // what a key does: told on the opening page, and a round button on a phone. Every key the game reads needs one (the walker's jump has its own)
G.tone('coin')             // small sounds with no file: click coin jump land hit shoot boom power warn win lose; or [[Hz, seconds, 'triangle', volume, wait, Hz at the end]]
await G.music('theme.wav', .4)    // one piece under the game, round and round (CodeSound: new … --loop)
G.end('你赢了', {win: true, score: 42, unit: ' 秒', less: true})   // the best score is kept and shown; less: fewer is better
G.touch                    // is it played with fingers.  G.pressed('SwipeLeft'), SwipeRight, SwipeUp, SwipeDown: for games without a walker
```

## What every game has without your doing

An opening page (title, one sentence, what the keys do, 开始), a pause (Esc, P, or when the player looks away), sound on and off, an end page with the best score and 再玩一次. On a phone: the left thumb steers, the right one turns the camera, the keys of `G.control` are buttons. A gamepad works. All of it in the language of `project.json`.

`project.json`: `title`, `about` (one sentence on the opening page: what the player does), `lang` (zh en es fr de it pt), `author`. Fill in title and about for every game. An `icon.png` in `assets/` becomes the tab's icon.

## What the person can change

The window makes a field out of every line at the top of `game.js` like these, so begin every game with them, words in the person's language:

```js
const ENEMIES = 5;            // 敌人数量 [0..20]        a number with a slider
const HERO_COLOR = '#c44b3a'; // 主角衣服的颜色          a colour
const TEXT_WIN = '你赢了';    // 文字：赢了              a line of text (names begin with TEXT_)
```

Everything the player reads belongs in a TEXT_ constant. Everything that decides how hard the game is belongs in a number.

Same numbers every run: `G.random` always gives the same sequence, so that a bug comes back.

## play

`play` builds the game, runs it off the screen and presses keys. `play --phone` is an upright phone steered with a thumb: look at both. Steps are a JSON list, in a file or given as text:

```json
[{"keys": [], "seconds": 1, "look": "start"}, {"keys": ["KeyW"], "seconds": 3}, {"keys": ["KeyW", "Space"], "seconds": .5, "look": "jump"}]
```

Each step reports the player's position, the watched numbers, whether the game ended, and the frame rate. `look` takes a picture. `"thumb": [right, ahead]` steers like a finger (-1..1), `"run": "G.player.node.pos = [0, 5, 0]"` puts the game into a state that would take long to reach, which is how you see the ending. The picture is drawn without a graphics chip here, so the frame rate is lower than on a real one. A mistake comes back with its line in game.js.

`init --kind 收集|守塔|跳台|跑酷` begins with a finished game of that sort. `pack` makes the ZIP a game site asks for, and `out/cover.png`.

## What makes it feel good

- The camera follows softly, the player is never lost in the picture, and the goal can be seen or is marked.
- Show what happened: a message, a sound, a score that changes at once.
- Things stand on the ground: `G.heightAt`.
- Colour tells what matters: goals glow (`emit`), dangers are red or dark.
- The user's computer has a weak graphics chip. Keep it to a few hundred things and `cells` under 150. Make many copies of one model rather than many models.

Write everything the person will read (titles, slide and page text, narration, labels) in the language they wrote to you in; use 中文 only when they did. The examples and theme names in this guide being 中文 is not a reason to answer in 中文.
