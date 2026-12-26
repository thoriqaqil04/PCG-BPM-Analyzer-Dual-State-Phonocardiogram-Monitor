import serial, threading, time, csv
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.image as mpimg
from collections import deque
from matplotlib.animation import FuncAnimation
from datetime import datetime, timedelta
import queue
import os
from matplotlib.patches import Rectangle, FancyBboxPatch
import tkinter as tk # Tambahkan Tkinter
from tkinter import filedialog # Tambahkan filedialog

# =====================
# 🔧 KONFIGURASI DASAR
# =====================
SERIAL_PORT = 'COM10'
BAUDRATE = 115200
FS = 500
V_REF = 1.0 # Tegangan referensi untuk perhitungan dB (default 1.0 V)

# =====================
# 📊 DISPLAY KONFIG
# =====================
window_time = 7.5
window_size = int(FS * window_time)
volt_range = 5.0
time_axis = np.linspace(0, window_time, window_size)

buffers = {
"RAW": deque([0.0]*window_size, maxlen=window_size),
"FILTER": deque([0.0]*window_size, maxlen=window_size),
"ENVELOPE": deque([0.0]*window_size, maxlen=window_size),
}

# =====================
# 💓 BPM & DB TRACKING
# =====================
current_bpm = 0
current_db = 0.0 # Variabel baru untuk nilai dB
bpm_history = deque(maxlen=50)

# =====================
# ⏱️ TIMER VARIABLES
# =====================
start_time = None
pause_time = 0
last_pause_start = None
is_monitoring = False
elapsed_time = 0

# =====================
# 💾 CSV SAVING VARIABLES
# =====================
csv_queue = queue.Queue()
csv_file = None
csv_writer = None
csv_filename = ""
csv_recording = False
save_directory = "C:/PCG_Recordings" # Direktori default, akan diupdate
save_directory_updated = False # Flag untuk menandai apakah user sudah memilih folder

running = True
save_requested = False
data_received = 0

# =====================
# 📂 FUNGSI PEMILIH FOLDER
# =====================

def get_save_directory():
"""Memunculkan dialog untuk memilih direktori penyimpanan."""
# Pastikan Tkinter berjalan di main thread untuk GUI, jadi ini akan dipanggil dari matplotlib event loop
try:
# Menyembunyikan root Tkinter window yang tidak diperlukan
root = tk.Tk()
root.withdraw() 

# Membuka dialog pemilih direktori
folder_selected = filedialog.askdirectory(
initialdir=os.path.expanduser("~"), # Mulai dari Home Directory
title="Pilih Folder Penyimpanan PCG"
)

root.destroy()

if folder_selected:
return folder_selected
else:
return None
except Exception as e:
print(f"❌ Error memanggil dialog folder: {e}")
return None

# =====================
# 💾 THREAD CSV WRITER
# =====================
def csv_writer_thread():
global csv_file, csv_writer, csv_recording

while True:
try:
if not running:
break
if csv_recording and csv_writer:
try:
data = csv_queue.get(timeout=0.1)

timestamp_str = data[0]
elapsed_sec = data[1]
time_str = data[2]
raw = data[3]
filtered = data[4]
envelope = data[5]
bpm = data[6]

csv_writer.writerow([
timestamp_str,
f"{elapsed_sec:.3f}",
time_str,
f"{raw:.4f}",
f"{filtered:.4f}",
f"{envelope:.4f}",
f"{bpm:.0f}"
])

# Flush setiap 50 data untuk menghindari kehilangan data saat crash
if data_received % 50 == 0:
csv_file.flush()

except queue.Empty:
continue
else:
time.sleep(0.1)

except Exception as e:
print(f"❌ CSV Writer Error: {e}")
time.sleep(0.1)

threading.Thread(target=csv_writer_thread, daemon=True).start()

# =====================
# 🧵 THREAD SERIAL + BPM
# =====================
def serial_thread():
global data_received, current_bpm, bpm_history
global elapsed_time, start_time, pause_time

