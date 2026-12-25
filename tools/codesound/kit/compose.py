"""Writes a whole piece from a style: form, harmony, a tune built from one short idea, and who plays when.

Nothing here is a recording or a finished tune to be filled in: the seed picks the idea and the rules develop it, so that every seed is another piece.
The rules are the ordinary ones of the craft. A tune stands on the notes of the chord on the strong beats and steps between them; the answer begins like
the question and ends at home; the middle has its own idea, higher and with more players; the last time the first tune comes back; the end comes home.
The length is chosen by the number of bars and the speed together, so thirty seconds asked for are thirty seconds.
cs.compose('古风', seconds=90, seed=3)                       cs.compose('战斗', seconds=60, seed=2, loop=True)   # for a game: no opening, no end
"""
from __future__ import annotations

import random

CALM = ([1, 1, 2], [2, 1, 1], [1.5, .5, 2], [1.5, .5, 1, 1], [1, .5, .5, 2], [3, 1])
DRIVE = ([1, .5, .5, 1, 1], [.5, .5, 1, .5, .5, 1], [1.5, 1.5, 1], [1.5, .5, 1, 1], [1, 1, .5, .5, 1])
WALTZ = ([2, 1], [1, 1, 1], [1.5, .5, 1], [1, .5, .5, 1])
SWING = ([1.5, .5, 1, 1], [.5, .5, 1, 2], [1, 1, .5, .5, 1], [1.5, .5, 2])

