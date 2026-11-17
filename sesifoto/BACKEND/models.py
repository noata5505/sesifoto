from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class User(db.Model):

    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    nama = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="customer")
    waktu = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            "id": self.id,
            "nama": self.nama,
            "email": self.email,
            "role": self.role
        }


class Jasa(db.Model):
    __tablename__ = "jasa"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(50), unique=True, nullable=False, index=True)
    nama = db.Column(db.String(100), nullable=False)
    deskripsi = db.Column(db.Text, nullable=False)
    harga = db.Column(db.Integer, nullable=False)
    estimasi_hari = db.Column(db.Integer, nullable=False, default=1)
    aktif = db.Column(db.Boolean, nullable=False, default=True)

    def to_dict(self):
        return {
            "id": self.id,
            "slug": self.slug,
            "nama": self.nama,
            "harga": self.harga,
            "deskripsi": self.deskripsi,
            "estimasi_hari": self.estimasi_hari
        }


class Pesanan(db.Model):
    __tablename__ = "pesanan"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.String(64), unique=True,
                         nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    jasa_id = db.Column(db.Integer, db.ForeignKey("jasa.id"), nullable=False)

    catatan = db.Column(db.Text, nullable=False)
    link_bahan = db.Column(db.String(500), nullable=False)
    link_hasil = db.Column(db.String(500), nullable=True)
    total_harga = db.Column(db.Integer, nullable=False)

    status_pembayaran = db.Column(
        db.String(50), nullable=False, default="belum_bayar")
    status_pengerjaan = db.Column(
        db.String(50), nullable=False, default="menunggu_pembayaran")

    snap_token = db.Column(db.String(255), nullable=True)
    redirect_url = db.Column(db.String(500), nullable=True)

    waktu = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    jasa = db.relationship("Jasa")

    def to_dict(self):
        return {
            "order_id": self.order_id,
            "jasa": self.jasa.nama if self.jasa else None,
            "slug_jasa": self.jasa.slug if self.jasa else None,
            "catatan": self.catatan,
            "link_bahan": self.link_bahan,
            "link_hasil": self.link_hasil,
            "total_harga": self.total_harga,
            "status_pembayaran": self.status_pembayaran,
            "status_pengerjaan": self.status_pengerjaan,
            "redirect_url": self.redirect_url,
            "waktu": self.waktu.isoformat()
        }
