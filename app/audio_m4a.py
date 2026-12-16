"""Publish streamed audio in a regular M4A container for macOS Music."""
import os
import stat
import struct
import tempfile

from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.utils import DownloadCancelled

from .config import ffmpeg_path
from .proc_job import run_ffmpeg

MUX_ARGS = ('-f', 'ipod', '-movflags', '+faststart')


def _needs_mux(path):
    """Detect DASH branding or fragment boxes without reading the media payload."""
    with open(path, 'rb') as source:
        end = os.fstat(source.fileno()).st_size
        position = 0
        fragmented_brand = False
        while position + 8 <= end:
            source.seek(position)
            size, kind = struct.unpack('>I4s', source.read(8))
            header_size = 8
            if size == 1:
                size = int.from_bytes(source.read(8), 'big')
                header_size = 16
            elif size == 0:
                size = end - position
            if not header_size <= size <= end - position:
                break
            if kind == b'moof':
                return True
            if kind == b'ftyp' and size >= header_size + 8:
                # Stream brands live in ftyp, separate from the actual sample layout.
                brands = source.read(min(size - header_size, 4096))
                fragmented_brand = brands[:4] in (b'iso5', b'dash') or b'dash' in (
                    brands[i:i + 4] for i in range(8, len(brands), 4))
            position += size
    return fragmented_brand


class AppleM4aPP(PostProcessor):
    def __init__(self, *, resuming):
        super().__init__()
        self.resuming = resuming

    def run(self, info):
        if info.get('ext') != 'm4a' or not (self.resuming or info.get('__real_download')):
            return [], info
        path = os.path.abspath(info['filepath'])
        should_stop = self.get_param('vd_should_stop')
        try:
            if _needs_mux(path):
                self._mux(path, should_stop)
                self.to_screen('已无损封装为兼容 macOS Music 的 M4A')
        except InterruptedError:
            raise DownloadCancelled('cancelled') from None
        except (OSError, RuntimeError, struct.error) as error:
            self.report_warning(f'M4A 兼容性处理失败，已保留下载的音频：{error}')
        return [], info

    @staticmethod
    def _mux(path, should_stop):
        if should_stop():
            raise InterruptedError('cancelled')
        ffmpeg = ffmpeg_path()
        if not ffmpeg:
            raise RuntimeError('没有找到 FFmpeg')

        source = os.stat(path)
        with tempfile.TemporaryDirectory(prefix='.m4a-', dir=os.path.dirname(path)) as workspace:
            output = os.path.join(workspace, 'audio.m4a')
            run_ffmpeg([ffmpeg, '-hide_banner', '-v', 'error', '-xerror', '-i', path,
                        '-map', '0', '-c', 'copy', *MUX_ARGS, output], should_stop=should_stop)
            if should_stop():
                raise InterruptedError('cancelled')
            current = os.stat(path)
            if not os.path.samestat(source, current) or (source.st_size, source.st_mtime_ns) != (
                    current.st_size, current.st_mtime_ns):
                raise RuntimeError('原音频在处理期间发生了变化')
            os.chmod(output, stat.S_IMODE(source.st_mode))
            os.utime(output, ns=(source.st_atime_ns, source.st_mtime_ns))
            os.replace(output, path)
