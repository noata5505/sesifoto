import hashlib
import io
import os
import sys
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

os.environ["SESIFOTO_SKIP_DEFAULT_APP"] = "1"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app import create_app, isi_jasa_awal  # noqa: E402
from models import User, db  # noqa: E402


def _make_image_bytes(fmt="PNG"):
    buf = io.BytesIO()
    img = Image.new("RGB", (10, 10), color="red")
    img.save(buf, format=fmt)
    buf.seek(0)
    return buf


def _make_heic_bytes():
    import pillow_heif
    pillow_heif.register_heif_opener()
    buf = io.BytesIO()
    img = Image.new("RGB", (16, 16), color="blue")
    img.save(buf, format="HEIF")
    buf.seek(0)
    return buf


@pytest.fixture
def app():
    test_app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "JWT_SECRET_KEY": "test-jwt-secret-key-yang-cukup-panjang",
        "MIDTRANS_SERVER_KEY": "SB-Mid-server-test-key",
        "MIDTRANS_SIGNATURE_KEY": "SB-Mid-server-test-key",
        "AUTO_CREATE_DB": True,
    })
    with test_app.app_context():
        db.create_all()
        isi_jasa_awal()
        yield test_app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def _register_and_token(client, nama="Budi", email="budi@example.com", password="Password123", no_wa="081234567890"):
    res = client.post("/api/daftar", json={
        "nama": nama,
        "email": email,
        "password": password,
        "no_wa": no_wa
    })
    assert res.status_code == 201
    return res.get_json()["token"], res.get_json()["user"]


def _create_staff(app, email, role="admin", password="Password123"):
    from app import bcrypt
    with app.app_context():
        u = User(
            nama=f"Staff {role}",
            email=email,
            password_hash=bcrypt.generate_password_hash(password).decode("utf-8"),
            role=role
        )
        db.session.add(u)
        db.session.commit()
    return email, password


def _login(client, email, password):
    res = client.post("/api/masuk", json={"email": email, "password": password})
    assert res.status_code == 200
    return res.get_json()["token"]


def test_status_and_jasa_publik(app, client):
    res = client.get("/api/status")
    assert res.status_code == 200
    body = res.get_json()
    assert body["status"] == "online"
    assert body["aplikasi"] == "Rupa Studio API"

    res_jasa = client.get("/api/jasa")
    assert res_jasa.status_code == 200
    jasa_list = res_jasa.get_json()["data"]
    assert len(jasa_list) == 4
    for item in jasa_list:
        assert "Pas foto" not in item["deskripsi"]
        assert "Penyesuaian" not in item["deskripsi"]
        assert "Perbaikan" not in item["deskripsi"]

    # Verify legacy Indonesian seed rows get upgraded on startup seed sync
    from models import Jasa
    with app.app_context():
        wed = Jasa.query.filter_by(slug="wedding").first()
        wed.harga = 20000
        wed.deskripsi = "Retouch kulit natural dan penyesuaian warna & cahaya untuk momen spesial."
        db.session.commit()
        isi_jasa_awal()
        db.session.refresh(wed)
        assert wed.harga == 15000
        assert "Color & light" in wed.deskripsi


def test_auth_profil_password_dan_reset(client):
    # Weak passwords rejected at signup
    for weak_pw in ("short1A", "lowercase123", "NoDigitsHere"):
        res_weak = client.post("/api/daftar", json={
            "nama": "Weak User",
            "email": "weak@example.com",
            "password": weak_pw
        })
        assert res_weak.status_code == 400
        assert "Password needs" in res_weak.get_json()["message"]

    token, user = _register_and_token(client)
    headers = {"Authorization": f"Bearer {token}"}

    res = client.patch("/api/profil", json={"nama": "Budi Santoso", "no_wa": "+628123456789"}, headers=headers)
    assert res.status_code == 200
    assert res.get_json()["user"]["nama"] == "Budi Santoso"
    assert res.get_json()["user"]["no_wa"] == "+628123456789"

    res = client.patch("/api/password", json={"password_lama": "wrongpass", "password_baru": "Baru12345"}, headers=headers)
    assert res.status_code == 400

    res_weak_chg = client.patch("/api/password", json={"password_lama": "Password123", "password_baru": "baru12345"}, headers=headers)
    assert res_weak_chg.status_code == 400
    assert "New password needs" in res_weak_chg.get_json()["message"]

    res = client.patch("/api/password", json={"password_lama": "Password123", "password_baru": "Baru12345"}, headers=headers)
    assert res.status_code == 200

    res = client.post("/api/lupa-password", json={"email": user["email"]})
    assert res.status_code == 200
    reset_token = res.get_json()["reset_token"]

    res_weak_rst = client.post("/api/reset-password", json={"token": reset_token, "password_baru": "reset12345"})
    assert res_weak_rst.status_code == 400

    res = client.post("/api/reset-password", json={"token": reset_token, "password_baru": "Reset12345"})
    assert res.status_code == 200

    assert _login(client, user["email"], "Reset12345")


