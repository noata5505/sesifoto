/*
 * Render:
 * Menggambar satu pas foto ke canvas.
 * Digunakan untuk preview, unduhan, dan susunan cetak A4.
 */

const Render = {

    // ---------- Konversi Ukuran ----------

    // Mengubah ukuran sentimeter menjadi piksel berdasarkan DPI
    cm: (v, dpi = 300) => Math.round((v / 2.54) * dpi),


    // ---------- Area Foto ----------

    /**
     * Menghitung tinggi area foto.
     * Mode ijazah menyisakan strip putih untuk teks.
     */
    areaFoto: (h, ijazah) => (
        ijazah ? Math.round(h * 0.86) : h
    ),


    // ---------- Render Foto ----------

    /**
     * o = {
     *     w, h, warna, hp, ijazah, teks
     * }
     *
     * Ukuran dalam piksel.
     */
    foto(canvas, item, o) {

        // Mengatur ukuran canvas
        canvas.width = o.w;
        canvas.height = o.h;

        const ctx = canvas.getContext("2d");

        // Menghitung area foto berdasarkan mode
        const area = this.areaFoto(o.h, o.ijazah);

        // Menggunakan hasil penghapusan background jika tersedia
        const src = item.cutout || item.img;


        // Menggambar background sesuai warna pilihan
        ctx.fillStyle = o.warna;
        ctx.fillRect(0, 0, o.w, o.h);


        // Menghitung skala gambar agar memenuhi area foto
        const skala = Math.max(
            o.w / src.width,
            area / src.height
        ) * item.zoom;

        const dw = src.width * skala;
        const dh = src.height * skala;


        // Menggambar foto dengan posisi yang dapat disesuaikan
        ctx.save();

        ctx.beginPath();
        ctx.rect(0, 0, o.w, area);
        ctx.clip();

        ctx.drawImage(
            src,
            o.w / 2 + item.x * o.w - dw / 2,
            area / 2 + item.y * area - dh / 2,
            dw,
            dh
        );

        ctx.restore();


        // Menambahkan strip putih pada Mode Ijazah
        if (o.ijazah) {
            this.strip(ctx, o, area);
        }


        // Mengubah foto menjadi hitam putih jika mode aktif
        if (o.hp) {
            this.hitamPutih(ctx, o.w, o.h);
        }

    },


    // ---------- Strip Teks Mode Ijazah ----------

    strip(ctx, o, area) {

        const tinggi = o.h - area;


        // Membuat strip putih di bagian bawah foto
        ctx.fillStyle = "#fff";
        ctx.fillRect(0, area, o.w, tinggi);


        // Menghentikan proses jika tidak ada teks
        if (!o.teks) return;


        // Menentukan ukuran awal teks
        let ukuran = tinggi * 0.45;

        ctx.font = `700 ${ukuran}px "Plus Jakarta Sans", sans-serif`;


        // Menyesuaikan ukuran teks agar tidak melebihi lebar foto
        while (
            ctx.measureText(o.teks).width > o.w * 0.92 &&
            ukuran > 6
        ) {

            ukuran -= 1;

            ctx.font = `700 ${ukuran}px "Plus Jakarta Sans", sans-serif`;

        }


        // Mengatur tampilan teks
        ctx.fillStyle = "#111";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";


        // Menggambar teks di tengah strip putih
        ctx.fillText(
            o.teks,
            o.w / 2,
            area + tinggi / 2
        );

    },


    // ---------- Efek Hitam Putih ----------

    hitamPutih(ctx, w, h) {

        // Mengambil data piksel dari canvas
        const data = ctx.getImageData(0, 0, w, h);
        const d = data.data;


        // Mengubah setiap piksel menjadi grayscale
        for (let i = 0; i < d.length; i += 4) {

            const g =
                0.299 * d[i] +
                0.587 * d[i + 1] +
                0.114 * d[i + 2];

            d[i] = g;
            d[i + 1] = g;
            d[i + 2] = g;

        }


        // Menerapkan perubahan piksel ke canvas
        ctx.putImageData(data, 0, 0);

    },

};