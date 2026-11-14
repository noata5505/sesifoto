/*
 * Editor Pas Foto:
 * - Unggah banyak foto
 * - Atur posisi dan zoom foto
 * - Pilih ukuran dan warna background
 * - Mode hapus background dengan AI
 * - Unduh foto
 * - Cetak dalam format A4
 */

(() => {

    // Fungsi singkat untuk mengambil elemen berdasarkan ID
    const $ = (id) => document.getElementById(id);

    // Batas maksimal foto yang dapat diunggah
    const MAKS_FOTO = 50;


    // ---------- State Editor ----------

    const s = {
        items: [],
        aktif: null,
        w: 3,
        h: 4,
        warna: "#d62828",
        hp: false,
        ijazah: false,
        teks: ""
    };

    const canvas = $("preview");

    let urut = 0;
    let halamanA4 = [];


    // ---------- Opsi Render ----------

    const opsi = (dpi = 300) => ({
        w: Render.cm(s.w, dpi),
        h: Render.cm(s.h, dpi),
        warna: s.warna,
        hp: s.hp,
        ijazah: s.ijazah,
        teks: s.teks
    });

    // Menghitung resolusi canvas untuk preview
    const dpiPreview = () => Math.max(
        300,
        Math.ceil((700 * 2.54) / Math.max(s.w, s.h))
    );


    // ---------- Gambar Preview ----------

    function gambar() {

        const ada = !!s.aktif;

        $("kosong").classList.toggle("d-none", ada);
        canvas.classList.toggle("d-none", !ada);

        // Mengaktifkan atau menonaktifkan tombol
        document.querySelectorAll(".butuh-foto").forEach((el) => {
            el.disabled = !ada;
        });

        $("a4").disabled = $("unduh").disabled = !s.items.length;

        // Menampilkan foto aktif pada canvas
        if (ada) {
            Render.foto(canvas, s.aktif, opsi(dpiPreview()));

            $("zoom").value = Math.round(s.aktif.zoom * 100);
        }

    }


    // ---------- Unggah dan Daftar Foto ----------

    async function muat(file) {

        const url = URL.createObjectURL(file);

        // Memuat gambar dari file
        const img = await new Promise((ok, gagal) => {

            const i = new Image();

            i.onload = () => ok(i);
            i.onerror = gagal;
            i.src = url;

        });

        URL.revokeObjectURL(url);


        // Membatasi ukuran gambar maksimal 1800 piksel
        const k = Math.min(
            1,
            1800 / Math.max(img.width, img.height)
        );

        const c = document.createElement("canvas");

        c.width = Math.round(img.width * k);
        c.height = Math.round(img.height * k);

        c.getContext("2d").drawImage(
            img,
            0,
            0,
            c.width,
            c.height
        );


        // Membuat thumbnail ukuran 80 x 80 piksel
        const t = document.createElement("canvas");

        t.width = t.height = 80;

        const tk = Math.max(
            80 / c.width,
            80 / c.height
        );

        t.getContext("2d").drawImage(
            c,
            (80 - c.width * tk) / 2,
            (80 - c.height * tk) / 2,
            c.width * tk,
            c.height * tk
        );


        // Mengembalikan objek foto
        return {
            id: ++urut,
            img: c,
            cutout: null,
            x: 0,
            y: 0,
            zoom: 1,
            thumb: t.toDataURL("image/jpeg", 0.7)
        };

    }


    // Menambahkan beberapa foto sekaligus
    async function tambah(files) {

        const gambarSaja = [...files].filter((f) =>
            f.type.startsWith("image/")
        );

        for (const f of gambarSaja) {

            if (s.items.length >= MAKS_FOTO) {
                alert(`Maksimal ${MAKS_FOTO} foto.`);
                break;
            }

            s.items.push(await muat(f));

        }

        // Memilih foto pertama jika belum ada foto aktif
        if (!s.aktif && s.items.length) {
            s.aktif = s.items[0];
        }

        daftar();
        gambar();

    }


    // Menampilkan daftar thumbnail foto
    function daftar() {

        $("jumlah").textContent = s.items.length;

        $("daftar").innerHTML = s.items.map((it) => `
            <div class="thumb ${it === s.aktif ? "aktif" : ""}" data-id="${it.id}">
                <img src="${it.thumb}" alt="Foto ${it.id}">
                <button
                    class="hapus"
                    data-hapus="${it.id}"
                    aria-label="Hapus"
                >
                    &times;
                </button>
            </div>
        `).join("");

    }


    // Menangani klik pada daftar foto
    $("daftar").addEventListener("click", (e) => {

        const hapus = e.target.closest("[data-hapus]");

        if (hapus) {

            // Menghapus foto dari daftar
            s.items = s.items.filter(
                (i) => i.id !== +hapus.dataset.hapus
            );

            if (!s.items.includes(s.aktif)) {
                s.aktif = s.items[0] || null;
            }

        } else {

            // Memilih foto yang diklik
            const t = e.target.closest(".thumb");

            if (t) {
                s.aktif = s.items.find(
                    (i) => i.id === +t.dataset.id
                );
            }

        }

        daftar();
        gambar();

    });


    // ---------- Input dan Dropzone ----------

    const zona = $("dropzone");
    const input = $("berkas");

    // Membuka file picker ketika dropzone diklik
    zona.addEventListener("click", () => input.click());

    // Menangani pemilihan file
    input.addEventListener("change", () => {

        tambah(input.files);

        // Mengosongkan input agar file yang sama bisa dipilih kembali
        input.value = "";

    });


    // Efek ketika file diseret ke dropzone
    ["dragenter", "dragover"].forEach((n) => {

        zona.addEventListener(n, (e) => {

            e.preventDefault();
            zona.classList.add("drag");

        });

    });


    // Menghapus efek drag ketika file dilepas atau keluar
    ["dragleave", "drop"].forEach((n) => {

        zona.addEventListener(n, (e) => {

            e.preventDefault();
            zona.classList.remove("drag");

        });

    });


    // Menangani file yang dilepaskan ke dropzone
    zona.addEventListener("drop", (e) => {
        tambah(e.dataTransfer.files);
    });


    // ---------- Atur Posisi: Seret, Zoom, dan Panah ----------

    let seret = null;


    // Memulai proses menggeser foto
    canvas.addEventListener("pointerdown", (e) => {

        seret = {
            x: e.clientX,
            y: e.clientY
        };

        canvas.setPointerCapture(e.pointerId);

    });


    // Menggeser posisi foto pada canvas
    canvas.addEventListener("pointermove", (e) => {

        if (!seret || !s.aktif) return;

        const rasio = canvas.width / canvas.clientWidth;

        s.aktif.x += (
            (e.clientX - seret.x) * rasio
        ) / canvas.width;

        s.aktif.y += (
            (e.clientY - seret.y) * rasio
        ) / Render.areaFoto(canvas.height, s.ijazah);

        seret = {
            x: e.clientX,
            y: e.clientY
        };

        gambar();

    });


    // Menghentikan proses geser
    canvas.addEventListener("pointerup", () => {
        seret = null;
    });


    // Mengatur zoom menggunakan scroll mouse
    canvas.addEventListener("wheel", (e) => {

        e.preventDefault();

        ubahZoom(e.deltaY < 0 ? 1.05 : 0.95);

    }, {
        passive: false
    });


    // Mengubah tingkat zoom foto
    function ubahZoom(faktor) {

        if (!s.aktif) return;

        s.aktif.zoom = Math.min(
            5,
            Math.max(0.5, s.aktif.zoom * faktor)
        );

        gambar();

    }


    // Mengatur zoom melalui slider
    $("zoom").addEventListener("input", (e) => {

        if (s.aktif) {

            s.aktif.zoom = e.target.value / 100;

            gambar();

        }

    });


    // Tombol memperbesar dan memperkecil foto
    $("zoomIn").addEventListener("click", () => {
        ubahZoom(1.05);
    });

    $("zoomOut").addEventListener("click", () => {
        ubahZoom(0.95);
    });


    // Menggeser foto menggunakan tombol arah
    document.querySelectorAll("[data-geser]").forEach((b) => {

        b.addEventListener("click", () => {

            if (!s.aktif) return;

            const [dx, dy] = b.dataset.geser
                .split(",")
                .map(Number);

            s.aktif.x += dx * 0.01;
            s.aktif.y += dy * 0.01;

            gambar();

        });

    });


    // Mengembalikan posisi dan zoom semua foto ke kondisi awal
    $("reset").addEventListener("click", () => {

        s.items.forEach((i) => {

            Object.assign(i, {
                x: 0,
                y: 0,
                zoom: 1
            });

        });

        gambar();

    });


    // ---------- Ukuran, Warna, dan Mode ----------

    // Memilih ukuran pas foto
    document.querySelectorAll("[data-w]").forEach((b) => {

        b.addEventListener("click", () => {

            document.querySelectorAll("[data-w]").forEach((x) => {
                x.classList.remove("active");
            });

            b.classList.add("active");

            s.w = +b.dataset.w;
            s.h = +b.dataset.h;

            gambar();

        });

    });


    // Mengatur warna background
    function setWarna(w, el) {

        s.warna = w;

        document.querySelectorAll(".color-dot").forEach((d) => {
            d.classList.remove("active");
        });

        el.classList.add("active");

        gambar();

    }


    // Memilih warna background bawaan
    document.querySelectorAll(".color-dot[data-warna]").forEach((el) => {

        el.style.background = el.dataset.warna;

        el.addEventListener("click", () => {
            setWarna(el.dataset.warna, el);
        });

    });


    // Memilih warna background custom
    $("warnaCustom").addEventListener("input", (e) => {
        setWarna(e.target.value, e.target);
    });


    // Mengaktifkan atau menonaktifkan mode hapus background
    $("hp").addEventListener("change", (e) => {

        s.hp = e.target.checked;

        gambar();

    });


    // Mengaktifkan atau menonaktifkan Mode Ijazah
    $("ijazah").addEventListener("change", (e) => {

        s.ijazah = e.target.checked;

        $("teksWrap").classList.toggle(
            "d-none",
            !s.ijazah
        );

        gambar();

    });


    // Mengatur teks pada Mode Ijazah
    $("teks").addEventListener("input", (e) => {

        s.teks = e.target.value;

        gambar();

    });


    // ---------- Hapus Background ----------

    async function hapusBg(target) {

        const tombol = document.querySelectorAll(".btn-bg");

        // Menonaktifkan tombol selama proses berlangsung
        tombol.forEach((b) => {
            b.disabled = true;
        });

        $("progresBg").classList.remove("d-none");

        let no = 0;

        try {

            // Memproses setiap foto satu per satu
            for (const it of target) {

                no++;

                $("statusBg").textContent =
                    `Memproses foto ${no} dari ${target.length}...`;


                // Menghapus background menggunakan AI
                it.cutout = await BgRemove.proses(
                    it.img,
                    (tahap, p) => {

                        $("barBg").style.width =
                            Math.round(p * 100) + "%";

                        if (tahap === "unduh") {

                            $("statusBg").textContent =
                                "Mengunduh model AI (sekali saja, ±40 MB)...";

                        }

                    }
                );

                gambar();

            }


            // Pesan ketika seluruh foto selesai diproses
            $("statusBg").textContent =
                "Selesai. Background sudah diganti warna pilihanmu.";

        } catch (err) {

            console.error(err);

            $("statusBg").textContent =
                "Gagal. Periksa koneksi internet lalu coba lagi.";

        } finally {

            // Mengaktifkan kembali tombol setelah proses selesai
            tombol.forEach((b) => {
                b.disabled = false;
            });

            gambar();

        }

    }


    // Menghapus background pada foto aktif
    $("bgSatu").addEventListener("click", () => {

        if (s.aktif) {
            hapusBg([s.aktif]);
        }

    });


    // Menghapus background pada seluruh foto
    $("bgSemua").addEventListener("click", () => {

        if (s.items.length) {
            hapusBg(s.items);
        }

    });


    // ---------- Unduh dan A4 ----------

    // Mengubah canvas menjadi Blob PNG
    const keBlob = (c) => new Promise((r) => {
        c.toBlob(r, "image/png");
    });


    // Menyimpan Blob sebagai file
    function simpan(blob, nama) {

        const a = document.createElement("a");

        a.href = URL.createObjectURL(blob);
        a.download = nama;

        a.click();

        // Membersihkan URL sementara
        setTimeout(() => {
            URL.revokeObjectURL(a.href);
        }, 1000);

    }


    // Mengunduh foto satu per satu atau dalam ZIP
    $("unduh").addEventListener("click", async () => {

        const hasil = await Promise.all(
            s.items.map((it, i) => {

                const c = document.createElement("canvas");

                Render.foto(c, it, opsi());

                return keBlob(c).then((b) => [
                    `sesifoto-${i + 1}-${s.w}x${s.h}.png`,
                    b
                ]);

            })
        );


        // Jika hanya ada satu foto, unduh langsung
        if (hasil.length === 1) {
            return simpan(hasil[0][1], hasil[0][0]);
        }


        // Jika lebih dari satu foto, gabungkan menjadi ZIP
        const zip = new JSZip();

        hasil.forEach(([nama, blob]) => {
            zip.file(nama, blob);
        });

        simpan(
            await zip.generateAsync({
                type: "blob"
            }),
            "sesifoto.zip"
        );

    });


    // Membuat layout foto pada halaman A4
    $("a4").addEventListener("click", () => {

        halamanA4 = A4.buat(
            s.items,
            opsi(),
            Math.max(1, +$("salinan").value || 1)
        );

        $("halamanA4").innerHTML = "";


        // Menampilkan setiap halaman A4
        halamanA4.forEach((c, i) => {

            const kolom = document.createElement("div");

            kolom.className = "col-md-6 text-center";

            c.className = "hal-a4 mb-2";

            kolom.append(c);


            // Membuat tombol unduh halaman A4
            const tombol = document.createElement("button");

            tombol.className = "btn btn-accent btn-sm";

            tombol.innerHTML =
                `<i class="bi bi-download"></i> Unduh halaman ${i + 1}`;


            // Menangani proses unduh halaman A4
            tombol.onclick = async () => {

                simpan(
                    await keBlob(c),
                    `sesifoto-a4-${i + 1}.png`
                );

            };


            kolom.append(tombol);

            $("halamanA4").append(kolom);

        });


        // Menampilkan modal hasil A4
        bootstrap.Modal
            .getOrCreateInstance($("modalA4"))
            .show();

    });


    // ---------- Inisialisasi Editor ----------

    gambar();

})();