def test_upload_validasi_idor_dan_cleanup(app, client):
    token1, user1 = _register_and_token(client, email="u1@example.com")
    token2, _ = _register_and_token(client, email="u2@example.com")
    h1 = {"Authorization": f"Bearer {token1}"}
    h2 = {"Authorization": f"Bearer {token2}"}

    res = client.post(
        "/api/upload",
        data={"files": (io.BytesIO(b"bukan gambar"), "fake.png", "image/png")},
        headers=h1,
        content_type="multipart/form-data"
    )
    assert res.status_code == 400

    with patch("app.upload_ke_cloudinary") as mock_up:
        mock_up.return_value = {
            "secure_url": f"https://res.cloudinary.com/demo/image/upload/sesifoto/bahan/user_{user1['id']}/abc.png",
            "public_id": f"sesifoto/bahan/user_{user1['id']}/abc"
        }
        res = client.post(
            "/api/upload",
            data={"files": (_make_image_bytes(), "foto.png", "image/png")},
            headers=h1,
            content_type="multipart/form-data"
        )
        assert res.status_code == 201
        pid = res.get_json()["data"][0]["public_id"]

    res = client.delete("/api/upload", json={"public_id": pid}, headers=h2)
    assert res.status_code == 403

    res = client.delete("/api/upload", json={"public_id": f"sesifoto/bahan/user_{user1['id']}/../other"}, headers=h1)
    assert res.status_code == 403

    _create_staff(app, "admin@sesifoto.id", role="admin")
    admin_token = _login(client, "admin@sesifoto.id", "Password123")
    with patch("app.hapus_dari_cloudinary", return_value=True):
        res = client.post(
            "/api/admin/cleanup-uploads",
            json={"jam": 0},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        assert res.status_code == 200
        assert res.get_json()["deleted_count"] == 1


def test_upload_heic_dan_validasi_10mb(client):
    token, user = _register_and_token(client, email="heic@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    # Spoofed .heic must fail binary verification
    res_fake = client.post(
        "/api/upload",
        data={"files": (io.BytesIO(b"not a real heic"), "fake.heic", "application/octet-stream")},
        headers=headers,
        content_type="multipart/form-data"
    )
    assert res_fake.status_code == 400

    # Oversized (> 10 MB) file must report 10 MB limit in English
    oversized = io.BytesIO(b"x" * (10 * 1024 * 1024 + 1))
    res_big = client.post(
        "/api/upload",
        data={"files": (oversized, "huge.jpg", "image/jpeg")},
        headers=headers,
        content_type="multipart/form-data"
    )
    assert res_big.status_code == 400
    assert "10 MB" in res_big.get_json()["message"]

    # Valid HEIC with generic browser MIME must validate and convert to JPEG before Cloudinary upload
    captured = {}

    def _fake_cloud_upload(stream, **kwargs):
        data = stream.read()
        captured["bytes"] = data
        captured["kwargs"] = kwargs
        return {
            "secure_url": f"https://res.cloudinary.com/demo/image/upload/sesifoto/bahan/user_{user['id']}/heic.jpg",
            "public_id": f"sesifoto/bahan/user_{user['id']}/heic"
        }

    with patch("cloudinary_helper.cloudinary.uploader.upload", side_effect=_fake_cloud_upload):
        res_heic = client.post(
            "/api/upload",
            data={"files": (_make_heic_bytes(), "iphone_photo.HEIC", "application/octet-stream")},
            headers=headers,
            content_type="multipart/form-data"
        )
        assert res_heic.status_code == 201
        reopened = Image.open(io.BytesIO(captured["bytes"]))
        assert reopened.format == "JPEG"


def test_pesanan_lifecycle_midtrans_dan_admin(app, client):
    token, _ = _register_and_token(client)
    h_user = {"Authorization": f"Bearer {token}"}

    res = client.post("/api/pesanan", json={
        "slug_jasa": "id",
        "catatan": "Background merah ukuran 3x4 ya min",
        "drive_link": "https://drive.google.com/drive/folders/abc"
    }, headers=h_user)
    assert res.status_code == 201
    order_id = res.get_json()["data"]["order_id"]

    res = client.get(f"/api/pesanan/{order_id}", headers=h_user)
    assert res.status_code == 200
    assert res.get_json()["data"]["order_id"] == order_id

    res = client.get("/api/pesanan?page=1&per_page=5&status_pembayaran=belum_bayar", headers=h_user)
    assert res.status_code == 200
    assert res.get_json()["pagination"]["total"] == 1

    with patch("app.requests.post") as mock_post:
        mock_resp = MagicMock()
        mock_resp.status_code = 201
        mock_resp.json.return_value = {
            "token": "snap-tok-123",
            "redirect_url": "https://app.sandbox.midtrans.com/snap/v2/vtweb/snap-tok-123"
        }
        mock_post.return_value = mock_resp

        res_bayar = client.post(f"/api/pesanan/{order_id}/bayar", headers=h_user)
        assert res_bayar.status_code == 201
        assert res_bayar.get_json()["snap_token"] == "snap-tok-123"

        res_bayar2 = client.post(f"/api/pesanan/{order_id}/bayar", headers=h_user)
        assert res_bayar2.status_code == 200
        assert mock_post.call_count == 1

    sig_inf = hashlib.sha512(f"{order_id}200infSB-Mid-server-test-key".encode("utf-8")).hexdigest()
    res_inf = client.post("/api/midtrans/webhook", json={
        "order_id": order_id,
        "status_code": "200",
        "gross_amount": "inf",
        "signature_key": sig_inf,
        "transaction_status": "settlement"
    })
    assert res_inf.status_code == 400

    with patch("app.requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "status_code": "200",
            "transaction_status": "settlement",
            "fraud_status": "accept"
        }
        mock_get.return_value = mock_resp

        res_sync = client.get(f"/api/pesanan/{order_id}/cek-status", headers=h_user)
        assert res_sync.status_code == 200
        assert res_sync.get_json()["data"]["status_pembayaran"] == "lunas"
        assert res_sync.get_json()["data"]["status_pengerjaan"] == "antrean"

    _create_staff(app, "admin@sesifoto.id", role="admin")
    _create_staff(app, "editor@sesifoto.id", role="editor")
    h_admin = {"Authorization": f"Bearer {_login(client, 'admin@sesifoto.id', 'Password123')}"}
    h_editor = {"Authorization": f"Bearer {_login(client, 'editor@sesifoto.id', 'Password123')}"}

    res_list = client.get(f"/api/admin/pesanan?q={order_id}", headers=h_editor)
    assert res_list.status_code == 200
    assert res_list.get_json()["pagination"]["total"] == 1

    with patch("app.upload_ke_cloudinary") as mock_up_hasil:
        mock_up_hasil.return_value = {
            "secure_url": f"https://res.cloudinary.com/demo/image/upload/sesifoto/hasil/{order_id}/done.png",
            "public_id": f"sesifoto/hasil/{order_id}/done"
        }
        res_hasil = client.post(
            f"/api/admin/upload-hasil/{order_id}",
            data={"files": (_make_image_bytes(), "done.png", "image/png")},
            headers=h_editor,
            content_type="multipart/form-data"
        )
        assert res_hasil.status_code == 201
        assert res_hasil.get_json()["pesanan"]["result_url"].endswith("done.png")

    res_done = client.patch(f"/api/admin/pesanan/{order_id}", json={"status_pengerjaan": "selesai"}, headers=h_editor)
    assert res_done.status_code == 200
    assert res_done.get_json()["data"]["status_pengerjaan"] == "selesai"

    res_forbid = client.post("/api/admin/jasa", json={
        "slug": "cetak-foto",
        "nama": "Cetak Foto",
        "deskripsi": "Cetak foto glossy",
        "harga": 25000
    }, headers=h_editor)
    assert res_forbid.status_code == 403

    res_add = client.post("/api/admin/jasa", json={
        "slug": "cetak-foto",
        "nama": "Cetak Foto",
        "deskripsi": "Cetak foto glossy",
        "harga": 25000,
        "estimasi_hari": 2
    }, headers=h_admin)
    assert res_add.status_code == 201
    jasa_id = res_add.get_json()["data"]["id"]

    res_upd = client.patch(f"/api/admin/jasa/{jasa_id}", json={"harga": 30000}, headers=h_admin)
    assert res_upd.status_code == 200
    assert res_upd.get_json()["data"]["harga"] == 30000

    res_del = client.delete(f"/api/admin/jasa/{jasa_id}", headers=h_admin)
    assert res_del.status_code == 200


def test_batal_pesanan_oleh_customer(client):
    token, _ = _register_and_token(client)
    h_user = {"Authorization": f"Bearer {token}"}

    res = client.post("/api/pesanan", json={
        "slug_jasa": "id",
        "catatan": "Pesanan batal uji coba",
        "drive_link": "https://drive.google.com/drive/folders/xyz"
    }, headers=h_user)
    order_id = res.get_json()["data"]["order_id"]

    with patch("app.requests.post") as mock_post:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"status_code": "200", "transaction_status": "cancel"}
        mock_post.return_value = mock_resp

        # Simulasikan bahwa pesanan sudah pernah di-charge di midtrans
        from models import Pesanan, db
        pesanan = Pesanan.query.filter_by(order_id=order_id).first()
        pesanan.snap_token = "qris"
        db.session.commit()

        res_batal = client.post(f"/api/pesanan/{order_id}/batal", headers=h_user)
        assert res_batal.status_code == 200
        assert res_batal.get_json()["data"]["status_pengerjaan"] == "dibatalkan"
        assert res_batal.get_json()["data"]["status_pembayaran"] == "gagal"
        assert mock_post.called
        assert "/cancel" in mock_post.call_args[0][0]


def test_frontend_qris_pricing_dan_hapus_akun(client):
    token, _ = _register_and_token(client, email="siti@example.com")
    h_user = {"Authorization": f"Bearer {token}"}

    res_upd = client.patch("/api/profil", json={"email": "siti.baru@example.com"}, headers=h_user)
    assert res_upd.status_code == 200
    assert res_upd.get_json()["user"]["email"] == "siti.baru@example.com"

    res_ord = client.post("/api/pesanan", json={
        "slug_jasa": "restore",
        "gaya": "Scratch Removal",
        "jumlah_foto": 3,
        "catatan": "",
        "drive_link": "https://drive.google.com/drive/folders/restore3"
    }, headers=h_user)
    assert res_ord.status_code == 201
    ord_data = res_ord.get_json()["data"]
    assert ord_data["total_harga"] == 75000
    assert ord_data["gaya"] == "Scratch Removal"
    assert ord_data["jumlah_foto"] == 3

    with patch("app.requests.post") as mock_post:
        mock_resp = MagicMock()
        mock_resp.status_code = 201
        mock_resp.json.return_value = {
            "status_code": "201",
            "actions": [
                {"name": "generate-qr-code", "url": "https://api.sandbox.midtrans.com/v2/qris/qr-123/qr-code"}
            ],
            "expiry_time": "2026-12-01 12:00:00"
        }
        mock_post.return_value = mock_resp

        res_qris = client.post(
            f"/api/pesanan/{ord_data['order_id']}/bayar",
            json={"metode": "qris"},
            headers=h_user
        )
        assert res_qris.status_code == 201
        assert res_qris.get_json()["metode"] == "qris"
        assert res_qris.get_json()["qr_url"].endswith("/qr-code")

    res_del = client.delete("/api/profil", headers=h_user)
    assert res_del.status_code == 200

    res_me = client.get("/api/profil", headers=h_user)
    assert res_me.status_code == 401


def test_beranda_serves_single_frontend_index(client):
    backend_static = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "static", "index.html"))
    frontend_index = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "FRONTEND", "index.html"))
    legacy_root_html = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "Rupa Studio.html"))
    assert not os.path.exists(backend_static)
    assert not os.path.exists(legacy_root_html)
    assert os.path.isfile(frontend_index)

    res = client.get("/")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert html.lower().count("<!doctype") == 1
    assert html.lower().count("</html>") == 1
    assert "<title>Rupa Studio</title>" in html
    assert "window.SF_API" in html
    assert "window.__lenis" in html
    assert "__sfTopReset" in html
    assert 'href="#services"' in html
    assert 'mailto:kel3digtent@gmail.com' in html
    assert "gsap" in html
    assert "Lenis" in html
    assert "of-addnote" in html
    assert 'id="of-note"' not in html
    assert "Admin5505" not in html
    assert "SF_ADMIN" not in html
    assert "claude.use" not in html
    assert "Email atau password salah" not in html