# home: the chord a piece ends on; at: the middle of the tune's range (a MIDI number); mix: loudness of lead, second, harmony, pad, bass, drums, bell
STYLES = {
    '古风': dict(tempo=(66, 84), key='D yu', beats=4, home='Dm', chords=['Dm C Dm Am', 'F C Dm Am', 'Dm F C Dm', 'Bb F C Dm'], lead='bamboo_flute', at=76, second='erhu', second_at=69,
               harmony='guzheng', style='arp_wave', pad='strings', bass='double_bass', drums='ritual', bells='bronze_bell', cells=CALM, mix=(.86, .4, .62, .26, .95, .6, .34)),
    '战斗': dict(tempo=(120, 144), key='E minor', beats=4, home='Em', chords=['Em C G D', 'Em Am C B', 'Em D C B', 'Am Em B Em'], lead='brass', at=67, second='strings', second_at=76,
               harmony='staccato_strings', style='pulse', pad='choir', bass='cello', drums='war', bells='bell', cells=DRIVE, mix=(1.1, .8, .95, .5, .5, .5, .3)),
    '史诗': dict(tempo=(80, 104), key='C minor', beats=4, home='Cm', chords=['Cm Ab Eb Bb', 'Cm Fm Ab G', 'Ab Bb Cm Cm', 'Fm Cm G Cm'], lead='horn', at=65, second='violin', second_at=79,
               harmony='staccato_strings', style='pulse', pad='choir', bass='double_bass', drums='war', bells='bronze_bell', cells=CALM, mix=(1.1, .8, .95, .55, .6, .5, .3)),
    '悬疑': dict(tempo=(60, 78), key='A harmonic_minor', beats=4, home='Am', chords=['Am Am F E', 'Am Dm E Am', 'Am F Dm E', 'Dm Am E E'], lead='clarinet', at=74, second='cello', second_at=57,
               harmony='pluck_synth', style='x.....x.', pad='glass_pad', bass='double_bass', drums=None, bells='celesta', cells=CALM, mix=(.48, .36, .6, .24, 1.9, .5, .5)),
    '轻音乐': dict(tempo=(72, 96), key='F major', beats=4, home='F', chords=['F C Dm Bb', 'F Am Bb C', 'Dm Bb F C', 'Bb C F F'], lead='piano', at=74, second='flute', second_at=79,
                harmony='piano', style='arp_up', pad='strings', bass='double_bass', drums=None, bells='celesta', cells=CALM, mix=(.9, .34, .42, .22, 1.6, .5, .34)),
    '田园': dict(tempo=(92, 120), key='G major', beats=3, home='G', chords=['G C D G', 'G Em C D', 'C G D G', 'Em C D G'], lead='flute', at=79, second='clarinet', second_at=67,
               harmony='harp', style='arp_up', pad='strings', bass='double_bass', drums=None, bells='glock', cells=WALTZ, mix=(.72, .32, .6, .22, 1.3, .5, .28)),
    '电子': dict(tempo=(118, 130), key='A minor', beats=4, home='Am', chords=['Am F C G', 'Am F C E', 'F G Am Am', 'Dm Am G Am'], lead='lead', at=74, second='pluck_synth', second_at=81,
               harmony='supersaw', style='x..x..x.', pad='pad', bass='synth_bass', drums='four', bells='electric_piano', cells=DRIVE, mix=(.85, .5, .62, .42, .7, .55, .34), air=6500, pump=.45, low='x.xxx.xx'),
    '合成器': dict(tempo=(92, 116), key='E minor', beats=4, home='Em', chords=['Em C G D', 'Am C Em D', 'C D Em Em', 'G D Em C'], lead='lead', at=74, second='electric_piano', second_at=71,
                harmony='pluck_synth', style='arp_up', pad='warm_pad', bass='acid_bass', drums='trap', bells='vibraphone', cells=DRIVE, mix=(.95, .5, .85, .55, .46, .5, .34), air=8000),
    '摇滚': dict(tempo=(112, 136), key='A minor', beats=4, home='Am', chords=['Am F C G', 'Am G F E', 'C G Am F', 'F G Am Am'], lead='steel_guitar', at=74, second='lead', second_at=81,
               harmony='guitar', style='x.x.x.x.', pad='organ', bass='bass_guitar', drums='rock', bells='piano', cells=DRIVE, mix=(1.15, .4, .9, .5, .56, .58, .3), air=7500, low='xxxxxxxx'),
    '爵士': dict(tempo=(100, 132), key='C major', beats=4, home='Cmaj7', chords=['Cmaj7 Am7 Dm7 G7', 'Em7 A7 Dm7 G7', 'Fmaj7 Fm6 Em7 A7', 'Dm7 G7 Cmaj7 Am7'], lead='clarinet', at=74,
               second='vibraphone', second_at=77, harmony='electric_piano', style='x..x....', pad=None, bass='double_bass', drums='ballad', bells='vibraphone', cells=SWING,
               mix=(.6, .42, .5, .3, 1.15, .55, .3), swing=.3, low='walk'),
    '芯片': dict(tempo=(132, 160), key='C major', beats=4, home='C', chords=['C G Am F', 'C F G C', 'Am F C G', 'F G C C'], lead='chip_square', at=79, second='chip_pulse', second_at=72,
               harmony='chip_pulse', style='arp_up', pad=None, bass='chip_triangle', drums='rock', bells='chip_square', cells=DRIVE, mix=(.9, .5, .55, .3, .62, .45, .3), air=8000, low='octave'),
    '儿歌': dict(tempo=(100, 124), key='C major', beats=4, home='C', chords=['C F G C', 'C Am F G', 'F C G C', 'C G C C'], lead='music_box', at=79, second='kalimba', second_at=72,
               harmony='ukulele', style='pulse', pad=None, bass='bass_guitar', drums=None, bells='glock', cells=CALM, mix=(.8, .42, .5, .3, 1.2, .5, .26), low='x...x...'),
    '冥想': dict(tempo=(54, 66), key='D gong', beats=4, home='D', chords=['D Bm G D', 'G D A D', 'Bm G D A', 'G A D D'], lead='flute', at=78, second='vibraphone', second_at=69,
               harmony='harp', style='arp_wave', pad='warm_pad', bass='double_bass', drums=None, bells='bronze_bell', cells=CALM, mix=(.6, .36, .56, .24, 1.4, .5, .34)),
    '菜单': dict(tempo=(80, 104), key='D major', beats=4, home='D', chords=['D A Bm G', 'D G A D', 'Bm G D A', 'G A D D'], lead='harp', at=78, second='flute', second_at=79,
               harmony='electric_piano', style='arp_up', pad='strings', bass='double_bass', drums=None, bells='celesta', cells=CALM, mix=(1.0, .36, .5, .24, 1.15, .5, .34), loop=True),
}
PARTS = {'open': '前奏', 'tune': '主题', 'answer': '应答', 'lift': '高潮', 'lift2': '高潮', 'thin': '间奏', 'back': '再现', 'home': '尾声'}


