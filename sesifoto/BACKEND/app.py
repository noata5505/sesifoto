import base64
import uuid
import hmac
import hashlib
import os
import re
from datetime import datetime, timedelta, timezone
from functools import wraps
import requests

import jwt
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_bcrypt import Bcrypt
from flask_cors import CORS
from sqlalchemy import update

from models import User, db, Jasa, Pesanan
from cloudinary_helper import (
    init_cloudinary,
    validasi_file_gambar,
    upload_ke_cloudinary,
    hapus_dari_cloudinary
)

load_dotenv(override=True)

DATABASE_URL = os.getenv("DATABASE_URL")
JWT_SECRET = os.getenv("JWT_SECRET_KEY")
MIDTRANS_SERVER_KEY = os.getenv("MIDTRANS_SERVER_KEY", "").strip()
MIDTRANS_SIGNATURE_KEY = os.getenv(
    "MIDTRANS_SIGNATURE_KEY", MIDTRANS_SERVER_KEY).strip()

if not DATABASE_URL or not JWT_SECRET or not MIDTRANS_SERVER_KEY:
    raise RuntimeError(
        "FATAL: DATABASE_URL, JWT_SECRET_KEY, dan MIDTRANS_SERVER_KEY wajib diisi di file .env!"
    )

init_cloudinary()

IS_PRODUCTION = os.getenv("MIDTRANS_IS_PRODUCTION", "false").lower() == "true"
MIDTRANS_SNAP_URL = (
    "https://app.midtrans.com/snap/v1/transactions"
    if IS_PRODUCTION
    else "https://app.sandbox.midtrans.com/snap/v1/transactions"
)

app = Flask(__name__)

app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URL
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
# Batas total ukuran 1 batch request multi-upload (misal maks 5 file x 5 MB = 25 MB)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024

