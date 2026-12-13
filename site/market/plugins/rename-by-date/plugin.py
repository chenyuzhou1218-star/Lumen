"""按拍摄日期给图片改名：拍摄于 2024-05-01 10:20:30 的图片改成 20240501_102030.jpg。

预览只列出将要做的改名，不动文件；改名才真改。只看文件夹第一层，不进子文件夹。
拍摄日期优先读 EXIF：DateTimeOriginal → DateTimeDigitized → DateTime → 文件修改时间。
重名时追加 _2、_3……，从不覆盖已有文件。
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from kit import Action, Field, Plugin, Stop, done, path_of

IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.tif', '.tiff', '.webp', '.heic', '.heif'}
EXIF_DATETIME = 306                 # 主 IFD 里的修改时间
EXIF_IFD = 0x8769                   # 指向拍摄信息的子 IFD
EXIF_DATE_ORIGINAL = 36867          # 拍摄时间
EXIF_DATE_DIGITIZED = 36868         # 数字化时间
EXIF_FORMAT = '%Y:%m:%d %H:%M:%S'


def _shot_time(path: Path) -> tuple[datetime, str, bool]:
    """返回 (拍摄时间, 日期来源, 是否读到了 EXIF)。读不到 EXIF 时用文件修改时间。"""
    try:
        from PIL import Image
    except ImportError:
        Image = None
    if Image is not None:
        try:
            with Image.open(path) as img:
                exif = img.getexif()
                sub = exif.get_ifd(EXIF_IFD) if exif else {}
            candidates = [
                (sub.get(EXIF_DATE_ORIGINAL), 'EXIF 拍摄时间'),
                (sub.get(EXIF_DATE_DIGITIZED), 'EXIF 数字化时间'),
                (exif.get(EXIF_DATETIME) if exif else None, 'EXIF 修改时间'),
            ]
            for value, source in candidates:
                if not value:
                    continue
                try:
                    return datetime.strptime(str(value).strip()[:19], EXIF_FORMAT), source, True
                except ValueError:
                    continue  # 比如 0000:00:00，继续找下一个
        except Exception:
            pass  # 打不开或不是 EXIF 能读的格式，下面用文件时间
    return datetime.fromtimestamp(path.stat().st_mtime), '文件修改时间', False


def _plan(folder: Path):
    """算出每张图片的新名字。返回 (计划 [(原路径, 新文件名, 日期来源)], 图片数, 跳过的非图片数, 提醒)。"""
    try:
        entries = list(folder.iterdir())
    except OSError as e:  # 没有读取权限、网络盘断开……用话说清楚，不直接报错
        raise Stop(f'读不了这个文件夹：{e.strerror or e}') from e
    files = [p for p in entries if p.is_file()]
    images = sorted((p for p in files if p.suffix.lower() in IMAGE_EXTS), key=lambda p: p.name.lower())
    taken = {p.name.lower() for p in entries}     # 文件和子文件夹的名字都算占用：新名字不会和子文件夹撞上
    plan, warnings = [], []
    for p in images:
        when, source, from_exif = _shot_time(p)
        if not from_exif:
            warnings.append(f'{p.name}：读不到拍摄时间，用了{source}')
        base = when.strftime('%Y%m%d_%H%M%S')
        ext = p.suffix.lower()
        name = f'{base}{ext}'
        n = 2
        # 与别的文件撞名就加序号；和自己原名相同（只是大小写不同）不算撞名
        while name.lower() in taken and name.lower() != p.name.lower():
            name = f'{base}_{n}{ext}'
            n += 1
        taken.add(name.lower())
        plan.append((p, name, source))
    skipped = len(files) - len(images)
    return plan, len(images), skipped, warnings


def preview(a: dict, out: Path) -> dict:
    """a: folder（图片所在文件夹）。out: 结果存放处。只列出计划，不改文件。"""
    folder = path_of(a, 'folder')
    if not folder.is_dir():
        raise Stop('这不是一个文件夹，请选择存放图片的文件夹')
    plan, n_images, skipped, warnings = _plan(folder)
    rows = [['原文件名', '新文件名', '日期来源']]
    rows += [[p.name, name, source] for p, name, source in plan]
    changing = sum(1 for p, name, _ in plan if p.name != name)
    return done(
        f'找到 {n_images} 张图片，其中 {changing} 张将改名，{n_images - changing} 张已经是这个名字',
        f'另有 {skipped} 个非图片文件，不动',
        '这只是预览，没有改动任何文件；确认后用“真改名”。',
        table=rows,
        warnings=warnings,
    )


def rename(a: dict, out: Path) -> dict:
    """a: folder（图片所在文件夹）。out: 结果存放处。真的改名，并把记录写进 out。"""
    folder = path_of(a, 'folder')
    if not folder.is_dir():
        raise Stop('这不是一个文件夹，请选择存放图片的文件夹')
    plan, n_images, skipped, warnings = _plan(folder)
    rows = [['原文件名', '新文件名', '日期来源', '结果']]
    renamed = kept = 0
    for p, name, source in plan:
        if p.name == name:
            rows.append([p.name, name, source, '名字不变'])
            kept += 1
            continue
        target = p.with_name(name)
        if target.exists() and target.name.lower() != p.name.lower():
            # 计划时已避开；这里再查一次，宁可跳过也不覆盖
            rows.append([p.name, name, source, '跳过：目标已存在'])
            warnings.append(f'{p.name}：目标 {name} 已存在，没有改')
            continue
        try:
            os.rename(p, target)
            rows.append([p.name, name, source, '已改名'])
            renamed += 1
        except OSError as e:
            rows.append([p.name, name, source, f'失败：{e}'])
            warnings.append(f'{p.name}：改名失败（{e}）')
    log = out / '改名记录.csv'
    log.write_text('\n'.join(','.join(str(c) for c in r) for r in rows), encoding='utf-8-sig')
    return done(
        f'找到 {n_images} 张图片：改名 {renamed} 张，名字不变 {kept} 张',
        f'另有 {skipped} 个非图片文件，没有动',
        f'改名记录：{log.name}',
        files=[log],
        table=rows,
        warnings=warnings,
    )


def _sample(out: Path) -> dict:
    """做一个样例文件夹（在 out 里面），不碰用户的文件。"""
    from datetime import datetime as dt
    from PIL import Image

    folder = out / '样例'
    folder.mkdir(exist_ok=True)

    def make(name: str, fmt: str, exif_time: str | None = None, field: int = EXIF_DATE_ORIGINAL,
             mtime: datetime | None = None):
        p = folder / name
        img = Image.new('RGB', (40, 30), (120, 160, 200))
        if exif_time:
            ex = Image.Exif()
            if field == EXIF_DATETIME:
                ex[EXIF_DATETIME] = exif_time
            else:
                ex.get_ifd(EXIF_IFD)[field] = exif_time
            img.save(p, fmt, exif=ex.tobytes())
        else:
            img.save(p, fmt)
        if mtime:
            ts = mtime.timestamp()
            os.utime(p, (ts, ts))

    make('IMG_1.jpg', 'JPEG', '2024:05:01 10:20:30')                       # → 20240501_102030.jpg
    make('IMG_2.jpg', 'JPEG', '2024:05:01 10:20:30')                       # 同一时间 → _2 被子文件夹占了 → 20240501_102030_3.jpg
    make('20240501_102030.jpg', 'JPEG', None, mtime=dt(2020, 3, 4, 5, 6, 7))  # 已占用名字，自己变成 20200304_050607.jpg
    make('pic.JPEG', 'JPEG', '2022:07:07 07:07:07', field=EXIF_DATETIME)     # 只有修改时间 → 20220707_070707.jpeg
    make('photo.png', 'PNG', None, mtime=dt(2023, 1, 2, 3, 4, 5))           # 无 EXIF → 20230102_030405.png
    (folder / '说明.txt').write_text('不是图片', encoding='utf-8')          # 非图片，不动
    sub = folder / '子文件夹'
    sub.mkdir(exist_ok=True)
    (folder / '20240501_102030_2.jpg').mkdir(exist_ok=True)                 # 和新名字同名的子文件夹：IMG_2 要让开它
    make('子文件夹/inner.jpg', 'JPEG', '2019:01:01 00:00:00')               # 子文件夹不动
    return {'folder': str(folder)}


PLUGIN = Plugin('rename-by-date', '按拍摄日期改名', '文件', '把图片按拍摄日期改成 20240501_102030.jpg 这样的名字', [
    Action('preview', '预览改名', [
        Field('folder', '图片文件夹', 'folder'),
    ], preview, sample={'_setup': _sample}),
    Action('rename', '真改名', [
        Field('folder', '图片文件夹', 'folder'),
    ], rename, sample={'_setup': _sample}, changes=True),
])