try:
# Gunakan 'try-except' untuk membuat serial.Serial lebih aman jika COM port tidak tersedia
try:
ser = serial.Serial(SERIAL_PORT, BAUDRATE, timeout=1)
print("✅ Serial terbuka:", SERIAL_PORT)
time.sleep(2)
ser.reset_input_buffer()
except serial.SerialException as se:
print(f"❌ Gagal membuka serial port {SERIAL_PORT}: {se}")
# Nonaktifkan is_monitoring secara default jika gagal koneksi
global is_monitoring 
is_monitoring = False
while running:
time.sleep(0.5)
return

while True:
if not running:
break

line = ser.readline().decode('ascii', errors='ignore').strip()
if not line or line.startswith('#'):
continue

parts = line.split(',')
if len(parts) < 4:
continue

try:
v0, v1, v2, bpm = map(float, parts)

# if data_received % 500 == 0:
#     print(f"DEBUG: v0={v0:.2f}, v1={v1:.2f}, v2={v2:.2f}, BPM={bpm}")

except ValueError:
continue

if is_monitoring:
buffers["RAW"].append(v0)
buffers["FILTER"].append(v1)
buffers["ENVELOPE"].append(v2)
data_received += 1

# Perhitungan elapsed_time di sini untuk akurasi data CSV
if start_time is not None:
elapsed_time = time.time() - start_time - pause_time

if bpm >= 0 and bpm < 250:
current_bpm = int(bpm)

if bpm > 0:
bpm_history.append(current_bpm)

if csv_recording:
timestamp = datetime.now()
timestamp_str = timestamp.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]

