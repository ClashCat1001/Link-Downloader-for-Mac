"""Lossless Apple-compatible encapsulation for HEVC tracks tagged hev1 in MP4."""
import json
import os
import stat
import subprocess
import tempfile

from .config import ffmpeg_path
from .proc_job import run_ffmpeg

_PARAMETER_TYPES = {32, 33, 34}   # VPS, SPS, PPS


def _parameter_sets(extradata):
    # ffprobe prints rows of hex followed by two spaces and an ASCII preview.
    config = bytes.fromhex(' '.join(row.partition(': ')[2].split('  ', 1)[0]
                                    for row in extradata.splitlines()))
    if len(config) < 23 or config[0] != 1:
        raise ValueError('HEVC 轨道缺少有效的解码配置')
    length_size = (config[21] & 3) + 1
    offset, units, types = 23, set(), set()
    for _ in range(config[22]):
        if offset + 3 > len(config):
            raise ValueError('HEVC 解码配置不完整')
        kind = config[offset] & 63
        count = int.from_bytes(config[offset + 1:offset + 3], 'big')
        offset += 3
        for _ in range(count):
            size = int.from_bytes(config[offset:offset + 2], 'big')
            start, end = offset + 2, offset + 2 + size
            if size < 2 or end > len(config) or ((config[start] >> 1) & 63) != kind:
                raise ValueError('HEVC 解码配置包含无效参数')
            if kind in _PARAMETER_TYPES:
                types.add(kind)
                units.add(config[start:end])
            offset = end
    if types != _PARAMETER_TYPES or offset != len(config):
        raise ValueError('HEVC 解码配置缺少完整的 VPS、SPS 或 PPS')
    return length_size, units


def _check_samples(video, packet_list, length_size, parameter_sets, should_stop):
    """Only remove in-band parameter sets that are already in the track's hvcC."""
    max_parameter_size = max(map(len, parameter_sets))
    with open(packet_list, encoding='utf-8') as packets, open(video, 'rb') as source:
        found = False
        file_size = os.fstat(source.fileno()).st_size
        for line in packets:
            if should_stop():
                raise InterruptedError('cancelled')
            parts = line.strip().split('|')
            if 'side_data_type=New Extradata' in parts:
                raise ValueError('视频使用了中途变更的 HEVC 解码配置')
            fields = dict(part.split('=', 1) for part in parts if '=' in part)
            if not fields:
                continue
            position = int(fields.get('pos', -1))
            end = position + int(fields.get('size', 0))
            if not 0 <= position < end <= file_size:
                raise ValueError('无法核对 HEVC 样本的位置')
            found = True
            while position < end:
                source.seek(position)
                header = source.read(length_size + 2)
                size = int.from_bytes(header[:length_size], 'big')
                position += length_size + size
                if len(header) != length_size + 2 or size < 2 or position > end:
                    raise ValueError('无法核对 HEVC 样本里的参数')
                kind = (header[length_size] >> 1) & 63
                if kind in _PARAMETER_TYPES and (size > max_parameter_size
                                                  or header[length_size:] + source.read(size - 2) not in parameter_sets):
                    raise ValueError('视频含有轨道配置之外的 HEVC 参数')
        if not found:
            raise ValueError('没有找到可核对的 HEVC 视频样本')


def normalize(path, on_start, should_stop):
    """Rewrite completed hev1 tracks to hvc1 and atomically publish the remux."""
    if not path.lower().endswith('.mp4') or not os.path.isfile(path):
        return False
    ffmpeg = ffmpeg_path()
    ffprobe = ffmpeg_path('ffprobe', alongside=ffmpeg)
    if not ffmpeg or not ffprobe:
        return False

    source_stat = os.stat(path)
    probe = [ffprobe, '-v', 'error']
    try:
        info = subprocess.check_output([*probe, '-select_streams', 'v', '-show_data',
                                        '-show_entries', 'stream=index,codec_name,codec_tag_string,extradata',
                                        '-of', 'json', '-i', path], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       timeout=15)
    except subprocess.CalledProcessError:
        return False
    tracks = [track for track in json.loads(info).get('streams', ())
              if track.get('codec_name') == 'hevc' and track.get('codec_tag_string') == 'hev1']
    if not tracks:
        return False
    if should_stop():
        raise InterruptedError('cancelled')
    on_start()
    with tempfile.TemporaryDirectory(prefix='.hevc-', dir=os.path.dirname(os.path.abspath(path))) as workspace:
        packets = os.path.join(workspace, 'packets.txt')
        output = os.path.join(workspace, 'video.mp4')
        args = []
        for track in tracks:
            length_size, parameter_sets = _parameter_sets(track.get('extradata', ''))
            index = track['index']
            run_ffmpeg([*probe, '-select_streams', str(index), '-show_packets',
                        '-show_entries', 'packet=size,pos:packet_side_data=side_data_type',
                        '-of', 'compact=p=0', '-o', packets, '-i', path], should_stop=should_stop)
            _check_samples(path, packets, length_size, parameter_sets, should_stop)
            args += [f'-tag:{index}', 'hvc1', f'-bsf:{index}', 'filter_units=remove_types=32|33|34']
        run_ffmpeg([ffmpeg, '-hide_banner', '-v', 'error', '-xerror', '-i', path, '-map', '0', '-c', 'copy',
                    *args, '-strict', 'unofficial', '-movflags', '+faststart', output], should_stop=should_stop)
        if should_stop():
            raise InterruptedError('cancelled')
        current = os.stat(path)
        if not os.path.samestat(source_stat, current) or (source_stat.st_size, source_stat.st_mtime_ns) != (
                current.st_size, current.st_mtime_ns):
            raise RuntimeError('原视频在处理期间发生了变化')
        os.chmod(output, stat.S_IMODE(source_stat.st_mode))
        os.replace(output, path)
    return True
