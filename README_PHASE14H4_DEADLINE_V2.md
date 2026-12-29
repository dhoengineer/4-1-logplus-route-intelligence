# Phase 14H.4 — Deadline Stress Generator V2 (Slack-Aware)

**Status paket:** unit-tested; verified against the Phase 14H.4 simulation fixture (25 stops, 15 `time_window`, 10 `date_only`, 48 vehicle-shift availability rows).

**Semua output berlabel `SIMULATION ONLY`.** Paket ini hanya menyiapkan dataset eksperimen. Paket ini tidak menjalankan dispatch, tidak menggunakan data operasional perusahaan, dan tidak mengubah optimizer Phase 14G.2.

## 1. Isi paket

| File | Fungsi |
|---|---|
| `src/phase14h4_deadline_scenarios.py` | Logika validasi, transformasi berbasis slack, audit, hash, dan proteksi folder |
| `scripts/build_phase14h4_deadline_scenarios.py` | CLI untuk membangun tiga dataset |
| `scripts/run_phase14h4_deadline_v2_experiments.ps1` | Runner opsional: 12 run valid (2 skenario × 6 sesi) dan 1 invalid validation test |
| `tests/test_phase14h4_deadline_scenarios.py` | 7 unit tests |

## 2. Tiga skenario baru

Generator membuat **folder baru yang terpisah** dari `phase14g_inputs` dan `phase14h_inputs`:

`data/samples/phase14_bekasi_pilot/phase14h4_deadline_stress_v2/`

| Folder skenario | Aturan | Hasil yang diharapkan |
|---|---|---|
| `deadline_minus_15min_valid` | Minta pengurangan deadline 15 menit; setiap stop dibatasi oleh slack yang tersedia | Semua `time_window` tetap feasible |
| `deadline_minus_30min_valid` | Minta pengurangan deadline 30 menit; setiap stop dibatasi oleh slack yang tersedia | Semua `time_window` tetap feasible |
| `deadline_invalid_STOP602` | Khusus STOP-602, terapkan pengurangan penuh 15 menit tanpa pembatas slack | Satu input time window sengaja tidak feasible; validator optimizer diharapkan menolak |

Setiap skenario adalah salinan lengkap folder input sumber. Hanya `time_windows.csv` yang boleh berubah. File lain, seperti delivery stops, availability, kendaraan, dan matriks perjalanan, disalin tanpa perubahan.

### Cara menghitung valid deadline stress

Untuk stop dengan `deadline_type=time_window`:

`available_slack_min = latest_finish - service_duration - earliest_service_start`

`actual_reduction_min = min(requested_reduction_min, available_slack_min)`

Kedua batas berikut dipindahkan lebih awal dengan nilai aktual yang sama:
- `latest_service_finish_datetime`
- `latest_arrival_before_service_datetime`

`earliest_service_start_datetime` dan `service_duration_min` tetap.

Contoh STOP-602:

- Earliest service start: 08:30
- Latest service finish awal: 09:00
- Durasi pelayanan: 25 menit
- Slack awal: 5 menit
- Skenario valid -15: requested 15, actual 5, slack akhir 0, latest finish 08:55
- Skenario valid -30: requested 30, actual 5, slack akhir 0, latest finish 08:55

Stop dengan slack setidaknya 15/30 menit menerima pengurangan penuh. Stop dengan slack yang lebih kecil hanya menerima pengurangan sampai slack habis.

### Date-only

Baris `date_only` tidak diubah sama sekali. Tidak ada jam operasional yang ditambahkan atau disimpulkan. Pada fixture yang diaudit, 10 baris `date_only` tetap utuh dan 15 baris `time_window` diproses.

### Pengujian invalid STOP-602

STOP-602 sengaja diberi requested/actual reduction 15 menit meskipun slack awal hanya 5 menit. Hasil yang diharapkan:

- Latest service finish baru: 08:45
- Latest arrival baru: 08:20
- Earliest service start: 08:30
- Durasi pelayanan: 25 menit
- Slack akhir: -10 menit
- Tepat satu baris invalid: STOP-602

Dataset ini **bukan** input valid untuk menjalankan enam sesi. Tujuannya khusus untuk memastikan validator menolak dataset yang mustahil. Jalankan satu pengujian validasi, misalnya dengan `--session-id SHD-BKS-006`.

## 3. Perlindungan data dan overwrite

- Default input sumber: `data/samples/phase14_bekasi_pilot/phase14g_inputs`.
- Default output skenario: `data/samples/phase14_bekasi_pilot/phase14h4_deadline_stress_v2`.
- Default manifest/audit: `reports/phase14h/deadline_stress_v2/generator`.
- `phase14g_inputs` di-hash sebelum dan sesudah proses. Perubahan sumber akan menggagalkan generator.
- Folder `phase14h_inputs` lama di-hash sebelum dan sesudah proses. Paket menolak lokasi output/report yang bertabrakan dengan folder tersebut.
- Setiap salinan skenario diverifikasi: hanya `time_windows.csv` yang boleh berbeda dari sumber.
- Generator **tidak menyediakan `--overwrite`**. Jika hasil dengan nama yang sama sudah ada, proses berhenti tanpa menimpa. Untuk rebuild, gunakan nama output dan report baru.

## 4. Langkah eksekusi di Windows PowerShell

Jalankan semua perintah dari **root folder proyek**:

