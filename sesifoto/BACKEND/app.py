import base64
import uuid
import hmac
import hashlib
import os
import re
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_bcrypt import Bcrypt
from flask_cors import CORS
from sqlalchemy import update

from models import User, db, Jasa, Pesanan

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
JWT_SECRET = os.getenv("JWT_SECRET_KEY")

if not DATABASE_URL or not JWT_SECRET:
    raise RuntimeError(
        "FATAL: DATABASE_URL dan JWT_SECRET_KEY wajib diisi di file .env!")

app = Flask(__name__)

app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URL
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

JWT_SECRET = os.getenv("JWT_SECRET_KEY", "fallback-secret-dev")

CORS(app, resources={
     r"/api/*": {"origins": ["http://127.0.0.1:5500", "http://localhost:5500"]}})

db.init_app(app)
bcrypt = Bcrypt(app)


def isi_jasa_awal():
    if Jasa.query.count() == 0:
        daftar_jasa = [
            Jasa(
                slug="pas-foto",
                nama="Jasa Pas Foto",
                deskripsi="Pembuatan dan penyusuaian pas foto.",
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
                deskripsi="Perbaikan foto lama, buram, berjamur, atau sobek menjadi jernih dan tajam kembali.", harga=35000,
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
        except jwt.InvalidTokenError:
            return jsonify({
                "status": False,
                "message": "Token tidak valid."
            }), 401

        return f(user, *args, **kwargs)
    return pembungkus


def wajib_admin(f):
    @wraps(f)
    @wajib_login
    def pembungkus(user, *args, **kwargs):
        if user.role != "admin":
            return jsonify({
                "status": False,
                "message": "Akses ditolak!"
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

# ======= PUBLIK ======= #


@app.route("/api/status", methods=["GET"])
def cekstatus():
    return jsonify({
        "status": "online",
        "aplikasi": "SESIFOTO API",
        "versi": "1.0"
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
        return jsonify({
            "status": False,
            "message": "Nama minimal 2 karakter.",
        }), 400
    if not re.match(r"^\S+@\S+\.\S+$", email):
        return jsonify({
            "status": False,
            "message": "Format email tidak valid."
        }), 400
    if len(password) < 8:
        return jsonify({
            "status": False,
            "message": "Password minimal 8 karakter."
        }), 400

    if User.query.filter_by(email=email).first():
        return jsonify({
            "status": False,
            "message": "Email sudah terdaftar."
        }), 409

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
        return jsonify({
            "status": False,
            "message": "Email atau password salah!"
        }), 401

    token = buat_token(user.id)

    return jsonify({
        "status": True,
        "token": token,
        "user": user.to_dict()
    }), 200

# ======= WAJIB LOGIN ======= #


@app.route("/api/profil", methods=["GET"])
@wajib_login
def profil(user):
    return jsonify({
        "status": True,
        "user": user.to_dict()
    }), 200


@app.route("/api/pesanan", methods=["POST"])
@wajib_login
def buat_pesanan(user):
    data = request.get_json(silent=True) or {}
    slug_jasa = str(data.get("slug_jasa", "")).strip()
    catatan = str(data.get("catatan", "")).strip()
    link_bahan = str(data.get("link_bahan", "")).strip()

    jasa = Jasa.query.filter_by(slug=slug_jasa, aktif=True).first()
    if not jasa:
        return jsonify({
            "status": False,
            "message": "Jasa tidak ditemukan atau tidak tersedia"
        }), 404

    if len(catatan) < 5:
        return jsonify({
            "status": False,
            "message": "Catatan detail pesanan minimal 5 karakter"
        }), 400

    if not link_bahan.startswith(("http://", "https://")):
        return jsonify({
            "status": False,
            "message": "Link foto bahan harus berupa URL valid."
        }), 400

    kode_acak = uuid.uuid4().hex[:4].upper()
    order_id = f"SESI-{user.id}-{int(datetime.now(timezone.utc).timestamp())}-{kode_acak}"

    Pesanan_baru = Pesanan(
        order_id=order_id,
        user_id=user.id,
        jasa_id=jasa.id,
        catatan=catatan,
        link_bahan=link_bahan,
        total_harga=jasa.harga
    )
    db.session.add(Pesanan_baru)
    db.session.commit()

    return jsonify({
        "status": True,
        "message": "Pesanan jasa berhasil dibuat.",
        "data": Pesanan_baru.to_dict()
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


@app.route("/api/admin/pesanan/<order_id>", methods=["PATCH"])
@wajib_admin
def update_status_pesanan(user, order_id):
    """Admin memperbarui status pengerjaan dan menaruh link hasil editan."""
    pesanan = Pesanan.query.filter_by(order_id=order_id).first()
    if not pesanan:
        return jsonify({"status": False, "message": "Pesanan tidak ditemukan."}), 404

    data = request.get_json(silent=True) or {}
    status_baru = data.get("status_pengerjaan")
    link_hasil = data.get("link_hasil")

    status_valid = ["menunggu_pembayaran", "antrean",
                    "diproses", "selesai", "dibatalkan"]
    if status_baru:
        if status_baru not in status_valid:
            return jsonify({"status": False, "message": "Status pengerjaan tidak valid."}), 400
        pesanan.status_pengerjaan = status_baru

    if link_hasil:
        link_hasil = str(link_hasil).strip()
        if not link_hasil.startswith(("http://", "https://")):
            return jsonify({"status": False, "message": "Link hasil harus diawali http:// atau https://."}), 400
        pesanan.link_hasil = link_hasil

    db.session.commit()

    return jsonify({
        "status": True,
        "message": "Pesanan berhasil diperbarui.",
        "data": pesanan.to_dict()
    }), 200


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
