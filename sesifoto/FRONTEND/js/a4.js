/* 
 * A4: menyusun pas foto otomatis ke halaman A4
 * Ukuran halaman: 21 x 29,7 cm (300 DPI)
 */

const A4 = {

    buat(items, o, salinan) {

        // Ukuran halaman A4 dan pengaturan jarak
        const W = Render.cm(21);
        const H = Render.cm(29.7);

        const margin = Render.cm(1);
        const jarak = Render.cm(0.25);


        // Menghitung jumlah kolom dan baris foto
        const kolom = Math.max(
            1,
            Math.floor((W - 2 * margin + jarak) / (o.w + jarak))
        );

        const baris = Math.max(
            1,
            Math.floor((H - 2 * margin + jarak) / (o.h + jarak))
        );

        // Jumlah foto maksimal dalam satu halaman
        const perHalaman = kolom * baris;


        // Membuat daftar foto beserta jumlah salinannya
        const daftar = [];

        items.forEach((item) => {

            const c = document.createElement("canvas");

            Render.foto(c, item, o);

            for (let i = 0; i < salinan; i++) {
                daftar.push(c);
            }

        });


        // Menyiapkan halaman hasil
        const halaman = [];

        // Menghitung posisi awal agar foto berada di tengah
        const x0 = (
            W - (kolom * (o.w + jarak) - jarak)
        ) / 2;


        // Membagi foto ke dalam beberapa halaman A4
        for (
            let mulai = 0;
            mulai < daftar.length;
            mulai += perHalaman
        ) {

            const c = document.createElement("canvas");

            c.width = W;
            c.height = H;

            const ctx = c.getContext("2d");


            // Memberikan background putih pada halaman
            ctx.fillStyle = "#fff";
            ctx.fillRect(0, 0, W, H);


            // Menempatkan foto ke halaman A4
            daftar
                .slice(mulai, mulai + perHalaman)
                .forEach((foto, i) => {

                    // Menghitung posisi foto
                    const x = x0 + (i % kolom) * (o.w + jarak);

                    const y = margin + Math.floor(i / kolom) * (o.h + jarak);


                    // Menggambar foto
                    ctx.drawImage(foto, x, y);


                    // Memberikan garis tepi pada foto
                    ctx.strokeStyle = "#c7c7c7";
                    ctx.lineWidth = 2;
                    ctx.strokeRect(x, y, o.w, o.h);

                });


            // Menyimpan halaman yang sudah selesai dibuat
            halaman.push(c);

        }


        // Mengembalikan seluruh halaman A4
        return halaman;

    },

};