def test_pricing_id_linkedin_dan_addons(client):
    token, _ = _register_and_token(client, email="addon@example.com")
    h_user = {"Authorization": f"Bearer {token}"}

    # ID Photo base = 5000
    res1 = client.post("/api/pesanan", json={
        "slug_jasa": "id",
        "gaya": "ID Photo · 3:4 · Red background",
        "jumlah_foto": 1,
        "drive_link": "https://drive.google.com/drive/folders/id1"
    }, headers=h_user)
    assert res1.status_code == 201
    assert res1.get_json()["data"]["total_harga"] == 5000

    # ID Photo + Change outfit (5000) + Fix hair (3000) = 13000
    res2 = client.post("/api/pesanan", json={
        "slug_jasa": "id",
        "gaya": "ID Photo · 3:4 · Red background · Change outfit, Fix hair",
        "addons": ["outfit", "hair", "outfit"],
        "jumlah_foto": 1,
        "drive_link": "https://drive.google.com/drive/folders/id2"
    }, headers=h_user)
    assert res2.status_code == 201
    assert res2.get_json()["data"]["total_harga"] == 13000

    # LinkedIn & CV (7000) + Add makeup (5000) = 12000
    res3 = client.post("/api/pesanan", json={
        "slug_jasa": "id",
        "gaya": "LinkedIn & CV · Headshot · 3:4 · White background · Add makeup",
        "addons": ["makeup"],
        "jumlah_foto": 1,
        "drive_link": "https://drive.google.com/drive/folders/id3"
    }, headers=h_user)
    assert res3.status_code == 201
    assert res3.get_json()["data"]["total_harga"] == 12000

    # Wedding Full Edit (25000) + wclean (5000) + wcloth (3000) + wbw (2000) = 35000
    res_wed = client.post("/api/pesanan", json={
        "slug_jasa": "wedding",
        "gaya": "Full Edit · Couple · Original size · Remove distractions, Smooth clothing, Black & white copy",
        "addons": ["wclean", "wcloth", "wbw"],
        "jumlah_foto": 1,
        "catatan": "Remove distractions: remove stranger on the left",
        "drive_link": "https://drive.google.com/drive/folders/w_full"
    }, headers=h_user)
    assert res_wed.status_code == 201
    assert res_wed.get_json()["data"]["total_harga"] == 35000
    assert "Remove distractions" in res_wed.get_json()["data"]["catatan"]

    # Product Color & Detail Fix (10000) + pshadow (3000) + pclean (3000) = 16000
    res_prod1 = client.post("/api/pesanan", json={
        "slug_jasa": "product",
        "gaya": "Color & Detail Fix · Fashion · Original size · Shadow or reflection, Clean up product",
        "addons": ["pshadow", "pclean"],
        "jumlah_foto": 1,
        "drive_link": "https://drive.google.com/drive/folders/p_detail"
    }, headers=h_user)
    assert res_prod1.status_code == 201
    assert res_prod1.get_json()["data"]["total_harga"] == 16000

    # Product Lifestyle Background (20000) + all 3 addons (9000) = 29000, gaya > 120 chars
    long_gaya = "Lifestyle Background · Gadget & others · Original size · Soft gradient background · Shadow or reflection, Clean up product, Match real color"
    assert len(long_gaya) > 120
    res_prod2 = client.post("/api/pesanan", json={
        "slug_jasa": "product",
        "gaya": long_gaya,
        "addons": ["pshadow", "pclean", "pcolor"],
        "jumlah_foto": 1,
        "drive_link": "https://drive.google.com/drive/folders/p_life"
    }, headers=h_user)
    assert res_prod2.status_code == 201
    assert res_prod2.get_json()["data"]["total_harga"] == 29000
    assert res_prod2.get_json()["data"]["gaya"] == long_gaya

    # Restore Colorize Black & White (25000) + rtorn (5000) + rup (5000) + rcrop (2000) = 37000
    res_res = client.post("/api/pesanan", json={
        "slug_jasa": "restore",
        "gaya": "Colorize Black & White · Heavy damage · A4 print · Rebuild missing parts, Sharpen for print, Straighten & crop",
        "addons": ["rtorn", "rup", "rcrop"],
        "jumlah_foto": 1,
        "drive_link": "https://drive.google.com/drive/folders/res_color"
    }, headers=h_user)
    assert res_res.status_code == 201
    assert res_res.get_json()["data"]["total_harga"] == 37000

    # Invalid add-on
    res_bad = client.post("/api/pesanan", json={
        "slug_jasa": "id",
        "gaya": "ID Photo",
        "addons": ["unknown"],
        "drive_link": "https://drive.google.com/drive/folders/id4"
    }, headers=h_user)
    assert res_bad.status_code == 400

    # Add-on from another service rejected
    res_bad2 = client.post("/api/pesanan", json={
        "slug_jasa": "wedding",
        "gaya": "Skin Retouch",
        "addons": ["outfit"],
        "drive_link": "https://drive.google.com/drive/folders/w1"
    }, headers=h_user)
    assert res_bad2.status_code == 400

    res_bad3 = client.post("/api/pesanan", json={
        "slug_jasa": "product",
        "gaya": "White Background",
        "addons": ["wclean"],
        "drive_link": "https://drive.google.com/drive/folders/p_bad"
    }, headers=h_user)
    assert res_bad3.status_code == 400