CORS(
    app,
    resources={
        r"/api/*": {
            "origins": ["http://127.0.0.1:5500", "http://localhost:5500"],
            "methods": ["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            "allow_headers": ["Content-Type", "Authorization"]
        }
    }
)

db.init_app(app)
bcrypt = Bcrypt(app)


def isi_jasa_awal():
    if Jasa.query.count() == 0:
        daftar_jasa = [
            Jasa(
                slug="pas-foto",
                nama="Jasa Pas Foto",
                deskripsi="Pembuatan dan penyesuaian pas foto.",
                harga=15000,
                estimasi_hari=1
            ),
            Jasa(
                slug="request-edit",
                nama="Jasa Request Edit Foto",
                deskripsi="Edit foto produk katalog, pre-wedding, atau kebutuhan visual lainnya sesuai tema yang kamu minta.",
                harga=50000,
                estimasi_hari=3
            ),
            Jasa(
                slug="restorasi-foto",
                nama="Jasa Restorasi Foto",
                deskripsi="Perbaikan foto lama, buram, berjamur, atau sobek menjadi jernih dan tajam kembali.",
                harga=35000,
                estimasi_hari=2
            )
        ]
        db.session.add_all(daftar_jasa)
        db.session.commit()


with app.app_context():
    db.create_all()
    isi_jasa_awal()


# ======= JWT & ROLE ======= #

def buat_token(user_id):
    payload = {
        "sub": str(user_id),
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(hours=24)
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def wajib_login(f):
    @wraps(f)
    def pembungkus(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")

        if not auth_header.startswith("Bearer "):
            return jsonify({
                "status": False,
                "message": "Token autentikasi tidak ditemukan."
            }), 401

        token = auth_header.split(" ")[1]

        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
            user = db.session.get(User, int(payload["sub"]))

            if not user:
                return jsonify({
                    "status": False,
                    "message": "Pengguna tidak ditemukan!"
                }), 401

        except jwt.ExpiredSignatureError:
            return jsonify({
                "status": False,
                "message": "Sesi telah berakhir!"
            }), 401
        except (jwt.InvalidTokenError, ValueError):
            return jsonify({
                "status": False,
                "message": "Token tidak valid."
            }), 401

        return f(user, *args, **kwargs)
    return pembungkus


def wajib_staff(f):
    @wraps(f)
    @wajib_login
    def pembungkus(user, *args, **kwargs):
        if user.role not in ("admin", "editor"):
            return jsonify({
                "status": False,
                "message": "Akses ditolak! Hanya admin atau editor yang diizinkan."
            }), 403
        return f(user, *args, **kwargs)
    return pembungkus


# ======= ERROR HANDLER GLOBAL ======= #

@app.errorhandler(404)
def tidak_ditemukan(e):
    return jsonify({"status": False, "message": "Endpoint tidak ditemukan."}), 404


@app.errorhandler(405)
def metode_salah(e):
    return jsonify({"status": False, "message": "Metode HTTP tidak diizinkan."}), 405


@app.errorhandler(413)
def file_terlalu_besar(e):
    return jsonify({
        "status": False,
        "message": "Total ukuran upload melebihi batas maksimal 25 MB dalam satu kali kirim."
    }), 413


# ======= PUBLIK ======= #

@app.route("/api/status", methods=["GET"])
def cekstatus():
    return jsonify({
        "status": "online",
        "aplikasi": "SESIFOTO API",
        "versi": "1.1"
    }), 200


@app.route("/api/jasa", methods=["GET"])
def ambil_jasa():
    semua_jasa = Jasa.query.filter_by(aktif=True).order_by(Jasa.id.asc()).all()
    return jsonify({
        "status": True,
        "data": [j.to_dict() for j in semua_jasa]
    }), 200


@app.route("/api/daftar", methods=["POST"])
def daftar():
    data = request.get_json(silent=True) or {}
    nama = str(data.get("nama", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if len(nama) < 2:
        return jsonify({"status": False, "message": "Nama minimal 2 karakter."}), 400
    if not re.match(r"^\S+@\S+\.\S+$", email):
        return jsonify({"status": False, "message": "Format email tidak valid."}), 400
    if len(password) < 8:
        return jsonify({"status": False, "message": "Password minimal 8 karakter."}), 400

    if User.query.filter_by(email=email).first():
        return jsonify({"status": False, "message": "Email sudah terdaftar."}), 409

    hashed = bcrypt.generate_password_hash(password).decode("utf-8")
    user_baru = User(nama=nama, email=email,
                     password_hash=hashed, role="customer")
    db.session.add(user_baru)
    db.session.commit()
    token = buat_token(user_baru.id)

    return jsonify({
        "status": True,
        "message": "Pendaftaran berhasil!",
        "token": token,
        "user": user_baru.to_dict()
    }), 201


@app.route("/api/masuk", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    user = User.query.filter_by(email=email).first()
    if not user or not bcrypt.check_password_hash(user.password_hash, password):
        return jsonify({"status": False, "message": "Email atau password salah!"}), 401

    token = buat_token(user.id)
    return jsonify({
        "status": True,
        "token": token,
        "user": user.to_dict()
    }), 200


@app.route("/api/midtrans/webhook", methods=["POST"])
def midtrans_webhook():
    data = request.get_json(silent=True) or {}

    order_id = str(data.get("order_id", ""))
    status_code = str(data.get("status_code", ""))
    total_harga = str(data.get("gross_amount", ""))
    signature_client = str(data.get("signature_key", ""))
    status_transaksi = str(data.get("transaction_status", ""))
    fraud_status = str(data.get("fraud_status", ""))

    bahan_hash = f"{order_id}{status_code}{total_harga}{MIDTRANS_SIGNATURE_KEY}".encode(
        "utf-8")
    signature_asli = hashlib.sha512(bahan_hash).hexdigest()

    if not hmac.compare_digest(signature_asli, signature_client):
        return jsonify({"status": False, "message": "Signature tidak valid!"}), 403

    pesanan = Pesanan.query.filter_by(order_id=order_id).first()
    if not pesanan:
        return jsonify({"status": False, "message": "Pesanan tidak ditemukan."}), 404

    try:
        if int(float(total_harga)) != pesanan.total_harga:
            return jsonify({"status": False, "message": "Format tidak valid!"}), 400
    except ValueError:
        return jsonify({"status": False, "message": "Format tidak valid!"}), 400

    lunas = (
        status_transaksi == "settlement"
        or (status_transaksi == "capture" and fraud_status == "accept")
    )

    if lunas:
        stmt = (
            update(Pesanan)
            .where(Pesanan.id == pesanan.id, Pesanan.status_pembayaran != "lunas")
            .values(status_pembayaran="lunas", status_pengerjaan="antrean")
        )
        db.session.execute(stmt)
        db.session.commit()

    elif status_transaksi in ("deny", "cancel", "expire"):
        if pesanan.status_pembayaran == "belum_bayar":
            pesanan.status_pembayaran = "gagal" if status_transaksi in (
                "deny", "cancel") else "kedaluwarsa"
            pesanan.status_pengerjaan = "dibatalkan"
            db.session.commit()

    return jsonify({"status": True, "message": "Notifikasi webhook diproses."}), 200


# ======= UPLOAD & HAPUS FOTO (CLOUDINARY) ======= #

@app.route("/api/upload", methods=["POST"])
@wajib_login
def upload_foto(user):
    files = request.files.getlist("files") or request.files.getlist("photos")

    if not files or all(f.filename == "" for f in files):
        return jsonify({
            "status": False,
            "message": "Tidak ada file foto yang dikirim."
        }), 400

    if len(files) > 5:
        return jsonify({
            "status": False,
            "message": "Maksimal 5 file per upload. Untuk puluhan foto mentah, silakan gunakan opsi link Google Drive."
        }), 400

    # Validasi seluruh file lebih dulu sebelum mulai upload ke Cloudinary
    for file_item in files:
        valid, pesan = validasi_file_gambar(file_item)
        if not valid:
            return jsonify({
                "status": False,
                "message": pesan
            }), 400

    hasil_upload = []
    try:
        for file_item in files:
            info_foto = upload_ke_cloudinary(file_item, user.id)
            hasil_upload.append(info_foto)
    except Exception:
        # Bersihkan file yang sudah terlanjur ter-upload jika terjadi kegagalan di tengah batch
        for item in hasil_upload:
            hapus_dari_cloudinary(item["public_id"])
        return jsonify({
            "status": False,
            "message": "Gagal mengunggah foto ke server penyimpanan. Silakan coba lagi."
        }), 502

    return jsonify({
        "status": True,
        "message": f"{len(hasil_upload)} foto berhasil diunggah.",
        "data": hasil_upload
    }), 201


@app.route("/api/upload", methods=["DELETE"])
@wajib_login
def hapus_foto(user):
    data = request.get_json(silent=True) or {}
    public_id = str(data.get("public_id", "")).strip()

    if not public_id:
        return jsonify({
            "status": False,
            "message": "Parameter public_id wajib diisi."
        }), 400

    # Proteksi IDOR: pastikan user hanya bisa menghapus file di dalam foldernya sendiri
    prefix_sah = f"sesifoto/bahan/user_{user.id}/"
    if not public_id.startswith(prefix_sah):
        return jsonify({
            "status": False,
            "message": "Kamu tidak memiliki izin untuk menghapus file ini."
        }), 403

    berhasil = hapus_dari_cloudinary(public_id)
    if not berhasil:
        return jsonify({
            "status": False,
            "message": "File tidak ditemukan di penyimpanan atau sudah dihapus."
        }), 404

    return jsonify({
        "status": True,
        "message": "Foto berhasil dihapus."
    }), 200


# ======= PESANAN PELANGGAN ======= #

@app.route("/api/profil", methods=["GET"])
@wajib_login
def profil(user):
    return jsonify({"status": True, "user": user.to_dict()}), 200


@app.route("/api/pesanan", methods=["POST"])
@wajib_login
def buat_pesanan(user):
    data = request.get_json(silent=True) or {}
    slug_jasa = str(data.get("slug_jasa", "")).strip()
    catatan = str(data.get("catatan", "")).strip()
    photos = data.get("photos") or []
    drive_link = str(data.get("drive_link", "")).strip() or None

    jasa = Jasa.query.filter_by(slug=slug_jasa, aktif=True).first()
    if not jasa:
        return jsonify({"status": False, "message": "Jasa tidak ditemukan atau tidak tersedia."}), 404

    if len(catatan) < 5:
        return jsonify({"status": False, "message": "Catatan detail pesanan minimal 5 karakter."}), 400

    if len(catatan) > 1000:
        return jsonify({"status": False, "message": "Catatan detail pesanan maksimal 1000 karakter."}), 400

    if not isinstance(photos, list):
        return jsonify({"status": False, "message": "Format daftar foto tidak valid."}), 400

    # Validasi struktur objek photos agar hanya menerima URL Cloudinary milik user bersangkutan
    prefix_sah = f"sesifoto/bahan/user_{user.id}/"
    photos_bersih = []
    for item in photos:
        if not isinstance(item, dict):
            return jsonify({"status": False, "message": "Item foto tidak valid."}), 400
        s_url = str(item.get("secure_url", "")).strip()
        p_id = str(item.get("public_id", "")).strip()
        if not s_url.startswith("https://res.cloudinary.com/") or not p_id.startswith(prefix_sah):
            return jsonify({"status": False, "message": "Metadata foto Cloudinary tidak valid."}), 400
        photos_bersih.append({"secure_url": s_url, "public_id": p_id})

    if drive_link and not drive_link.startswith(("http://", "https://")):
        return jsonify({"status": False, "message": "Link Google Drive harus berupa URL valid (http/https)."}), 400

    if len(photos_bersih) == 0 and not drive_link:
        return jsonify({
            "status": False,
            "message": "Wajib mengunggah minimal 1 foto atau menyertakan link Google Drive."
        }), 400

    kode_acak = uuid.uuid4().hex[:4].upper()
    order_id = f"SESI-{user.id}-{int(datetime.now(timezone.utc).timestamp())}-{kode_acak}"

    pesanan_baru = Pesanan(
        order_id=order_id,
        user_id=user.id,
        jasa_id=jasa.id,
        catatan=catatan,
        photos=photos_bersih,
        drive_link=drive_link,
        total_harga=jasa.harga
    )
    db.session.add(pesanan_baru)
    db.session.commit()

    return jsonify({
        "status": True,
        "message": "Pesanan jasa berhasil dibuat.",
        "data": pesanan_baru.to_dict()
    }), 201


@app.route("/api/pesanan", methods=["GET"])
@wajib_login
def riwayat_pesanan(user):
    daftar = Pesanan.query.filter_by(
        user_id=user.id).order_by(Pesanan.waktu.desc()).all()
    return jsonify({
        "status": True,
        "data": [p.to_dict() for p in daftar]
    }), 200


# ======= PAYMENT GATEWAY (MIDTRANS) ======= #

@app.route("/api/pesanan/<order_id>/bayar", methods=["POST"])
@wajib_login
def bayar(user, order_id):
    pesanan = Pesanan.query.filter_by(
        order_id=order_id, user_id=user.id).first()
    if not pesanan:
        return jsonify({"status": False, "message": "Pesanan tidak ditemukan."}), 404

    if pesanan.status_pembayaran == "lunas":
        return jsonify({"status": False, "message": "Pesanan sudah lunas."}), 400

    if pesanan.status_pembayaran in ("gagal", "kedaluwarsa") or pesanan.status_pengerjaan == "dibatalkan":
        return jsonify({
            "status": False,
            "message": "Pesanan sudah dibatalkan atau kedaluwarsa. Silakan buat pesanan baru."
        }), 400

    if pesanan.snap_token and pesanan.redirect_url:
        return jsonify({
            "status": True,
            "order_id": pesanan.order_id,
            "snap_token": pesanan.snap_token,
            "redirect_url": pesanan.redirect_url
        }), 200

    auth_raw = f"{MIDTRANS_SERVER_KEY}:".encode("utf-8")
    auth_b64 = base64.b64encode(auth_raw).decode("utf-8")

    payload_midtrans = {
        "transaction_details": {
            "order_id": pesanan.order_id,
            "gross_amount": pesanan.total_harga
        },
        "item_details": [
            {
                "id": pesanan.jasa.slug,
                "price": pesanan.total_harga,
                "quantity": 1,
                "name": pesanan.jasa.nama[:50]
            }
        ],
        "customer_details": {
            "first_name": user.nama,
            "email": user.email
        }
    }

    try:
        res = requests.post(
            MIDTRANS_SNAP_URL,
            json=payload_midtrans,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Authorization": f"Basic {auth_b64}"
            },
            timeout=15
        )
        hasil = res.json()

        if res.status_code not in (200, 201):
            return jsonify({
                "status": False,
                "message": "Gagal membuat tagihan pembayaran.",
                "detail": hasil.get("error_messages", [])
            }), 502

    except requests.RequestException:
        return jsonify({"status": False, "message": "Koneksi terputus. Silakan coba lagi."}), 504
    except ValueError:
        return jsonify({"status": False, "message": "Respons pembayaran tidak valid."}), 502

    pesanan.snap_token = hasil["token"]
    pesanan.redirect_url = hasil["redirect_url"]
    db.session.commit()

    return jsonify({
        "status": True,
        "order_id": pesanan.order_id,
        "snap_token": pesanan.snap_token,
        "redirect_url": pesanan.redirect_url
    }), 201


# ======= PANEL ADMIN / EDITOR ======= #

@app.route("/api/admin/pesanan", methods=["GET"])
@wajib_staff
def semua_pesanan_admin(user):
    daftar = Pesanan.query.order_by(Pesanan.waktu.desc()).all()
    return jsonify({
        "status": True,
        "data": [p.to_dict() for p in daftar]
    }), 200


@app.route("/api/admin/pesanan/<order_id>", methods=["PATCH"])
@wajib_staff
def update_status_pesanan(user, order_id):
    pesanan = Pesanan.query.filter_by(order_id=order_id).first()
    if not pesanan:
        return jsonify({"status": False, "message": "Pesanan tidak ditemukan."}), 404

    data = request.get_json(silent=True) or {}
    status_baru = data.get("status_pengerjaan")
    result_url = data.get("result_url")
    result_drive_link = data.get("result_drive_link")

    status_valid = ["menunggu_pembayaran", "antrean",
                    "diproses", "selesai", "dibatalkan"]
    if status_baru:
        if status_baru not in status_valid:
            return jsonify({"status": False, "message": "Status pengerjaan tidak valid."}), 400
        if status_baru in ("antrean", "diproses", "selesai") and pesanan.status_pembayaran != "lunas":
            return jsonify({
                "status": False,
                "message": "Pesanan belum lunas, tidak bisa diproses atau diselesaikan."
            }), 400
        pesanan.status_pengerjaan = status_baru

    if result_url is not None:
        result_url = str(result_url).strip()
        if result_url and not result_url.startswith(("http://", "https://")):
            return jsonify({"status": False, "message": "result_url harus diawali http:// atau https://."}), 400
        pesanan.result_url = result_url or None

    if result_drive_link is not None:
        result_drive_link = str(result_drive_link).strip()
        if result_drive_link and not result_drive_link.startswith(("http://", "https://")):
            return jsonify({"status": False, "message": "result_drive_link harus diawali http:// atau https://."}), 400
        pesanan.result_drive_link = result_drive_link or None

    # Pastikan minimal ada satu link hasil jika status diubah menjadi 'selesai'
    if pesanan.status_pengerjaan == "selesai" and not (pesanan.result_url or pesanan.result_drive_link):
        return jsonify({
            "status": False,
            "message": "Wajib menyertakan result_url atau result_drive_link sebelum menandai pesanan selesai."
        }), 400

    db.session.commit()

    return jsonify({
        "status": True,
        "message": "Pesanan berhasil diperbarui.",
        "data": pesanan.to_dict()
    }), 200


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
