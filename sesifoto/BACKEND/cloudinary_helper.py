import io
import os
import cloudinary
import cloudinary.uploader
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

register_heif_opener()

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB per file
ALLOWED_MIMES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/heic",
    "image/heif",
    "image/heic-sequence",
    "image/heif-sequence",
}
HEIC_EXTENSIONS = (".heic", ".heif")
GENERIC_MIMES = {"", "application/octet-stream"}
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "HEIF"}


def init_cloudinary():
    cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
    api_key = os.getenv("CLOUDINARY_API_KEY", "").strip()
    api_secret = os.getenv("CLOUDINARY_API_SECRET", "").strip()

    if not cloud_name or not api_key or not api_secret:
        raise RuntimeError(
            "FATAL: CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, and CLOUDINARY_API_SECRET must be set in .env!"
        )

    cloudinary.config(
        cloud_name=cloud_name,
        api_key=api_key,
        api_secret=api_secret,
        secure=True
    )


def validasi_file_gambar(file_storage):
    nama_file = file_storage.filename or "untitled"

    # 1. Check actual byte size
    file_storage.seek(0, os.SEEK_END)
    ukuran = file_storage.tell()
    file_storage.seek(0)

    if ukuran == 0:
        return False, f"File '{nama_file}' is empty (0 bytes)."

    if ukuran > MAX_FILE_SIZE:
        ukuran_mb = round(ukuran / (1024 * 1024), 2)
        return False, f"File '{nama_file}' ({ukuran_mb} MB) exceeds the 10 MB per-file limit."

    # 2. Check MIME header (allow empty/generic MIME for .heic/.heif filenames; verified by Pillow below)
    mime = (file_storage.mimetype or "").lower()
    is_heic_ext = nama_file.lower().endswith(HEIC_EXTENSIONS)
    if mime not in ALLOWED_MIMES and not (is_heic_ext and mime in GENERIC_MIMES):
        return False, (
            f"Unsupported file format for '{nama_file}' ({file_storage.mimetype}). "
            "Please upload JPG, PNG, WebP, or HEIC."
        )

    # 3. Verify genuine binary image structure using Pillow (+ pillow-heif)
    try:
        img = Image.open(file_storage)
        img.verify()
        format_asli = img.format
    except (UnidentifiedImageError, Exception):
        return False, f"File '{nama_file}' is corrupted or not a valid image."
    finally:
        file_storage.seek(0)

    if format_asli not in ALLOWED_FORMATS:
        return False, (
            f"Image format '{nama_file}' ({format_asli}) is not allowed. "
            "Only JPG, PNG, WebP, and HEIC are supported."
        )

    return True, "Valid"


def _siapkan_stream_upload(file_storage):
    """Konversi HEIC/HEIF ke JPEG agar dapat dirender oleh seluruh browser."""
    file_storage.seek(0)
    try:
        with Image.open(file_storage) as img:
            if img.format != "HEIF":
                file_storage.seek(0)
                return file_storage
            transposed = ImageOps.exif_transpose(img)
            if transposed.mode != "RGB":
                transposed = transposed.convert("RGB")
            buf = io.BytesIO()
            stem = os.path.splitext(file_storage.filename or "photo")[0] or "photo"
            buf.name = f"{stem}.jpg"
            transposed.save(buf, format="JPEG", quality=95)
            buf.seek(0)
            return buf
    finally:
        file_storage.seek(0)


def upload_ke_cloudinary(file_storage, user_id=None, folder=None):
    """Unggah gambar tervalidasi ke Cloudinary dan kembalikan metadata URL + public_id."""
    folder_tujuan = folder or f"sesifoto/bahan/user_{user_id}"
    sumber_upload = _siapkan_stream_upload(file_storage)
    hasil = cloudinary.uploader.upload(
        sumber_upload,
        folder=folder_tujuan,
        resource_type="image",
        unique_filename=True,
        overwrite=False
    )
    return {
        "secure_url": hasil["secure_url"],
        "public_id": hasil["public_id"]
    }


def hapus_dari_cloudinary(public_id):
    hasil = cloudinary.uploader.destroy(
        public_id,
        resource_type="image",
        invalidate=True
    )
    return hasil.get("result") == "ok"
