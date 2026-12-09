"""pack.py - build index.html from src.html with the 3 GLB models embedded (no network fetch needed)."""
import base64, os
H = os.path.dirname(os.path.abspath(__file__))
s = open(os.path.join(H, "src.html"), encoding="utf-8").read()
data = "".join(f'<script type="text/plain" id="{i}">{base64.b64encode(open(os.path.join(H, f), "rb").read()).decode()}</script>\n'
               for i, f in (("homieData", "homie.glb"), ("peopleData", "people.glb"), ("denData", "den.glb")))
open(os.path.join(H, "index.html"), "w", encoding="utf-8").write(s.replace("<!--DATA-->", data))
print("index.html", os.path.getsize(os.path.join(H, "index.html")) // 1024, "KB")
