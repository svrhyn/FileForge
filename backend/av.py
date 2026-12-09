import json
import re
import subprocess
import time

from . import config
from .capabilities import AUDIO_FORMATS, features
from .common import UserError, choice, flag, number, run

INPUT_FORMATS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpeg,mpegts,asf,flv,mp3,wav,aac,flac,ogg,aiff,gif"
INPUT = ["-protocol_whitelist", "file,pipe", "-format_whitelist", INPUT_FORMATS]
VIDEO_ACTIONS = {"video-compress", "video-enhance", "video-convert", "video-trim", "video-crop", "video-gif", "gif-video"}
AUDIO_ACTIONS = {"audio-convert", "audio-trim"}


def media_metadata(source):
    if config.FFPROBE:
        data = run([config.FFPROBE, "-v", "error", *INPUT, "-show_format", "-show_streams", "-of", "json",
                    str(source)], "The file is not supported audio or video.")
        result = json.loads(data)
        streams = result.get("streams", [])
        container = result.get("format", {})
        return {"duration": float(container.get("duration", 0)), "container": container.get("format_name"),
                "streams": streams, "tags": container.get("tags", {})}
    if not config.FFMPEG:
        raise UserError("This tool requires FFmpeg.")
    probe = subprocess.run([config.FFMPEG, "-hide_banner", *INPUT, "-i", str(source)],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
    message = probe.stderr.decode(errors="replace")
    if "Input #" not in message:
        raise UserError("The file is not supported audio or video.")
    duration = re.search(r"Duration: (\d+):(\d+):([\d.]+)", message)
    seconds = int(duration[1]) * 3600 + int(duration[2]) * 60 + float(duration[3]) if duration else 0
    streams = []
    for kind, codec, description in re.findall(r"Stream #.*?: (Video|Audio): ([\w]+)([^\r\n]*)", message):
        if "attached pic" not in description:
            streams.append({"codec_type": kind.lower(), "codec_name": codec})
    return {"duration": seconds, "streams": streams, "container": re.search(r"Input #0, (.+?), from", message)[1]}


def ffmpeg(source_args, options, target, work, cwd=None, duration=0):
    if not config.FFMPEG:
        raise UserError("FFmpeg is not installed.")
    progress = ["-progress", "pipe:1", "-nostats"] if duration else []
    args = [config.FFMPEG, "-hide_banner", "-v", "error", "-nostdin", "-y", *progress, "-filter_threads", "2",
            "-filter_complex_threads", "2", *source_args, *options, "-threads", "2",
            "-fs", str(config.MAX_OUTPUT + 1), str(target)]
    error = "FFmpeg could not process this source with the selected settings. Try compatible codecs or smaller dimensions."
    if not duration:
        run(args, error, cwd=cwd)
    else:
        started = time.monotonic()
        total = round(duration * 1000)
        work.stage("Encoding output", 0, total)
        with subprocess.Popen(args, cwd=cwd, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace") as encoder:
            try:
                for line in encoder.stdout:
                    if line.startswith("out_time_us="):
                        measured = line.partition("=")[2].strip()
                        if measured.isdigit():
                            encoded = min(total, int(measured) // 1000)
                            elapsed = time.monotonic() - started
                            estimate = round(elapsed * (total - encoded) / encoded) if encoded and elapsed >= 1 else None
                            work.stage("Encoding output", encoded, total, estimate)
                if encoder.wait():
                    raise UserError(error)
            finally:
                if encoder.poll() is None:
                    encoder.kill()
    if not target.exists() or target.stat().st_size >= config.MAX_OUTPUT:
        raise UserError("The result reached the configured output limit.")
    media_metadata(target)


def trim(options, duration):
    start = number(options, "start", 0, 0, duration or 21600, float)
    end = number(options, "end", None, 0, duration + .05 if duration else 21600, float)
    if end is not None and end <= start:
        raise UserError("End time must be later than start time.")
    if duration and start >= duration:
        raise UserError("Start time must be before the end of the source.")
    return (["-ss", str(start)] if start else []) + (["-t", str(end - start)] if end is not None else [])


def video_filters(source, options, operation, work):
    filters = []
    if operation == "video-crop":
        width = number(options, "width", None, 2, 8192)
        height = number(options, "height", None, 2, 8192)
        if not width or not height:
            raise UserError("Enter crop width and height in pixels.")
        left = number(options, "left", 0, 0, 8192)
        top = number(options, "top", 0, 0, 8192)
        filters.append(f"crop={width}:{height}:{left}:{top}")
    height = number(options, "resolution", None, 120, 2160)
    if height:
        width = number(options, "width", None, 120, 3840) if operation != "video-crop" else None
        filters.append(f"scale={width or '-2'}:{height}")
        if width:
            filters.append("setsar=1")
    if operation == "video-enhance":
        if flag(options, "stabilize"):
            if not features()["stabilize"]:
                raise UserError("The installed FFmpeg does not provide stabilization.")
            transform = work.folder / "motion.trf"
            transform.unlink(missing_ok=True)
            run([config.FFMPEG, "-hide_banner", "-v", "error", "-nostdin", *INPUT, "-i", str(source),
                 "-map", "0:V:0", "-an", "-vf", "vidstabdetect=result=motion.trf", "-f", "null", "-"],
                "FFmpeg could not analyze motion.", cwd=work.folder)
            # The render runs in the job directory, so the filter never parses a user path.
            filters.insert(0, "vidstabtransform=input=motion.trf:smoothing=10")
        denoise = number(options, "denoise", 0, 0, 12, float)
        sharpen = number(options, "sharpen", 0, 0, 2, float)
        brightness = number(options, "brightness", 0, -1, 1, float)
        contrast = number(options, "contrast", 1, .1, 3, float)
        saturation = number(options, "saturation", 1, 0, 3, float)
        if denoise:
            filters.append(f"hqdn3d={denoise}")
        if sharpen:
            filters.append(f"unsharp=5:5:{sharpen}")
        if (brightness, contrast, saturation) != (0, 1, 1):
            filters.append(f"eq=brightness={brightness}:contrast={contrast}:saturation={saturation}")
    fps = number(options, "fps", None, 1, 120)
    if fps:
        if operation == "video-enhance" and flag(options, "interpolate"):
            if not features()["interpolate"] or fps not in {30, 60}:
                raise UserError("Frame interpolation requires supported FFmpeg filters and 30 or 60 fps.")
            filters.append(f"minterpolate=fps={fps}")
        else:
            filters.append(f"fps={fps}")
    return filters


def process_av(source, name, operation, options, work, index):
    metadata = media_metadata(source)
    if operation == "gif-video" and metadata["container"] != "gif":
        raise UserError("Select an actual GIF file.")
    duration = metadata["duration"]
    if duration > 21600:
        raise UserError("Sources longer than six hours are not supported.")
    inputs = [*INPUT, "-i", str(source)]
    args = trim(options, duration)
    if flag(options, "strip", operation == "metadata-remove"):
        args += ["-map_metadata", "-1", "-map_chapters", "-1"]
    if operation in AUDIO_ACTIONS:
        if not any(stream["codec_type"] == "audio" for stream in metadata["streams"]):
            raise UserError("No audio track was found.")
        extension = choice(options, "format", "mp3", features()["audioFormats"])
        args += ["-map", "0:a:0", "-vn", "-c:a", AUDIO_FORMATS[extension]]
        if extension not in {"wav", "aiff", "flac"}:
            args += ["-b:a", f"{number(options, 'audioBitrate', 192, 8, 512)}k"]
        for key, argument, low, high in [("sampleRate", "-ar", 8000, 96000), ("channels", "-ac", 1, 2)]:
            value = number(options, key, None, low, high)
            if value:
                args += [argument, str(value)]
        volume = number(options, "volume", 100, 0, 300)
        filters = [f"volume={volume / 100}"] if volume != 100 else []
        if flag(options, "normalize"):
            filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")
        if filters:
            args += ["-af", ",".join(filters)]
    elif operation == "metadata-remove":
        extension = choice(options, "sourceFormat", "", list(features()["videoFormats"]) + list(features()["audioFormats"]))
        args += ["-map", "0:v?", "-map", "0:a?", "-c", "copy"]
    else:
        if not any(stream["codec_type"] == "video" and not stream.get("disposition", {}).get("attached_pic")
                   for stream in metadata["streams"]):
            raise UserError("No video track was found.")
        default = "gif" if operation == "video-gif" else "mp4"
        extension = choice(options, "format", default, features()["videoFormats"])
        available = features()["videoFormats"][extension]
        video_codec = choice(options, "videoCodec", available["video"][0], available["video"])
        args += ["-map", "0:V:0", "-c:v", video_codec]
        video_filters_list = video_filters(source, options, operation, work)
        if extension != "gif":
            video_filters_list.append("pad=ceil(iw/2)*2:ceil(ih/2)*2")
            args += ["-pix_fmt", "yuv420p"]
        if video_filters_list:
            args += ["-vf", ",".join(video_filters_list)]
        silence = not available["audio"] or flag(options, "mute") or not any(
            stream["codec_type"] == "audio" for stream in metadata["streams"])
        audio_rate = number(options, "audioBitrate", 128, 16, 512)
        if silence:
            args += ["-an"]
        else:
            audio_codec = choice(options, "audioCodec", available["audio"][0], available["audio"])
            args += ["-map", "0:a:0?", "-c:a", audio_codec]
            if not audio_codec.startswith("pcm") and audio_codec != "flac":
                args += ["-b:a", f"{audio_rate}k"]
        target_size = number(options, "targetMB", None, .05, config.MAX_OUTPUT / config.MIB, float)
        bitrate = number(options, "videoBitrate", None, 25, 70000)
        if target_size:
            if not duration:
                raise UserError("Target size needs a source with a known duration.")
            bitrate = int(target_size * config.MIB * 8 / duration / 1000 * .94) - (0 if silence else audio_rate)
            if bitrate < 25:
                raise UserError("The target is too small for this duration and audio bitrate.")
        if bitrate:
            args += ["-b:v", f"{bitrate}k"]
        elif video_codec in {"libx264", "libx265", "libvpx-vp9", "libsvtav1", "libaom-av1"}:
            quality = number(options, "compression", 27 if operation == "video-compress" else 21, 10, 48)
            args += ["-crf", str(quality)]
            if video_codec in {"libvpx-vp9", "libaom-av1"}:
                args += ["-b:v", "0"]
        elif video_codec != "gif":
            args += ["-q:v", str(number(options, "compression", 26, 10, 48) // 3)]
        if video_codec in {"libx264", "libx265"}:
            args += ["-preset", "fast"]
        if video_codec == "libsvtav1":
            args += ["-preset", "8"]
        if extension in {"mp4", "m4v", "mov"}:
            args += ["-movflags", "+faststart"]
        if extension == "m4v":
            args += ["-f", "mp4"]
    target = work.path(f"{name}.{extension}")
    start = number(options, "start", 0, 0, duration or 21600, float)
    end = number(options, "end", duration, 0, (duration + .05) if duration else 21600, float)
    expected_duration = max(0, end - start)
    cwd = work.folder if operation == "video-enhance" and flag(options, "stabilize") else None
    ffmpeg(inputs, args, target, work, cwd=cwd, duration=expected_duration)
    note = None
    if operation == "video-compress" and target.stat().st_size >= source.stat().st_size:
        note = "This result is not smaller than the original."
    if operation not in AUDIO_ACTIONS and number(options, "targetMB", None, .05, config.MAX_OUTPUT / config.MIB, float):
        if target.stat().st_size > float(options["targetMB"]) * config.MIB:
            note = "The encoder exceeded the estimated target. Try a lower bitrate or smaller resolution."
    work.add(target, source.stat().st_size, note, index)



def merge_av(sources, action, work):
    if len(sources) < 2:
        raise UserError("Select at least two files to merge.")
    if action == "audio-merge":
        inputs = [part for source in sources for part in [*INPUT, "-i", str(source)]]
        segments = "".join(f"[{index}:a:0]aresample=48000,aformat=channel_layouts=stereo[a{index}];"
                           for index in range(len(sources)))
        labels = "".join(f"[a{index}]" for index in range(len(sources)))
        args = ["-filter_complex", f"{segments}{labels}concat=n={len(sources)}:v=0:a=1[out]",
                "-map", "[out]", "-c:a", "libmp3lame", "-b:a", "192k"]
        target = work.path("merged.mp3")
    else:
        clips = []
        for index, source in enumerate(sources):
            metadata = media_metadata(source)
            clip = work.folder / f"clip-{index}.mp4"
            has_audio = any(stream["codec_type"] == "audio" for stream in metadata["streams"])
            if not has_audio and not metadata["duration"]:
                raise UserError("Video without audio must have a known duration to merge.")
            clip_inputs = [*INPUT, "-i", str(source)]
            if not has_audio:
                clip_inputs += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            ffmpeg(clip_inputs, ["-map", "0:V:0", "-map", "0:a:0" if has_audio else "1:a:0",
                                "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30",
                                "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
                                "-c:a", "aac", "-ar", "48000", "-ac", "2", "-af", "apad", "-shortest"], clip, work)
            clips.append(clip)
        listing = work.folder / "concat.txt"
        listing.write_text("".join(f"file {clip.name}\n" for clip in clips), encoding="ascii")
        inputs = ["-protocol_whitelist", "file", "-f", "concat", "-safe", "1", "-i", str(listing)]
        args = ["-c", "copy", "-movflags", "+faststart"]
        target = work.path("merged.mp4")
    ffmpeg(inputs, args, target, work)
    work.add(target, sum(source.stat().st_size for source in sources))