def _form(phrases: int) -> list:
    """Which four bars come after which: said, answered, lifted, and said again at the end."""
    if phrases <= 5:
        return [[], ['back'], ['tune', 'back'], ['tune', 'lift', 'back'], ['tune', 'answer', 'lift', 'back'], ['tune', 'answer', 'lift', 'lift2', 'back']][phrases]
    out = ['tune', 'answer', 'lift', 'lift2']
    while len(out) < phrases - 2:
        out += ['thin', 'tune', 'answer', 'lift', 'lift2']
    out = out[:phrases - 2]
    if out[-1] == 'thin' and len(out) > 1:
        out[-1] = 'lift2'
    return out + ['answer' if out[-1] in ('tune', 'thin') else 'tune', 'back']


def _shape(rnd, p: dict, seconds: float, loop: bool) -> tuple:
    """(tempo, bars of opening, phrases, bars of ending): the one whose length is nearest what was asked for."""
    openings = (0,) if loop else (0, 1, 2) if seconds < 24 else (2, 4) if seconds < 75 else (4,)
    endings = (0,) if loop else (1,) if seconds < 24 else (2,)
    found = []
    for tempo in range(p['tempo'][0], p['tempo'][1] + 1):
        bar = 60 / tempo * p['beats']
        for opening in openings:
            for ending in endings:
                phrases = max(1, round((seconds / bar - opening - ending) / 4))
                off = abs((opening + 4 * phrases + ending) * bar - seconds) / seconds
                found.append((off * 100 + rnd.random() * 1.5 + (2 if not opening and not loop else 0), tempo, opening, phrases, ending))
    return min(found)[1:]


def _tones(cs, symbol: str) -> tuple:
    """(the chord's notes a tune can rest on, all of its notes), as pitch classes. A note with a half step beside it inside the chord grates: Cmaj7's C."""
    root, intervals, _ = cs.chord_notes(symbol)
    every = {(root + i) % 12 for i in intervals}
    calm = {t for t in every if (t - 1) % 12 not in every}
    return calm or every, every


def _near(ladder: list, tones: set, midi: float, towards: int = 0) -> int:
    """The place on the ladder nearest to a pitch whose note is in `tones`; `towards` breaks a tie."""
    return min((i for i, m in enumerate(ladder) if m % 12 in tones), key=lambda i: (abs(ladder[i] - midi), -towards * ladder[i]))


def _idea(rnd, cells: tuple) -> dict:
    """The seed of the whole tune: a rhythm of one bar and the way it moves, in steps of the scale."""
    rhythm = list(rnd.choice(cells))
    steps, now = [0], 0
    leap = rnd.randrange(1, max(2, len(rhythm)))
    for k in range(1, len(rhythm)):
        now += rnd.choice((2, 3, -2)) if k == leap else rnd.choice((1, 1, -1, -1, 0))
        steps.append(now)
    return {'rhythm': rhythm, 'steps': steps}


