import io
import math
import re

from PIL import Image, ImageChops, ImageColor, ImageEnhance, ImageFilter, ImageOps, UnidentifiedImageError

from ..capabilities import IMAGE_FORMATS, image_formats
from ..common import UserError, choice, flag, number, option_text

MAX_PIXELS = 32_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS
LOSSY = {"jpg", "webp", "avif", "heic"}
ANIMATED = {"gif", "webp", "png", "tiff", "avif"}


def open_image(source):
    try:
        image = Image.open(source)
        if image.width * image.height > MAX_PIXELS:
            image.close()
            raise UserError("Images are limited to 32 megapixels.")
        return image
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError):
        raise UserError("The file is not a supported image or exceeds 32 megapixels.") from None


def dimensions(image, options, default_scale=1):
    width = number(options, "width", None, 1, 8192)
    height = number(options, "height", None, 1, 8192)
    if width is None and height is None and default_scale == 1:
        return image.size
    if flag(options, "lock", True) or not width or not height:
        scale = min(width / image.width, height / image.height) if width and height else (
            width / image.width if width else height / image.height if height else default_scale)
        width, height = max(1, round(image.width * scale)), max(1, round(image.height * scale))
    if width * height > MAX_PIXELS or max(width, height) > 8192:
        raise UserError("The requested image exceeds 32 megapixels or 8,192 pixels on one side.")
    return width, height


def transform(image, operation, options):
    if operation == "image-crop":
        left = number(options, "left", 0, 0, image.width - 1)
        top = number(options, "top", 0, 0, image.height - 1)
        width = number(options, "width", image.width - left, 1, image.width - left)
        height = number(options, "height", image.height - top, 1, image.height - top)
        return image.crop((left, top, left + width, top + height))
    if operation == "image-rotate":
        angle = number(options, "angle", 90, -360, 360)
        image = image.rotate(-angle, expand=True, resample=Image.Resampling.BICUBIC)
        if flag(options, "flipX"):
            image = ImageOps.mirror(image)
        if flag(options, "flipY"):
            image = ImageOps.flip(image)
        return image
    if operation == "image-background":
        rgba = image.convert("RGBA")
        sample = rgba.getpixel((number(options, "left", 0, 0, rgba.width - 1),
                                number(options, "top", 0, 0, rgba.height - 1)))
        difference = ImageChops.difference(rgba.convert("RGB"), Image.new("RGB", rgba.size, sample[:3]))
        red, green, blue = difference.split()
        distance = ImageChops.lighter(ImageChops.lighter(red, green), blue)
        tolerance = number(options, "tolerance", 28, 0, 255)
        rgba.putalpha(ImageChops.multiply(rgba.getchannel("A"), distance.point(
            [0 if level <= tolerance else 255 for level in range(256)])))
        return rgba
    scale = number(options, "scale", 2, 1, 8) if operation == "image-enhance" else 1
    size = dimensions(image, options, scale)
    if size != image.size:
        image = image.resize(size, Image.Resampling.LANCZOS)
    if operation != "image-enhance":
        return image
    denoise = number(options, "denoise", 0, 0, 3)
    if denoise:
        image = image.filter(ImageFilter.MedianFilter(2 * denoise + 1))
    if flag(options, "autocontrast"):
        rgb = ImageOps.autocontrast(image.convert("RGB"), cutoff=1)
        if "A" in image.getbands():
            rgb.putalpha(image.getchannel("A"))
        image = rgb
    for key, adjustment in [("brightness", ImageEnhance.Brightness), ("contrast", ImageEnhance.Contrast),
                            ("saturation", ImageEnhance.Color)]:
        factor = number(options, key, 100, 0, 250) / 100
        if factor != 1:
            image = adjustment(image).enhance(factor)
    sharpness = number(options, "sharpen", 45, 0, 250)
    return image.filter(ImageFilter.UnsharpMask(radius=1.5, percent=sharpness, threshold=3)) if sharpness else image


