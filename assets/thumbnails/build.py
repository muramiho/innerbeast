import re, subprocess, os
from PIL import Image
BASE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 720

src = open(os.path.join(BASE, 'thumb-kantan.html')).read()
src = re.sub(r'<link[^>]*fonts\.(googleapis|gstatic)[^>]*>\n?', '', src)

# Render-only overrides: pin the artboard to the viewport origin at exact pixel size.
override = f'''<!doctype html>
<style>
@font-face{{
  font-family:"Noto Sans JP";
  src:url("file://{BASE}/NotoSansJP.ttf") format("truetype");
  font-weight:100 900; font-style:normal; font-display:block;
}}
html,body{{padding:0!important;margin:0!important;background:#000!important;
  gap:0!important;overflow:hidden!important}}
.stage{{position:fixed!important;left:0!important;top:0!important;
  width:{W}px!important;height:{H}px!important}}
.board{{width:{W}px!important;height:{H}px!important;aspect-ratio:auto!important;
  border-width:10px!important;box-shadow:none!important}}
.caption{{display:none!important}}
</style>
'''
open(os.path.join(BASE, 'render.html'), 'w').write(override + src)

raw = os.path.join(BASE, '_raw.png')
# The headless viewport comes out shorter than --window-size, so render tall and crop.
subprocess.run([
    '/opt/pw-browsers/chromium-1194/chrome-linux/chrome',
    '--headless=new', '--no-sandbox', '--disable-gpu', '--hide-scrollbars',
    '--force-device-scale-factor=1', f'--window-size={W},{H + 160}',
    '--virtual-time-budget=4000',
    f'--screenshot={raw}', f'file://{BASE}/render.html',
], stderr=subprocess.DEVNULL, check=True)

out = os.path.join(BASE, 'thumb-kantan.png')
im = Image.open(raw).convert('RGB')
assert im.width >= W and im.height >= H, im.size
im.crop((0, 0, W, H)).save(out)
os.remove(raw)

chk = Image.open(out).convert('RGB')
print('rendered', chk.size, 'corners', chk.getpixel((2, 2)), chk.getpixel((1277, 717)))