hours = int(elapsed_time // 3600)
minutes = int((elapsed_time % 3600) // 60)
seconds = int(elapsed_time % 60)
time_str = f"{hours:02d}:{minutes:02d}:{seconds:02d}"

csv_data = [
timestamp_str,
elapsed_time,
time_str,
v0,
v1,
v2,
current_bpm
]

try:
csv_queue.put_nowait(csv_data)
except queue.Full:
# print("⚠ CSV Queue penuh, data dilewati")
pass

except Exception as e:
print("❌ Serial error (atau koneksi terputus):", e)
finally:
if 'ser' in locals() and ser.is_open:
ser.close()

threading.Thread(target=serial_thread, daemon=True).start()

# =========================================================
#       GUI & PLOT MODERN dengan GRADIENT & SHADOWS
# =========================================================

plt.style.use('seaborn-v0_8-darkgrid')
fig = plt.figure(figsize=(15, 9))
fig.patch.set_facecolor('#0a0e27') 

from matplotlib.gridspec import GridSpec
# Ubah rasio tinggi: [Header, Plot1, Plot2, Plot3]
gs = GridSpec(4, 3, figure=fig, height_ratios=[0.15, 1, 1, 1], 
hspace=0.25, wspace=0.3, top=0.92, bottom=0.08, left=0.06, right=0.94)

# =====================
# 🎨 HEADER SECTION
# =====================
header_ax = fig.add_subplot(gs[0, :])
header_ax.axis('off')

gradient = np.linspace(0, 1, 256).reshape(1, -1)
header_ax.imshow(gradient, aspect='auto', cmap='Blues_r', 
extent=[0, 1, 0, 1], alpha=0.3, zorder=0)

# Ganti path logo jika diperlukan
try:
logo_left = mpimg.imread(r"C:\Users\USER\Downloads\logopoltekkessby.png")
axl = fig.add_axes([0.02, 0.93, 0.08, 0.06])
axl.imshow(logo_left)
axl.axis('off')
except: 
pass

try:
logo_right = mpimg.imread(r"C:\Users\USER\Downloads\tekmed boys 3.png")
axr = fig.add_axes([0.90, 0.93, 0.08, 0.06])
axr.imshow(logo_right)
axr.axis('off')
except: 
pass

fig.text(0.5, 0.975, "PHONOCARDIOGRAM MONITORING SYSTEM",
ha='center', fontsize=20, fontweight='bold', 
color='#4fc3f7', family='sans-serif')
fig.text(0.5, 0.955, "Prodi STR Teknologi Elektromedis | Poltekkes Kemenkes Surabaya",
ha='center', fontsize=11, color='#81d4fa', style='italic')
fig.text(0.5, 0.935, "THORIQ • VATMA",
ha='center', fontsize=10, color='#b3e5fc', fontweight='bold')

# =====================
# 📊 SIGNAL PLOTS
# =====================
titles = ["ENVELOPE", "FILTERED SIGNAL", "RAW_SIGNAL"]
colors = ["#e91e63", '#00bcd4', '#ffc107'] 
icons = ["📡", "🔊", "📈"]

axs = []
lines = []

for i, (title, col, icon) in enumerate(zip(titles, colors, icons)):
ax = fig.add_subplot(gs[i+1, :2])

ax.set_facecolor('#151b3d')

ax.grid(True, linestyle=':', color='#2a3f5f', alpha=0.5, linewidth=0.8)
ax.spines['top'].set_color('#2a3f5f')
ax.spines['right'].set_color('#2a3f5f')
ax.spines['bottom'].set_color('#4a6fa5')
ax.spines['left'].set_color('#4a6fa5')
ax.spines['top'].set_linewidth(1.5)
ax.spines['right'].set_linewidth(1.5)
ax.spines['bottom'].set_linewidth(1.5)
ax.spines['left'].set_linewidth(1.5)

ax.set_xlabel('Time (s)', color='#90caf9', fontsize=10, fontweight='bold')
ax.set_ylabel('Voltage (V)', color='#90caf9', fontsize=10, fontweight='bold')
ax.tick_params(colors='#90caf9', labelsize=9)

ax.text(0.02, 0.92, f"{icon} {title}", 
transform=ax.transAxes,
fontsize=13, fontweight='bold', color=col,
bbox=dict(boxstyle='round,pad=0.5', facecolor='#0a0e27', 
edgecolor=col, linewidth=2, alpha=0.9),
zorder=10)

ax.set_xlim(0, window_time)

line, = ax.plot([], [], lw=2.5, color=col, alpha=0.9, zorder=5)
ax.plot([], [], lw=5, color=col, alpha=0.3, zorder=4)

lines.append(line)
axs.append(ax)

# =====================
# 💓 BPM PANEL
# =====================
bpm_ax = fig.add_subplot(gs[1, 2])
bpm_ax.axis('off')
bpm_ax.set_xlim(0, 1)
bpm_ax.set_ylim(0, 1)

card_bg_bpm = FancyBboxPatch((0.05, 0.1), 0.9, 0.8, 
boxstyle="round,pad=0.05", 
facecolor='#1a237e', edgecolor='#4fc3f7', 
linewidth=3, alpha=0.95, zorder=1)
bpm_ax.add_patch(card_bg_bpm)

bpm_ax.text(0.5, 0.85, "♥️ HEART RATE", ha='center', va='center',
fontsize=14, color='#4fc3f7', fontweight='bold', zorder=10)

bpm_text = bpm_ax.text(0.5, 0.45, "---", ha='center', va='center',
fontsize=72, color='#ffffff', fontweight='bold', zorder=10)

bpm_ax.text(0.5, 0.15, "beats/min", ha='center', va='center',
fontsize=11, color='#90caf9', style='italic', zorder=10)

# =====================
# 📢 DB LEVEL PANEL
# =====================
db_ax = fig.add_subplot(gs[2, 2]) 
db_ax.axis('off')
db_ax.set_xlim(0, 1)
db_ax.set_ylim(0, 1)

card_bg_db = FancyBboxPatch((0.05, 0.1), 0.9, 0.8,
boxstyle="round,pad=0.05",
facecolor='#1a237e', edgecolor='#ff6f00', 
linewidth=3, alpha=0.95, zorder=1)
db_ax.add_patch(card_bg_db)

db_ax.text(0.5, 0.85, "📢 SOUND LEVEL", ha='center', va='center',
fontsize=12, color='#ff6f00', fontweight='bold', zorder=10)

db_text = db_ax.text(0.5, 0.45, "0.0", ha='center', va='center',
fontsize=48, color='#ffffff', fontweight='bold', zorder=10)

db_ax.text(0.5, 0.15, "dB", ha='center', va='center',
fontsize=11, color='#ff6f00', style='italic', zorder=10)

# =====================
# ⏱️ TIMER & STATUS PANEL
# =====================
timer_ax = fig.add_subplot(gs[3, 2])
timer_ax.axis('off')
timer_ax.set_xlim(0, 1)
timer_ax.set_ylim(0, 1)

# Card background
timer_card = FancyBboxPatch((0.05, 0.1), 0.9, 0.8,
boxstyle="round,pad=0.05",
facecolor='#1a237e', edgecolor='#81c784',
linewidth=3, alpha=0.95, zorder=1)
timer_ax.add_patch(timer_card)

timer_ax.text(0.5, 0.85, "⏱ ELAPSED TIME", ha='center', va='center',
fontsize=12, color='#81c784', fontweight='bold', zorder=10)

timer_text = timer_ax.text(0.5, 0.45, "00:00:00", ha='center', va='center',
fontsize=42, color='#ffffff', fontweight='bold', 
family='monospace', zorder=10)

# Status info (diposisikan di bawah Plot ke-3 di panel kiri)
status_ax = fig.add_axes([0.06, 0.08, 0.60, 0.04]) # Disesuaikan
status_ax.axis('off')
status_ax.set_xlim(0, 1)
status_ax.set_ylim(0, 1)

status_text = status_ax.text(0.3, 0.70, "■ READY", ha='center', va='center',
fontsize=12, color='#90caf9', fontweight='bold')

data_text = status_ax.text(0.7, 0.70, "Data: 0", ha='center', va='center',
fontsize=9, color='#90caf9')


# =====================
# 🎮 CONTROL PANEL (Bottom)
# =====================
control_ax = fig.add_axes([0.06, 0.01, 0.88, 0.05])
control_ax.axis('off')
control_ax.set_xlim(0, 1)
control_ax.set_ylim(0, 1)

control_bg = Rectangle((0, 0), 1, 1, facecolor='#1a237e', 
edgecolor='#4fc3f7', linewidth=2, alpha=0.9)
control_ax.add_patch(control_bg)

controls = [
("A", "START/RESUME", "#4caf50", "start_stop"),
("P", "PAUSE", "#ff9800", "pause"),
("T", "STOP MONITORING", "#ff6f00", "stop_only"), 
("R", "SAVE & RESET", "#f44336", "reset_save"),
("S", "SNAPSHOT", "#00bcd4", "snapshot"),
("Q", "QUIT", "#9e9e9e", "quit")
]

x_positions = [0.1, 0.28, 0.46, 0.64, 0.82, 0.95]
control_texts = {} 

for i, ((key, desc, col, tag), x_pos) in enumerate(zip(controls, x_positions)):
width = 0.16 if tag != 'quit' else 0.08

button_rect = Rectangle((x_pos - width/2, 0.05), width, 0.9, 
facecolor=col, edgecolor=col, linewidth=2, alpha=0.3, 
zorder=1, transform=control_ax.transAxes)
control_ax.add_patch(button_rect)

key_text = control_ax.text(x_pos, 0.65, key, ha='center', va='center',
fontsize=14, color='white', fontweight='bold',
bbox=dict(boxstyle='round,pad=0.3', facecolor='#0a0e27',
edgecolor='white', linewidth=1.5, alpha=0.7), zorder=10)

desc_text = control_ax.text(x_pos, 0.25, desc, ha='center', va='center',
fontsize=8, color='white', fontweight='bold', zorder=10)

control_texts[tag] = (key_text, button_rect)

control_ax.text(0.01, 0.5, "KEYBOARD SHORTCUTS:", ha='left', va='center',
fontsize=8, color='#90caf9', fontweight='bold')


# =====================
# 🔄 FUNGSI KONTROL
# =====================

def start_monitoring_func():
global is_monitoring, start_time, last_pause_start, csv_recording, csv_file, csv_writer, csv_filename, pause_time, save_directory, save_directory_updated

if is_monitoring:
return # Sudah berjalan

# Meminta user memilih folder jika belum pernah dipilih
if not save_directory_updated:
new_dir = get_save_directory()
if new_dir:
save_directory = new_dir
save_directory_updated = True
print(f"📂 Direktori penyimpanan diatur ke: {save_directory}")
else:
print("⚠ Pembatalan: Pemilihan folder dibatalkan. Monitoring tidak dimulai.")
return

is_monitoring = True

if start_time is None:
# Perekaman baru dimulai
start_time = time.time()
pause_time = 0

try:
os.makedirs(save_directory, exist_ok=True)
timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
csv_filename = os.path.join(save_directory, f"PCG_Recording_{timestamp}.csv")

# Buka file CSV
csv_file = open(csv_filename, 'w', newline='')
csv_writer = csv.writer(csv_file)

csv_writer.writerow([
"Timestamp", "Time_s", "Time_HH:MM:SS",
"RAW", "FILTER", "ENVELOPE", "BPM"
])

csv_recording = True
print(f"✅ CSV Recording dimulai: {csv_filename}")

except Exception as e:
print(f"❌ Error membuka CSV: {e}")
csv_recording = False

elif last_pause_start is not None:
# Lanjutkan dari pause
pause_time += time.time() - last_pause_start
last_pause_start = None
csv_recording = True

print("▶️ MONITORING STARTED")

def pause_monitoring_func():
global is_monitoring, last_pause_start, csv_recording

if not is_monitoring:
return # Sudah di-pause

is_monitoring = False
last_pause_start = time.time()
csv_recording = False
print("⏸ MONITORING PAUSED")

def stop_monitoring_func():
"""Hentikan akuisisi data dan timer, tapi JANGAN reset elapsed time atau buffer."""
global is_monitoring, last_pause_start, csv_recording

if not is_monitoring and start_time is None:
return # Sudah berhenti

is_monitoring = False
csv_recording = False 
last_pause_start = None 

print("🛑 MONITORING STOPPED (Data di Buffer dan Timer Tetap)")


def stop_and_save_func():
"""Hentikan, Simpan CSV, dan Reset Timer & Buffer."""
global is_monitoring, csv_recording, csv_file, csv_writer, start_time, pause_time, last_pause_start, data_received, save_directory, save_directory_updated

# 1. Pastikan Monitoring Berhenti
is_monitoring = False
csv_recording = False
last_pause_start = None

# 2. Tutup File CSV (Simpan)
q_size = csv_queue.qsize()
if q_size > 0:
print(f"⏳ Menunggu CSV Queue selesai ({q_size} data tersisa)...")
time.sleep(q_size * 0.005) # Estimasikan waktu tunggu

if csv_file:
try:
csv_file.flush()
csv_file.close()
print(f"✅ CSV tersimpan: {csv_filename}")
csv_file = None
csv_writer = None
except Exception as e:
print(f"❌ Error menutup CSV: {e}")

# 3. Reset Timer dan Buffer
start_time = None
pause_time = 0
data_received = 0
save_directory_updated = False # Reset flag agar user memilih folder lagi

for key in buffers.keys():
buffers[key].clear()
buffers[key].extend([0.0] * window_size)

print("🔄 STOP, CSV SAVED & ALL RESET")

def quit_app_func():
global running
running = False
plt.close(fig)


# =====================
# 🎮 EVENT HANDLERS
# =====================

def on_key(event):
global save_requested

if event.key == 'a':
start_monitoring_func()
elif event.key == 'p':
pause_monitoring_func()
elif event.key == 't':
stop_monitoring_func()
elif event.key == 'r':
stop_and_save_func()
elif event.key == 's':
save_requested = True # Trigger snapshot di update()
elif event.key == 'q':
quit_app_func()

def on_click(event):
if event.inaxes != control_ax:
return

for tag, (text_obj, rect_obj) in control_texts.items():
if rect_obj.contains(event)[0]:
if tag == 'start_stop':
start_monitoring_func()
elif tag == 'pause':
pause_monitoring_func()
elif tag == 'stop_only':
stop_monitoring_func()
elif tag == 'reset_save':
stop_and_save_func()
elif tag == 'snapshot':
global save_requested
save_requested = True
elif tag == 'quit':
quit_app_func()
# Visual feedback on click
rect_obj.set_alpha(0.8)
fig.canvas.draw_idle()
time.sleep(0.05)
rect_obj.set_alpha(0.3)
fig.canvas.draw_idle()
break


fig.canvas.mpl_connect('key_press_event', on_key)
fig.canvas.mpl_connect('button_press_event', on_click)


frame_count = 0

def update(frame):
global save_requested, frame_count, current_bpm, elapsed_time, current_db, save_directory, save_directory_updated
frame_count += 1

# --- Update Timer ---
if is_monitoring and start_time is not None:
elapsed_time = time.time() - start_time - pause_time
elif not is_monitoring and start_time is not None and last_pause_start is None:
pass

hours = int(elapsed_time // 3600)
minutes = int((elapsed_time % 3600) // 60)
seconds = int(elapsed_time % 60)
timer_str = f"{hours:02d}:{minutes:02d}:{seconds:02d}"

timer_color = '#4caf50' if is_monitoring and csv_recording else ('#ff6f00' if not is_monitoring and start_time is not None and last_pause_start is None else ('#f44336' if not is_monitoring and start_time is not None else '#90caf9'))
timer_text.set_text(timer_str)
timer_text.set_color(timer_color)

# --- Update Plot Signals ---
for ax, line, (key, buf) in zip(axs, lines, buffers.items()):
sig = np.array(buf)
if len(sig) > 0:
line.set_data(time_axis[-len(sig):], sig)

# Auto-scaling Y-axis
y_min, y_max = np.min(sig), np.max(sig)
y_range = y_max - y_min
padding = y_range * 0.1 

if y_range < 0.001:
y_min, y_max = -0.5, 5.5
else:
y_min -= padding
y_max += padding

ax.set_ylim(y_min, y_max)
else:
ax.set_ylim(-0.5, 5.5)


# --- Perhitungan & Update dB ---
if frame_count % 3 == 0:
filtered_sig = np.array(buffers["FILTER"])

if is_monitoring and len(filtered_sig) > window_size // 10:
rms_value = np.sqrt(np.mean((filtered_sig - np.mean(filtered_sig))**2))

if rms_value > 1e-6:
current_db = 20 * np.log10(rms_value / V_REF)
else:
current_db = -100.0 

db_text.set_text(f"{current_db:.1f}")

if -30 <= current_db <= 0:
db_color = '#4caf50'
card_bg_db.set_edgecolor('#4caf50')
elif -40 <= current_db < -30:
db_color = '#ff9800'
card_bg_db.set_edgecolor('#ff9800')
else:
db_color = '#f44336'
card_bg_db.set_edgecolor('#f44336')

db_text.set_color(db_color)
else:
db_text.set_text("0.0")
db_text.set_color('#ff6f00')
card_bg_db.set_edgecolor('#ff6f00')
current_db = 0.0


# --- Update Status ---
if frame_count % 10 == 0:
if is_monitoring and csv_recording:
status_text.set_text("🔴 RECORDING")
status_text.set_color('#4caf50')
elif is_monitoring and not csv_recording:
status_text.set_text("▶️ MONITORING (NO CSV)")
status_text.set_color('#ff9800')
elif start_time is not None and last_pause_start is not None:
status_text.set_text("⏸ PAUSED")
status_text.set_color('#f44336')
elif start_time is not None and not is_monitoring and last_pause_start is None:
status_text.set_text("🛑 STOPPED (Data Ready)")
status_text.set_color('#ff6f00')
else:
status_text.set_text("■ READY")
status_text.set_color('#90caf9')

data_text.set_text(f"Data: {data_received}")

# --- Update BPM Display ---
if frame_count % 3 == 0:
if current_bpm > 0:
display_bpm = current_bpm

if 60 <= display_bpm <= 100:
bpm_color = '#4caf50'
card_bg_bpm.set_edgecolor('#4caf50')
elif 40 <= display_bpm < 60 or 100 < display_bpm <= 120:
bpm_color = '#ff9800'
card_bg_bpm.set_edgecolor('#ff9800')
else:
bpm_color = '#f44336'
card_bg_bpm.set_edgecolor('#f44336')

bpm_text.set_text(f"{display_bpm}")
bpm_text.set_color(bpm_color)
else:
bpm_text.set_text("---")
bpm_text.set_color('#90caf9')
card_bg_bpm.set_edgecolor('#4fc3f7')

# --- Quick Save Snapshot ---
if save_requested:
# Panggil pemilih folder untuk Snapshot
new_dir = get_save_directory()
if new_dir:
temp_save_directory = new_dir
else:
print("⚠ Snapshot dibatalkan: Pemilihan folder dibatalkan.")
save_requested = False
return

timestamp = time.strftime("%Y%m%d_%H%M%S")
filename = f"pcg_snapshot_{timestamp}.csv"
snapshot_path = os.path.join(temp_save_directory, filename)

try:
os.makedirs(temp_save_directory, exist_ok=True)
with open(snapshot_path, 'w', newline='') as f:
w = csv.writer(f)
w.writerow(["Sample", "Time_s", "RAW", "FILTER", "ENVELOPE", "BPM", "dB"])

for i in range(len(buffers["RAW"])):
sample_time = i / FS
w.writerow([
i,
f"{sample_time:.3f}",
f"{buffers['RAW'][i]:.4f}",
f"{buffers['FILTER'][i]:.4f}",
f"{buffers['ENVELOPE'][i]:.4f}",
current_bpm,
f"{current_db:.2f}" 
])
print(f"✅ Snapshot tersimpan: {snapshot_path}")
except Exception as e:
print(f"❌ Error menyimpan snapshot: {e}")

save_requested = False

return lines + [bpm_text, db_text, status_text, data_text, timer_text]

# Set interval lebih rendah (misalnya 50ms = 20 FPS)
ani = FuncAnimation(fig, update, interval=50, blit=True, cache_frame_data=False)

print("\n" + "="*60)
print("🎮 PHONOCARDIOGRAM MONITORING SYSTEM")
print("="*60)
print(f"🔬 dB Reference Voltage (V_REF): {V_REF} V")
print("  [A]      : START/RESUME Monitoring (Meminta folder save pertama kali)")
print("  [P]      : PAUSE Monitoring")
print("  [T]      : STOP Monitoring (Tidak Save/Reset)")
print("  [R]      : STOP, SAVE CSV & RESET (Meminta folder save lagi saat 'A' berikutnya)")
print("  [S]      : Quick Snapshot (Selalu meminta folder save)")
print("  [Q]      : QUIT Application")
print("="*60)
print(f"📂 Direktori Default: {save_directory}")
print("="*60 + "\n")

plt.show()

# Final clean-up
if csv_file:
try:
csv_file.flush()
csv_file.close()
print(f"✅ CSV ditutup.")
except Exception as e:
print(f"❌ Error saat menutup CSV akhir: {e}")
