import json, os
from html import escape
from urllib.parse import parse_qs
from fastapi import FastAPI, Request, Response, HTTPException
from fastapi.responses import HTMLResponse
from bot import reply

app = FastAPI()

def save(order):
    with open("orders.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps(order, ensure_ascii=False) + "\n")

@app.post("/whatsapp")
async def whatsapp(req: Request):
    form = parse_qs((await req.body()).decode())
    out = reply(form.get("From", ["?"])[0], form.get("Body", [""])[0], save=save)
    return Response(f"<Response><Message>{escape(out)}</Message></Response>", media_type="application/xml")

@app.post("/chat")
async def chat(req: Request):
    d = await req.json()
    return {"reply": reply("web:" + str(d.get("id", ""))[:40], str(d.get("text", ""))[:500], save=save)}

@app.get("/operator")
def operator(token: str = ""):
    if not os.getenv("OPERATOR_TOKEN") or token != os.environ["OPERATOR_TOKEN"]: raise HTTPException(403)
    return [json.loads(l) for l in open("orders.jsonl", encoding="utf-8")] if os.path.exists("orders.jsonl") else []

@app.get("/", response_class=HTMLResponse)
def index():
    return """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>MK Family бот</title>
<body style="font:16px sans-serif;max-width:600px;margin:auto;padding:12px"><h3>MK Family — AI-гид</h3><div id=log></div>
<input id=t style="width:75%;padding:8px" placeholder="Сообщение"><button id=b style="padding:8px">➤</button>
<script>const id=Math.random().toString(36).slice(2);
function add(s){const p=document.createElement('p');p.style.whiteSpace='pre-wrap';p.textContent=s;log.append(p);p.scrollIntoView()}
async function send(){const text=t.value.trim();if(!text)return;t.value='';add('Вы: '+text);
try{const r=await fetch('/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id,text})});add('Бот: '+(await r.json()).reply)}catch(e){add('Ошибка связи')}}
b.onclick=send;t.onkeydown=e=>{if(e.key=='Enter')send()}</script>"""

# --- WhatsApp Cloud API (Meta) ---
import urllib.request
from fastapi import BackgroundTasks
from fastapi.responses import PlainTextResponse
SEEN = set()

@app.get("/meta")
def meta_verify(req: Request):
    q = req.query_params
    if os.getenv("META_VERIFY") and q.get("hub.verify_token") == os.environ["META_VERIFY"]:
        return PlainTextResponse(q.get("hub.challenge", ""))
    raise HTTPException(403)

def meta_answer(phone_id, to, text):
    # Казахстанские номера приходят как 77..., а в списке получателей Meta могут быть записаны как 787...
    body = {"messaging_product": "whatsapp", "to": to, "text": {"body": reply(to, text, save=save)}}
    for number in (to, "78" + to[1:] if to.startswith("77") else None):
        if not number: return
        body["to"] = number
        r = urllib.request.Request(f"https://graph.facebook.com/{os.getenv('META_API', 'v23.0')}/{phone_id}/messages",
            json.dumps(body).encode(), {"Authorization": "Bearer " + os.environ["META_TOKEN"], "Content-Type": "application/json"})
        try:
            urllib.request.urlopen(r, timeout=10); return
        except Exception as e:
            print("Meta:", e, getattr(e, "read", lambda: b"")()[:300])

@app.post("/meta")
async def meta(req: Request, tasks: BackgroundTasks):
    for entry in (await req.json()).get("entry", []):
        for change in entry.get("changes", []):
            v = change.get("value", {})
            for m in v.get("messages", []):
                if m.get("type") == "text" and m["id"] not in SEEN:
                    SEEN.add(m["id"])
                    tasks.add_task(meta_answer, v["metadata"]["phone_number_id"], m["from"], m["text"]["body"])
    return {"ok": True}