def prepare(frame, extension, background):
    if extension not in {"jpg", "bmp"}:
        return frame
    rgba = frame.convert("RGBA")
    paper = Image.new("RGBA", rgba.size, background)
    paper.alpha_composite(rgba)
    return paper.convert("RGB")


def encode(frames, output, extension, quality, metadata, durations, loop):
    settings = dict(metadata)
    if extension in LOSSY:
        settings.update(quality=quality)
    if extension == "png":
        settings.update(optimize=True)
    if extension == "jpg":
        settings.update(optimize=True, progressive=True)
    if extension == "tiff":
        settings.update(compression="tiff_deflate")
    if len(frames) > 1:
        settings.update(save_all=True, append_images=frames[1:])
        if extension != "tiff":
            settings.update(duration=durations, loop=loop)
    frames[0].save(output, format=IMAGE_FORMATS[extension], **settings)


def process_image(source, name, operation, options, work, index):
    frames, durations = [], []
    with open_image(source) as image:
        original_format = next((ext for ext, fmt in IMAGE_FORMATS.items() if fmt == image.format), "png")
        default = "png" if operation in {"image-enhance", "image-background"} else original_format
        extension = choice(options, "format", default, image_formats())
        try:
            background = ImageColor.getrgb(option_text(options, "background", "#ffffff", 30))
            if len(background) != 3:
                raise ValueError()
        except ValueError:
            raise UserError("Choose a valid solid background color.") from None
        quality = number(options, "quality", 80, 10, 100)
        floor = number(options, "minimumQuality", 35, 10, quality)
        target_kb = number(options, "targetKB", None, 1, 1024 * 1024, float)
        if target_kb and extension not in LOSSY:
            raise UserError("Target size requires JPEG, WebP, AVIF, or HEIC output.")
        keep = not flag(options, "strip", operation in {"image-compress", "metadata-remove"})
        count = getattr(image, "n_frames", 1)
        if count > 1 and extension not in ANIMATED and not flag(options, "firstFrame"):
            raise UserError("Choose an animated output format or explicitly export only the first frame.")
        count = 1 if flag(options, "firstFrame") else count
        if count > 200 or image.width * image.height * count > 64_000_000:
            raise UserError("This animation exceeds the frame or total pixel limit.")
        loop = image.info.get("loop", 0)
        for frame_index in range(count):
            image.seek(frame_index)
            durations.append(image.info.get("duration", 100))
            frame = ImageOps.exif_transpose(image).convert("RGBA")
            frame.info.clear()
            frame = transform(frame, operation, options)
            if frame.width * frame.height * count > 64_000_000:
                raise UserError("The requested output exceeds the total animation pixel limit.")
            frames.append(prepare(frame, extension, background))
        metadata = {}
        image.seek(0)
        if keep and extension in {"jpg", "png", "webp", "avif", "heic"}:
            metadata = {key: image.info[key] for key in ["icc_profile"] if image.info.get(key)}
            exif = image.getexif()
            exif.pop(274, None)
            if exif:
                metadata["exif"] = exif.tobytes()
    target = work.path(f"{name}.{extension}")
    encode(frames, target, extension, quality, metadata, durations, loop)
    note = None
    if target_kb and target.stat().st_size > target_kb * 1024:
        while quality > floor and target.stat().st_size > target_kb * 1024:
            quality = max(floor, quality - 5)
            encode(frames, target, extension, quality, metadata, durations, loop)
        if target.stat().st_size > target_kb * 1024:
            note = f"Target not reached at the minimum quality ({floor}). Try smaller dimensions."
    if operation == "image-compress" and target.stat().st_size >= source.stat().st_size:
        note = note or "This result is not smaller than the original."
    work.add(target, source.stat().st_size, note, index)


def image_metadata(source):
    with open_image(source) as image:
        return {"format": image.format, "width": image.width, "height": image.height,
                "mode": image.mode, "frames": getattr(image, "n_frames", 1),
                "exif": {str(key): str(value)[:300] for key, value in image.getexif().items()}}
