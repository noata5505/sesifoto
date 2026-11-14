/*
 * BgRemove: menghapus background asli menggunakan AI.
 * Seluruh proses berjalan di browser dan foto tidak diunggah ke server.
 */

const BgRemove = {

    // URL library AI untuk menghapus background
    URL: "https://cdn.jsdelivr.net/npm/@imgly/background-removal@1.5.5/+esm",

    // Menyimpan modul agar tidak perlu diimpor berulang kali
    _modul: null,


    // Memproses penghapusan background pada canvas
    async proses(canvas, onProgress) {

        // Memuat modul AI jika belum tersedia
        this._modul = this._modul || (await import(this.URL));


        // Mengubah canvas menjadi Blob berformat PNG
        const blob = await new Promise((r) => {
            canvas.toBlob(r, "image/png");
        });


        // Menghapus background menggunakan AI
        const hasil = await this._modul.removeBackground(blob, {

            // Memantau perkembangan proses AI
            progress: (key, sekarang, total) => {

                onProgress && onProgress(
                    key.startsWith("fetch") ? "unduh" : "proses",
                    total ? sekarang / total : 0
                );

            },

        });


        // Mengubah hasil Blob menjadi canvas
        return this.blobKeCanvas(hasil);

    },


    // Mengubah Blob hasil AI menjadi elemen canvas
    blobKeCanvas(blob) {

        return new Promise((ok, gagal) => {

            // Membuat URL sementara dari Blob
            const url = URL.createObjectURL(blob);

            const img = new Image();


            // Menjalankan proses setelah gambar berhasil dimuat
            img.onload = () => {

                const c = document.createElement("canvas");

                c.width = img.width;
                c.height = img.height;


                // Menggambar gambar ke dalam canvas
                c.getContext("2d").drawImage(img, 0, 0);


                // Membersihkan URL sementara
                URL.revokeObjectURL(url);


                // Mengembalikan canvas hasil
                ok(c);

            };


            // Menangani kesalahan saat gambar dimuat
            img.onerror = gagal;


            // Memuat gambar dari URL sementara
            img.src = url;

        });

    },

};