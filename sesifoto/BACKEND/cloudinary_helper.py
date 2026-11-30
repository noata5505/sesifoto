import os
import cloudinary
import cloudinary.uploader
from PIL import Image, UnidentifiedImageError

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB per file
ALLOWED_MIMES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


def init_cloudinary():
    cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
    api_key = os.getenv("CLOUDINARY_API_KEY", "").strip()
    api_secret = os.getenv("CLOUDINARY_API_SECRET", "").strip()

    if not cloud_name or not api_key or not api_secret:
        raise RuntimeError(
            "FATAL: CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, dan CLOUDINARY_API_SECRET wajib diisi di .env!"
        )

    cloudinary.config(
        cloud_name=cloud_name,
        api_key=api_key,
        api_secret=api_secret,
        secure=True
    )


def validasi_file_gambar(file_storage):
    nama_file = file_storage.filename or "tanpa_nama"

    # 1. Cek ukuran asli dalam byte
    file_storage.seek(0, os.SEEK_END)
    ukuran = file_storage.tell()
    file_storage.seek(0)

    if ukuran == 0:
        return False, f"File '{nama_file}' kosong (0 byte)."

    if ukuran > MAX_FILE_SIZE:
        ukuran_mb = round(ukuran / (1024 * 1024), 2)
        return False, f"Ukuran '{nama_file}' ({ukuran_mb} MB) melebihi batas maksimal 5 MB per file."

    # 2. Cek MIME header dari browser
    if file_storage.mimetype not in ALLOWED_MIMES:
        return False, f"Format MIME '{nama_file}' ({file_storage.mimetype}) tidak didukung. Gunakan JPG, PNG, atau WEBP."

    # 3. Validasi struktur biner gambar asli menggunakan Pillow
    try:
        img = Image.open(file_storage)
        img.verify()
        format_asli = img.format
    except (UnidentifiedImageError, Exception):
        return False, f"File '{nama_file}' rusak atau bukan file gambar asli."
    finally:
        file_storage.seek(0)

    if format_asli not in ALLOWED_FORMATS:
        return False, f"Format gambar '{nama_file}' ({format_asli}) ditolak. Hanya JPG, PNG, dan WEBP yang diizinkan."

    return True, "Valid"


def upload_ke_cloudinary(file_storage, user_id=None, folder=None):
    """Unggah gambar tervalidasi ke Cloudinary dan kembalikan metadata URL + public_id."""
    folder_tujuan = folder or f"sesifoto/bahan/user_{user_id}"
    hasil = cloudinary.uploader.upload(
        file_storage,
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
