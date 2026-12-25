# CodeSound

选一个风格、一个长度，得到一首完整的配乐；也能写音效，也能让 AI 按你的描述写歌。全部声音在本机现算：不用采样，不用下载，不用模型，不联网。

**打开：** 在 Lumen 的“插件”里点 CodeSound。

## 三步做一首

1. 左边“作曲”：选风格（14 种）、长度（8 秒到 15 分钟）、要不要能循环、多响。
2. 点“作曲”。不喜欢就点“换一首”。哪个声部太响，去“混音”里拉。
3. 点“导出”，存成 MP3、M4A、OGG、WAV、MIDI，或者每个声部各一个 WAV。

## 能做到的

- **长度是准的。** 要 30 秒，文件就是 30.0 秒，配视频不用再剪。循环曲首尾相接没有接缝，长度会凑成整小节。
- **响度是平台认的。** 按国际标准（BS.1770，LUFS）量，“平台”就是 −14 LUFS，最高点留 1 dB，转成 MP3 不破音。
- **曲子合规矩。** 旋律在重拍上落在和弦音上，有主题、应答、高潮、再现，最后回到主音。
- **54 种乐器、26 种鼓、40 种音效。** 有钢琴、弦乐、铜管、合成器，也有古筝、琵琶、二胡、竹笛、唢呐、笙、编钟；雨、风、火、海浪可以无缝循环。
- **MIDI 进、MIDI 出。** 导入别人的 MIDI 换乐器演奏，导出的能放进编曲软件接着改。

## 做不到的

- 不能唱歌，没有人声歌词。
- 乐器是合成出来的，像，但不是真人录音。要乱真的弦乐和人声，请用专门的音源。
- 它量得出太响、发闷、走调、撞音，量不出好不好听。这个要靠你的耳朵。

## 商用

成品归你，可以商用，不用署名，详见 [授权说明.md](授权说明.md)。要注意一件事：**同样的风格、长度和编号，谁按都是同一首。** 要独一份的，就在“代码”里改几个音，或者让 AI 按你的意思写。

## 命令行

```bash
python codesound.py new mysong --style 古风 --seconds 30 --seed 3 --level 平台
python codesound.py render mysong --quality final --stems      # 视频用加 --rate 48000
python codesound.py export mysong --format mp3
python codesound.py midi mysong
python codesound.py measure 别人的.wav                          # 量任何一个 WAV 的响度和频段
python -m unittest discover -s tests                           # 测试
```

一首 30 秒的曲子，试听大约 15 秒做好，成品大约 40 秒。成品在 `out/`。AI 的写法见 [AI_GUIDE.md](AI_GUIDE.md)，在 Lumen 里输入 `@CodeSound` 就能用。
