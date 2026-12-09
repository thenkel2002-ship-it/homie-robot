"""pack_mech.py - build mech.html from mech_src.html with mech.glb + people.glb embedded (no network fetch needed)."""
import base64, os
H = os.path.dirname(os.path.abspath(__file__))
s = open(os.path.join(H, "mech_src.html"), encoding="utf-8").read()
data = "".join(f'<script type="text/plain" id="{i}">{base64.b64encode(open(os.path.join(H, f), "rb").read()).decode()}</script>\n'
               for i, f in (("mechData", "mech.glb"), ("peopleData", "people.glb")))
open(os.path.join(H, "mech.html"), "w", encoding="utf-8").write(s.replace("<!--DATA-->", data))
print("mech.html", os.path.getsize(os.path.join(H, "mech.html")) // 1024, "KB")
