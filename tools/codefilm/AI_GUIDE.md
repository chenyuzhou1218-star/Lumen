# Making a short film with CodeFilm

A film is `film.json`. CodeFilm renders each shot with Code3D, writes the music with CodeSound, reads the narration with a Windows voice, and cuts it all into `out/film.mp4` with subtitles.

## The way of working

1. Write down what the film is for, who watches it, and how long it is. One idea.
2. `plan` with the user's sentence gives a first storyboard by rule. Then write it properly yourself:
   - A shot is a picture the camera moves over: `scene`, `seconds`, `move` (推近 拉远 左移 右移 静止), `say` (the narration), `text` (the subtitle, by default what is said).
   - Use the ready scenes when they fit. For anything else, write a Code3D scene file in the project (for example `scenes/my_shot.py`, written with Code3D's c3d kit and following Code3D's guide) and give its path as `scene`. Render it with Code3D first and look at it before it goes into the film.
   - Narration: short sentences, one per shot, said in about the shot's length. Never invent facts, names or figures about the user's product or story: ask, or keep to what they said.
3. `build --quality draft` and look at `out/shots.png`, every shot. Fix the weakest, build again.
4. `build --quality final` once at the end: it renders at 1920×1080 and takes much longer.

## film.json

```json
{"title": "片名", "subtitle": "", "style": "古风",
 "music": {"style": "古风", "seed": 3},
 "voice": {"on": true, "name": "", "rate": 0},
 "shots": [{"scene": "山水晨雾", "seconds": 6, "move": "推近", "say": "山河依旧"}],
 "end": "谢谢观看"}
```

A shot's picture can come from three places: `scene` (a ready one or a Code3D file), `picture` (the user's own photo, any size, any way up) or `video` (their own clip, with `trim`: where it starts). **For a real shop, product or person use their own photos and clips, not a 3D scene that stands for them.** `audio` on a shot is a recording of theirs, used instead of the computer's voice. `shape` is `16:9`, `9:16` (phones, short-video sites) or `1:1`.

`music` may be `{"file": "song.wav"}` for the user's own, or `null` for none. Music styles are CodeSound's. A shot grows to fit its narration. The music steps back while the voice speaks.

## A voice-over on its own

When the user wants text read aloud without a film (a narration track, a voice for a video they cut themselves, an audio file):
`maker_run tool=codefilm action=voice project=<folder for the files> args={"text": "...", "sentences": true}` (command line:
`codefilm voice <folder> --text-file words.txt --sentences`). It uses the voices installed on this computer, offline and free.
`voice` is a name from `args={"list": true}` (empty: the system default), `rate` -10 to 10, `volume` 0 to 100, `name` the file
name. With `sentences` each sentence is its own take and `.srt` / `.vtt` subtitles come out timed to the real recording, which CodeCut
can put on a video (video_edit subtitles). An MP3 comes beside the WAV when ffmpeg is there; nothing is overwritten.

The computer's own voice: on Windows Microsoft says nothing clear about commercial use. On a Mac Apple does: its system voices are for personal, non-commercial work only, and not for anything published or shared in public (macOS licence, 2 F). When the film is for an advertisement, a client or - on a Mac - to be published at all, say so, and offer to leave the narration as subtitles or use a recording.

Say in your report what you saw in the shots and what you changed. Whether the film moves anyone is the user's to judge.

Write everything the person will read (titles, slide and page text, narration, labels) in the language they wrote to you in; use 中文 only when they did. The examples and theme names in this guide being 中文 is not a reason to answer in 中文.