def _phrase(rnd, cs, ladder: list, bars: list, idea: dict, other: dict, middle: float, rise: tuple, end: set | None, beats: int, pickup: bool) -> list:
    """Four bars of tune: the idea, the idea again on the next chord, something that grows out of it, a rest on a long note. [(beat, length, midi)]"""
    out = []
    last = None
    strong = {0, beats // 2}
    for n, symbol in enumerate(bars):
        calm, _ = _tones(cs, symbol)
        calm = calm & {m % 12 for m in ladder} or {m % 12 for m in ladder}
        want = middle + rise[n]
        if n == len(bars) - 1:  # the breath: one long note, and perhaps a step into what comes next
            goal = calm & end if end and calm & end else calm
            i = _near(ladder, goal, (last + want) / 2 if last is not None else want)
            hold = beats - 1 if pickup else beats
            out.append((n * beats, hold, ladder[i]))
            if pickup:
                a = max(0, min(len(ladder) - 1, i + rnd.choice((1, 2, -1))))
                b = max(0, min(len(ladder) - 1, a + (1 if want < middle + 6 else -1)))
                out += [(n * beats + hold, .5, ladder[a]), (n * beats + hold + .5, .5, ladder[b])] if rnd.random() < .6 else [(n * beats + hold, 1, ladder[a])]
            continue
        cell = other if n == 2 else idea
        base = _near(ladder, calm, want if last is None else want * .6 + last * .4)
        at = 0.0
        for k, length in enumerate(cell['rhythm']):
            i = max(0, min(len(ladder) - 1, base + cell['steps'][k]))
            if at in strong or length >= 1.5:
                i = _near(ladder, calm, ladder[i], 1 if cell['steps'][k] > 0 else -1)
            elif last is not None and abs(ladder[i] - last) > 5:  # a passing note passes: it does not jump
                here = next(j for j, m in enumerate(ladder) if m >= last)
                i = max(0, min(len(ladder) - 1, here + (1 if ladder[i] > last else -1)))
            out.append((n * beats + at, length, ladder[i]))
            last = ladder[i]
            at += length
    return out


def _under(cs, ladder: list, bars: list, tune: list, middle: float, beats: int) -> list:
    """A second voice: long notes of the chord that move while the tune rests, never the tune's own note and never a half step from it."""
    out = []
    last = middle
    for n, symbol in enumerate(bars):
        calm, _ = _tones(cs, symbol)
        calm = calm & {m % 12 for m in ladder} or calm
        breath = n == len(bars) - 1
        for part in range(2 if breath and beats == 4 else 1):
            at = n * beats + part * 2
            sounding = [m for b, d, m in tune if b <= at < b + d] or [middle + 7]
            free = {t for t in calm if all((t - m) % 12 not in (0, 1, 11) for m in sounding)} or calm
            i = _near(ladder, free, last * .5 + middle * .5 + (part * 3))
            out.append((at, 2 if breath and beats == 4 else beats, ladder[i]))
            last = ladder[i]
    return out


def compose(cs, style: str = '古风', seconds: float = 90, seed: int = 1, loop: bool | None = None) -> dict:
    if style not in STYLES:
        raise cs.SongError(f'没有 {style} 这种风格。有：{"、".join(STYLES)}')
    if not 8 <= seconds <= 900:
        raise cs.SongError('一首曲子 8 到 900 秒')
    p = STYLES[style]
    loop = p.get('loop', False) if loop is None else bool(loop)
    rnd = random.Random(f'{style}{seed}')
    beats = p['beats']
    tempo, opening, phrases, ending = _shape(rnd, p, seconds, loop)
    cs.song(tempo=tempo, key=p['key'], beats=beats, swing=p.get('swing', 0), title=f'{style} {seed}', loop=loop)
    cs.master('标准', even=True)
    plan = _form(phrases)
    chords = {'tune': rnd.choice(p['chords'])}
    chords['answer'] = rnd.choice([c for c in p['chords'] if c != chords['tune'] and c.split()[-1] != chords['tune'].split()[-1]] or p['chords'])
    chords['lift'] = rnd.choice([c for c in p['chords'] if c not in chords.values()] or p['chords'])
    chords.update(open=chords['tune'], lift2=chords['answer'], thin=chords['tune'], back=chords['tune'])
    idea, other, high = _idea(rnd, p['cells']), _idea(rnd, p['cells']), _idea(rnd, p['cells'])
    lead_v, second_v, harm_v, pad_v, bass_v, drum_v, bell_v = p['mix']

    lead = cs.track(p['lead'], vol=lead_v, pan=.05, reverb=.28, low_cut=140, name='主旋律')
    second = cs.track(p['second'], vol=second_v, pan=-.24, reverb=.35, low_cut=200, name='副旋律')
    harm = cs.track(p['harmony'], vol=harm_v, pan=.2, reverb=.26, low_cut=180, wide=.35, duck=p.get('pump', 0), name='和声')
    pad = cs.track(p['pad'], vol=pad_v, pan=-.1, reverb=.5, low_cut=260, wide=.5, duck=p.get('pump', 0), name='铺底') if p['pad'] else None
    bass = cs.track(p['bass'], vol=bass_v, reverb=.05, duck=.3 if p['drums'] else 0, name='低音')
    drums = cs.track('drums', vol=drum_v, reverb=.16, high_cut=p.get('air', 0), name='鼓') if p['drums'] else None
    bell = cs.track(p['bells'], vol=bell_v, pan=.3, reverb=.5, name='点缀')

    tonic = {cs.S.tonic % 12}
    third = {(cs.S.tonic + cs.chord_notes(p['home'])[1][1]) % 12}
    fifth = {(cs.S.tonic + 7) % 12}
    ladder = _ladder(cs, p['lead'], p['at'])
    under = _ladder(cs, p['second'], p['second_at'])
    every = .5 if p['style'].startswith('arp') or p['style'] == 'pulse' else 1.0
    octave = 3 if every < 1 else 4
    low = p.get('low', 'root')
    told = []  # (the first bar, its chords): what the last look at the notes needs

    def lay(kind: str, bars: list) -> list:
        """The tune of one phrase."""
        up = {'lift': 5, 'lift2': 6}.get(kind, 0)
        first, then = (high, idea) if up else (idea, other)
        rise = (0, 2, 4, 1) if kind in ('tune', 'thin') else (0, 2, 5, 0) if not up else (0, 3, 5, 2)
        end = fifth | third if kind in ('tune', 'thin', 'lift') else tonic | third
        return _phrase(random.Random(f'{style}{seed}{"tune" if kind in ("tune", "answer", "thin", "back") else kind}'), cs, ladder, bars, first, then, p['at'] + up, rise, end, beats, kind != 'back' or loop)

    first_bar = 0
    if opening:
        bars = chords['open'].split()[:opening]
        text = ' | '.join(bars)
        with cs.section(PARTS['open'], opening):
            harm.chords(text, style=p['style'], every=every, octave=octave, vel=.86)
            if pad:
                pad.chords(text, octave=4, vel=.74)
            bass.bass(text, style='root', vel=.66)
            for at, length, midi in lay('tune', chords['tune'].split()):  # a first hint of the tune, far away
                if at < beats * max(1, opening // 2):
                    bell._add(at, length, _place(cs, p['bells'], midi), .9)
        told.append((0, bars))
        first_bar = opening
    for n, kind in enumerate(plan):
        bars = chords[kind].split()
        text = ' | '.join(bars)
        big, thin = kind.startswith('lift'), kind == 'thin'
        closing = n == len(plan) - 1
        at0 = first_bar * beats
        with cs.section(PARTS[kind], 4):
            harm.chords(text, style=p['style'], every=every, octave=octave, vel=.62 if big else .54)
            if pad:
                pad.chords(text, octave=4, vel=.6 if big else .5)
            if not thin:
                bass.bass(text, style=low if low != 'root' else 'pulse' if drums and big else 'root', vel=.78 if big else .72)
            if drums and not thin:
                new = closing or plan[n + 1].rstrip('2') != kind.rstrip('2')
                drums.beat(p['drums'], bars=4, vel=.88 if big else .72, fill=new)
                if big and kind == 'lift':
                    drums.hit('crash', .7)
            tune = lay(kind, bars)
            voice = second if thin else lead
            shift = 12 * round((p['second_at'] - p['at']) / 12) if thin else 0
            for at, length, midi in tune:
                strength = (.84 if big else .74) * (1.0 if at % beats == 0 else .92 if at % 1 == 0 else .84)
                voice._add(at0 + at, length * .96, midi + shift, strength)
            if kind in ('answer', 'lift', 'lift2') or (kind == 'back' and phrases > 1):
                for at, length, midi in _under(cs, under, bars, tune, p['second_at'], beats):
                    second._add(at0 + at, length * .96, midi, .62 if big else .5)
            if kind in ('lift', 'back', 'thin'):
                bell._add(at0, 3.5, _place(cs, p['bells'], tune[0][2] + 12), .55)
        told.append((first_bar, bars))
        first_bar += 4
    if ending:
        at0 = first_bar * beats
        with cs.section(PARTS['home'], ending):
            length = ending * beats
            calm, _ = _tones(cs, p['home'])
            harm.chords(' | '.join([p['home']] * ending) if every == 1 else p['home'] + ' | r' * (ending - 1), style='hold', octave=octave, vel=.6)
            if pad:
                pad.chords(' | '.join([p['home']] * ending), octave=4, vel=(.55, .4))
            bass.bass(p['home'] + ' | r' * (ending - 1), style='root', vel=.74)
            goal = tonic if tonic & calm else calm
            i = _near(ladder, goal, p['at'])
            lead._add(at0, length * .9, ladder[i], .7)
            second._add(at0, length * .9, under[_near(under, calm - {ladder[i] % 12} or calm, p['second_at'])], .5)
            bell._add(at0, 4, _place(cs, p['bells'], ladder[i] + 12), .5)
            if drums:
                for name in ('kick', 'crash') if p['drums'] not in ('war', 'ritual') else ('war_drum', 'crash') if p['drums'] == 'war' else ('taiko', 'gong'):
                    drums._add(at0, 1, name, .6)
        told.append((first_bar, [p['home']] * ending))
        cs.length(seconds)
    _into_range(cs)
    _settle(cs, told, beats)
    return {'style': style, 'seed': seed, 'tempo': tempo, 'key': p['key'], 'loop': loop, 'bars': opening + 4 * phrases + ending, 'sections': len(cs.S.sections),
            'instruments': [p['lead'], p['second'], p['harmony']]}


def _ladder(cs, instrument: str, middle: int) -> list:
    """Every note of the key within reach of an instrument, about an octave to each side of the middle."""
    import synth

    lo, hi = synth.RANGES.get(instrument, (36, 96))
    notes = {(cs.S.tonic + i) % 12 for i in cs.S.scale}
    return [m for m in range(max(lo, middle - 12), min(hi, middle + 15) + 1) if m % 12 in notes]


def _place(cs, instrument: str, midi: int) -> int:
    import synth

    lo, hi = synth.RANGES.get(instrument, (0, 127))
    while midi > hi:
        midi -= 12
    while midi < lo:
        midi += 12
    return midi


def _into_range(cs) -> None:
    """A note an instrument cannot play goes up or down by octaves until it can: the tune stays the tune."""
    for t in cs.S.tracks:
        for e in t.notes:
            if isinstance(e['m'], int):
                e['m'] = _place(cs, t.instrument, e['m'])


def _settle(cs, told: list, beats: int) -> None:
    """The last look, note against note: where two players meet a half step apart on a strong beat, the one with the freer part gives way."""
    chord_of = {first + k: symbol for first, bars in told for k, symbol in enumerate(bars)}
    order = {name: n for n, name in enumerate(('点缀', '副旋律', '主旋律'))}
    voices = sorted((t for t in cs.S.tracks if t.name in order), key=lambda t: order[t.name])
    starts: dict = {}
    for t in cs.S.tracks:
        for e in t.notes:
            if isinstance(e['m'], int):
                starts.setdefault(round(e['b'], 3), []).append((t, e))
    for t in voices:
        for e in t.notes:
            if not isinstance(e['m'], int) or e['b'] % 1 or e['b'] % beats not in (0, beats // 2):
                continue
            others = [o['m'] for track, o in starts.get(round(e['b'], 3), []) if track is not t]
            if not any(abs(e['m'] - o) in (1, 13) for o in others):
                continue
            symbol = chord_of.get(int(e['b'] // beats))
            tones = _tones(cs, symbol)[1] if symbol else {e['m'] % 12}
            for move in (1, -1, 2, -2, 3, -3, 4, -4, 5, -5):
                m = e['m'] + move
                if m % 12 in tones and _place(cs, t.instrument, m) == m and not any(abs(m - o) in (1, 13) for o in others):
                    e['m'] = m
                    break