`C:\AI ENGINEER ROADMAP\AI ENGINEER CLASS\4-1-logplus-route-intelligence`

### Langkah A — Ekstrak paket

Ekstrak ZIP ke root proyek dan pilih **merge/replace hanya untuk file add-on dengan nama yang sama**. Paket menambahkan satu file di `src`, dua file di `scripts`, satu file di `tests`, dan README ini. Paket tidak berisi file optimizer atau dataset baseline.

### Langkah B — Jalankan unit tests

```powershell
python -m unittest discover -s tests -p "test_phase14h4_deadline_scenarios.py" -v
```

Hasil yang diharapkan: **7 tests, OK**.

### Langkah C — Bangun tiga skenario

```powershell
python scripts/build_phase14h4_deadline_scenarios.py
```

Generator menggunakan default paths di atas. Hasil yang diharapkan pada dataset pilot:

- `GENERATOR_PASS`
- 3 skenario dibuat
- Phase 14G source unchanged: `True`
- Existing Phase 14H input unchanged: `True`
- 15 time-window rows, 10 date-only unchanged per skenario
- Dua skenario valid: 0 infeasible windows
- Skenario invalid: tepat 1 infeasible window, STOP-602, slack `5` menjadi `-10`

### Langkah D — Periksa manifest dan audit

Manifest dan audit berada di:

`reports/phase14h/deadline_stress_v2/generator/`

File yang dihasilkan:

- `PHASE14H4_DEADLINE_V2_MANIFEST.json`
- `PHASE14H4_DEADLINE_V2_MANIFEST.csv`
- `deadline_minus_15min_valid_transform_audit.csv`
- `deadline_minus_30min_valid_transform_audit.csv`
- `deadline_invalid_STOP602_transform_audit.csv`

Contoh pemeriksaan STOP-602:

```powershell
Import-Csv "reports/phase14h/deadline_stress_v2/generator/deadline_minus_15min_valid_transform_audit.csv" |
  Where-Object { $_.stop_id -eq "STOP-602" } |
  Format-List
```

Field penting: `available_slack_before_min`, `requested_reduction_min`, `actual_reduction_min`, `unapplied_reduction_min`, `slack_after_min`, dan `window_feasible_after_stress`.

### Langkah E — Smoke test optimizer pada dua skenario valid

Jalankan STOP-602 pada kedua dataset valid untuk menguji kondisi paling ketat. Kedua perintah diharapkan exit code `0` dan menghasilkan session summary.

```powershell
python scripts/run_phase14g_optimizer.py `
  --input-dir "data/samples/phase14_bekasi_pilot/phase14h4_deadline_stress_v2/deadline_minus_15min_valid" `
  --output-dir "reports/phase14h/deadline_stress_v2/smoke_15min_SHD-BKS-006" `
  --session-id SHD-BKS-006 --time-limit 20 --cost-scenario medium_100pct --waiting-cost-per-min 150
```

```powershell
python scripts/run_phase14g_optimizer.py `
  --input-dir "data/samples/phase14_bekasi_pilot/phase14h4_deadline_stress_v2/deadline_minus_30min_valid" `
  --output-dir "reports/phase14h/deadline_stress_v2/smoke_30min_SHD-BKS-006" `
  --session-id SHD-BKS-006 --time-limit 20 --cost-scenario medium_100pct --waiting-cost-per-min 150
```

### Langkah F — Full experiment valid + invalid validation test

Setelah kedua smoke test valid berhasil, jalankan runner opsional:

```powershell
.\scripts\run_phase14h4_deadline_v2_experiments.ps1
```

Runner menggunakan array argumen native Python (bukan string command gabungan) dan menjalankan:

- 6 sesi × `deadline_minus_15min_valid` = 6 run
- 6 sesi × `deadline_minus_30min_valid` = 6 run
- 1 validasi `deadline_invalid_STOP602` pada SHD-BKS-006 = 1 run

Hasil disimpan ke:

`reports/phase14h/deadline_stress_v2/optimizer_runs/`

- `full_experiment_summary.csv`
- `session_summary_combined.csv` (hanya sesi yang menghasilkan session summary)
- Folder log per run, masing-masing berisi `console.log` dan output optimizer.

Ekspektasi: 12 run valid dapat melewati validasi input dan menghasilkan output/session summary. Status feasibility rute tetap harus dibaca dari masing-masing `phase14g_session_summary.csv`; valid secara matematis per stop tidak menjamin solver pasti menemukan rute yang feasible. Pengujian invalid diharapkan exit code `1`, pesan secara eksplisit menyebut STOP-602 tidak feasible, dan tidak menghasilkan session summary.

Runner tidak menimpa hasil sebelumnya. Bila folder hasil sudah ada, pindahkan/arsipkan folder tersebut atau gunakan run root baru dengan mengubah `$runRoot` di bagian awal script.

## 5. Batasan interpretasi

Hasil generator hanya membuktikan transformasi data dan integritas file. Hasil optimizer selanjutnya harus tetap diaudit, termasuk feasibility, seluruh stop terlayani, route plan, vehicle shift summary, dan estimated cost. Valid pada generator berarti setiap baris `time_window` tetap mempunyai rentang pelayanan minimum yang cukup; hal itu tidak menjamin rute multi-stop dapat disusun oleh solver. Seluruh kapasitas, waktu tempuh, serta biaya tetap merupakan asumsi simulasi. Dataset ini bukan dasar dispatch atau ETA pelanggan aktual.