def test_admin_result_files_delete_dan_akun_endpoint(app, client):
    t1, _ = _register_and_token(client, nama="Rina", email="rina@example.com")
    t2, _ = _register_and_token(client, nama="Dimas", email="dimas@example.com")
    h1 = {"Authorization": f"Bearer {t1}"}
    h2 = {"Authorization": f"Bearer {t2}"}

    # Order 1 (Rina) - paid
    r1 = client.post("/api/pesanan", json={
        "slug_jasa": "id",
        "gaya": "ID Photo · 3:4 · Red background · Change outfit",
        "addons": ["outfit"],
        "jumlah_foto": 1,
        "drive_link": "https://drive.google.com/drive/folders/r1"
    }, headers=h1)
    assert r1.status_code == 201
    oid1 = r1.get_json()["data"]["order_id"]

    # Order 2 (Dimas) - stays unpaid
    r2 = client.post("/api/pesanan", json={
        "slug_jasa": "wedding",
        "gaya": "Color & Light",
        "jumlah_foto": 1,
        "drive_link": "https://drive.google.com/drive/folders/r2"
    }, headers=h2)
    assert r2.status_code == 201

    from models import Pesanan, db
    with app.app_context():
        p1 = Pesanan.query.filter_by(order_id=oid1).first()
        p1.status_pembayaran = "lunas"
        p1.status_pengerjaan = "antrean"
        db.session.commit()

    _create_staff(app, "admin@sesifoto.id", role="admin")
    h_admin = {"Authorization": f"Bearer {_login(client, 'admin@sesifoto.id', 'Password123')}"}

    with patch("app.upload_ke_cloudinary") as mock_up:
        mock_up.side_effect = [
            {
                "secure_url": f"https://res.cloudinary.com/demo/image/upload/sesifoto/hasil/{oid1}/res1.png",
                "public_id": f"sesifoto/hasil/{oid1}/res1"
            },
            {
                "secure_url": f"https://res.cloudinary.com/demo/image/upload/sesifoto/hasil/{oid1}/res2.png",
                "public_id": f"sesifoto/hasil/{oid1}/res2"
            }
        ]
        res_up = client.post(
            f"/api/admin/upload-hasil/{oid1}",
            data={"files": [(_make_image_bytes(), "res1.png", "image/png"), (_make_image_bytes(), "res2.png", "image/png")]},
            headers=h_admin,
            content_type="multipart/form-data"
        )
        assert res_up.status_code == 201
        pes = res_up.get_json()["pesanan"]
        assert len(pes["result_files"]) == 2
        assert pes["result_url"].endswith("res1.png")

    # Mark order completed
    res_done = client.patch(f"/api/admin/pesanan/{oid1}", json={"status_pengerjaan": "selesai"}, headers=h_admin)
    assert res_done.status_code == 200
    assert res_done.get_json()["data"]["status_pengerjaan"] == "selesai"

    # Delete first result file -> result_url rotates to res2, stays selesai
    with patch("app.hapus_dari_cloudinary", return_value=True):
        del1 = client.delete(
            f"/api/admin/upload-hasil/{oid1}",
            json={"public_id": f"sesifoto/hasil/{oid1}/res1"},
            headers=h_admin
        )
        assert del1.status_code == 200
        p_after1 = del1.get_json()["pesanan"]
        assert len(p_after1["result_files"]) == 1
        assert p_after1["result_url"].endswith("res2.png")
        assert p_after1["status_pengerjaan"] == "selesai"

        # Delete second (last) result file -> reverts to diproses
        del2 = client.delete(
            f"/api/admin/upload-hasil/{oid1}",
            json={"public_id": f"sesifoto/hasil/{oid1}/res2"},
            headers=h_admin
        )
        assert del2.status_code == 200
        p_after2 = del2.get_json()["pesanan"]
        assert p_after2["result_files"] == []
        assert p_after2["result_url"] is None
        assert p_after2["status_pengerjaan"] == "diproses"

    # Check admin accounts endpoint
    res_ak = client.get("/api/admin/akun", headers=h_admin)
    assert res_ak.status_code == 200
    ak_map = {a["email"]: a for a in res_ak.get_json()["data"]}
    assert ak_map["rina@example.com"]["total_orders"] == 1
    assert ak_map["rina@example.com"]["total_spent"] == 10000
    assert ak_map["dimas@example.com"]["total_orders"] == 1
    assert ak_map["dimas@example.com"]["total_spent"] == 0
    assert "admin@sesifoto.id" not in ak_map

    # Exact email filter in /api/admin/pesanan
    res_flt = client.get("/api/admin/pesanan?email=rina@example.com", headers=h_admin)
    assert res_flt.status_code == 200
    assert len(res_flt.get_json()["data"]) == 1
    assert res_flt.get_json()["data"][0]["order_id"] == oid1

    # Re-upload a hasil file and verify customer deletion cleans up admin-uploaded hasil without FK failure
    with patch("app.upload_ke_cloudinary") as mock_up2:
        mock_up2.return_value = {
            "secure_url": f"https://res.cloudinary.com/demo/image/upload/sesifoto/hasil/{oid1}/res3.png",
            "public_id": f"sesifoto/hasil/{oid1}/res3"
        }
        client.post(
            f"/api/admin/upload-hasil/{oid1}",
            data={"files": (_make_image_bytes(), "res3.png", "image/png")},
            headers=h_admin,
            content_type="multipart/form-data"
        )
    with patch("app.hapus_dari_cloudinary", return_value=True) as mock_del_cloud:
        res_del_cust = client.delete("/api/profil", headers=h1)
        assert res_del_cust.status_code == 200
        assert mock_del_cloud.called

