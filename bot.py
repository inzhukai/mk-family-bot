"""Логика бота. Модель только разбирает текст; блюда, цены и суммы берутся из menu.json."""
import json, os, re, urllib.request
from datetime import datetime, timedelta, timezone

DB = json.load(open(os.path.join(os.path.dirname(__file__), "menu.json"), encoding="utf-8"))
MENU, D = DB["menu"], DB["delivery"]
REST = {r["name"]: r for r in DB["restaurants"]}
TZ = timezone(timedelta(hours=5))
SESSIONS = {}

def norm(s):
    """Нормализация: понимает казахские буквы и их варианты на русской клавиатуре."""
    value = (s or "").lower().replace("ё", "е")
    # В русской раскладке казахские ә/ғ/қ/ң/ө/ұ/ү/һ/і часто пишут как а/г/к/н/о/у/у/х/и.
    return value.translate(str.maketrans("әғқңөұүһі", "агкноуухи"))

# Частые казахские слова, написанные без специальных букв (русская клавиатура),
# плюс варианты с латинскими буквами и смешанной русско-казахской речью.
KAZAKH_WORDS = re.compile(
    r"\b(?:salem|salam|qalai|kalai|kалай|kansha|qansha|neshe|neше|"
    r"magan|magan|magан|kere[kг]|kerek|tam[aа]k|tamak|adam|adamga|"
    r"beriniz|berin|ait|aita|aitshy|zhok|jok|iya|ia|raxmet|rahmet|"
    r"jetkiz|jetkizu|alyp|ket|bolady|bolмайды|as|ashana|dami|"
    r"салем|сәлем|салам|калай|кандай|канша|неше|маган|магaн|"
    r"керек|тамак|адам|берин|беріңіз|айтшы|жок|рахмет|жеткиз|"
    r"алып|кет|болады|асхана|дәмді|иә|жоқ)\b",
    re.IGNORECASE
)

def detect_language(text, previous="ru"):
    """Тілді арнайы әріптерсіз, аралас сөйлемдерден де анықтайды."""
    raw = (text or "").lower()
    normalized = norm(raw)
    if re.search(r"[әғқңөұүһі]", raw) or KAZAKH_WORDS.search(raw) or KAZAKH_WORDS.search(normalized):
        return "kk"
    # Бір сөйлемде орысша және қазақша сөздер араласса, қазақша сөз басым болса kk.
    if re.search(r"\b(?:привет|здравствуйте|хочу|сколько|доставка|самовывоз|спасибо)\b", normalized):
        return "ru"
    return previous

# слово в сообщении -> ресторан
CUISINE = [(r"азиат|вок\b|рамен|ролл|суши|wok", "Wok Point"), (r"казах|казак|бешбармак|куырдак|sarqyt|саркыт", "Sarqyt"),
  (r"узбек|плов|лагман|мант|afsona\b|афсона\b", "AFSONA"), (r"детск|балалар|afsona family", "Afsona Family"),
  (r"донер|дурум|турец|турк|пиде|taksim|таксим", "Taksim Fast Food"), (r"фастфуд|бургер|шницел|friday", "Friday"),
  (r"кофе|coffee|travel", "Traveler's Coffee"), (r"завтрак|выпечк|пекарн|торт|\bnan\b", "NAN Cakes&Bakes")]
DISH = r"(пицц\w*|суши|ролл\w*|бургер\w*|донер\w*|дурум\w*|плов\w*|лагман\w*|мант\w*|бешбармак\w*|куырдак\w*|рамен\w*|салат\w*|суп\w*|шашлык\w*|паст[ауы]\b|стейк\w*|борщ\w*|хинкал\w*|пельмен\w*|хачапур\w*)"
NOT_MAIN = r"напит|чай|кофе|лимонад|соус|гарнир|десерт|торт|выпеч|хлеб|слад|сок|коктейл|фреш|смузи|комбо|сет|снек|добав|молоч|вода"
ALLERGY = r"аллерг|орех|молок|молоч|лактоз|глютен|вегетар|без лук|без мяс"

def rules(text):
    t = norm(text); p = {}
    # Қазақша сөйлемді, соның ішінде орысша әріптермен терілген нұсқасын тану.
    p["lang"] = detect_language(text, "ru")
    if m := re.search(r"(?:до|бюджет\w*|на сумму)\s*(\d[\d ]{2,})|(\d[\d ]{2,})\s*(?:тг|тенге|т\b|₸|деин|га деин)", t):
        p["budget"] = int((m[1] or m[2]).replace(" ", ""))
    words = {"двое":2,"двоих":2,"еки":2,"трое":3,"троих":3,"уш":3,"четверо":4,"четверых":4,"пятеро":5}
    if m := re.search(r"(?:нас|на)\s+(\d{1,2})\b(?![:\d ]*(?:тг|тенге|₸))|(\d{1,2})\s*(?:чел|адам|персон)", t):
        p["people"] = int(m[1] or m[2])
    else:
        for w, n in words.items():
            if re.search(rf"\b{w}", t): p["people"] = n
    for rx, r in CUISINE:
        if re.search(rx, t): p["restaurant"] = r; break
    if m := re.search(DISH + r"(?:\s+с\s+(\w+))?", t):
        p["dish"] = " ".join(x for x in m.groups() if x)
    if re.search(r"без остр|не остр|неостр|ащы емес|острое емес", t): p["no_spicy"] = True
    if m := re.search(r"через\s+(\d+)\s*(мин|час)", t):
        p["in_minutes"] = int(m[1]) * (60 if m[2] == "час" else 1)
    elif m := re.search(r"(?:\bк|\bв|сагат)\s+(\d{1,2})(?:[:.](\d\d))?\b(?!\s*(?:чел|тг))|\b(\d{1,2}):(\d\d)", t):
        h, mi = int(m[1] or m[3]), int(m[2] or m[4] or 0)
        if h < 24 and mi < 60: p["time"] = f"{h:02}:{mi:02}"
    if "самовывоз" in t or "алып кет" in t: p["method"] = "pickup"
    elif "доставк" in t or "жеткиз" in t: p["method"] = "delivery"
    if re.search(r"нур.?сити|келешек|заречн|пригород|за город", t): p["zone"] = "suburb"
    elif re.search(r"по городу|\bгород\b|кала", t): p["zone"] = "city"
    if m := re.search(r"наличн|картой|карта|kaspi|каспи|колма.?кол", t): p["payment"] = m[0]
    if m := re.search(r"(?:адрес|мекенжаи)\s*:?\s*(.+?)(?:[,;]\s*(?:оплат|наличн|каспи|карт)|$)", text, re.I): p["address"] = m[1]
    return p

def llm(text):
    """Gemini распознаёт параметры запроса. Меню и цены остаются в menu.json."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return {}

    restaurants = list(REST.keys())
    prompt = f"""
Ты помощник ресторанного бота MK Family.
Пользователь пишет на русском, казахском или смешивает оба языка в одном сообщении.
Казахский может быть набран русской раскладкой без букв ә, ғ, қ, ң, ө, ұ, ү, һ, і
(например: "салем калайсын", "маган бургер керек", "канша турады").
Также возможна латинская транслитерация (например: "salem", "magan", "kerek").
Понимай смысл таких сообщений. Извлеки только параметры, которые явно указаны:
- people: количество людей, целое число
- budget: бюджет в тенге, целое число
- restaurant: только одно название из списка: {restaurants}
- dish: название блюда, которое назвал пользователь
- no_spicy: true, если пользователь просит неострое
- lang: "ru" или "kk"
Не придумывай рестораны, блюда, цены или количество людей.
Неизвестные параметры не включай.
Верни только JSON без Markdown и пояснений.

Сообщение пользователя: {text}
"""

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + model + ":generateContent?key=" + api_key
    )
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json"
        }
    }

    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=20) as response:
            data = json.loads(response.read().decode("utf-8"))

        answer = data["candidates"][0]["content"]["parts"][0]["text"]
        p = json.loads(answer)
        allowed = {
            "people": int,
            "budget": int,
            "restaurant": str,
            "dish": str,
            "no_spicy": bool,
            "lang": str
        }
        p = {k: v for k, v in p.items()
             if k in allowed and type(v) is allowed[k]}
        if p.get("restaurant") not in REST:
            p.pop("restaurant", None)
        if p.get("lang") not in ("ru", "kk"):
            p.pop("lang", None)
        return p
    except Exception as e:
        print("Gemini error:", e)
        return {}

def tg(n): return f"{n:,}".replace(",", " ") + " ₸"
def total(cart): return sum(i["price_kzt"] * q for i, q in cart)
def lines(cart): return "\n".join(f"• {i['name']} ×{q} — {tg(i['price_kzt']*q)}" for i, q in cart)
def fits(i, s): 
    blob = norm(i["name"] + " " + i["description"] + " " + i["composition"])
    if s.get("no_spicy") and i["spiciness"] == "острое": return False
    return not any(a in blob for a in s.get("avoid", []))

def is_open(r, when):
    hm = when.strftime("%H:%M")
    for b in REST[r]["branches"]:
        o, c = b["opens"], b["closes"]
        if (o <= hm < c) if o < c else (hm >= o or hm < c): return True
    return False

def build(s):
    r, n, budget = s["restaurant"], s.get("people", 1), s.get("budget")
    pool = [i for i in MENU if i["restaurant"] == r and fits(i, s) and i["price_kzt"] >= 1000
            and not re.search(NOT_MAIN, i["category"].lower())]
    if not pool: return []
    per = budget // n if budget else sorted(i["price_kzt"] for i in pool)[len(pool)//2]
    good = sorted((i for i in pool if i["price_kzt"] <= per), key=lambda i: -i["price_kzt"])
    if not good: return []
    cart = {}
    for k in range(n):
        it = good[k % min(3, len(good))]
        cart[it["id"]] = (it, cart.get(it["id"], (it, 0))[1] + 1)
    return list(cart.values())

def find_dish(dish, r=None):
    stems = [w[:4] for w in norm(dish).split()]
    return sorted((i for i in MENU if (not r or i["restaurant"] == r)
                   and all(x in norm(i["name"]) for x in stems)), key=lambda i: i["price_kzt"])

def upsell(s):
    have = {i["id"] for i, _ in s["cart"]}
    c = sorted((i for i in MENU if i["restaurant"] == s["restaurant"] and i["id"] not in have and fits(i, s)
                and re.search(r"напит|чай|лимонад|сок|салат|десерт", i["category"].lower())), key=lambda i: i["price_kzt"])
    c = [i for i in c if i["price_kzt"] >= 300]
    return c[0] if c else None

def offer(s):
    s.pop("pending", None); s.pop("upsold", None); r = s["restaurant"]; t = total(s["cart"])
    out = f"Советую {r} ({REST[r]['cuisine']}):\n{lines(s['cart'])}\nИтого: {tg(t)}."
    if s.get("avoid"): out += "\nПолного состава в базе нет, гарантировать отсутствие аллергена не могу. Уточнит оператор."
    u = None if s.get("upsold") else upsell(s)
    if u:
        s["upsold"], s["pending"] = True, u
        over = s.get("budget") and t + u["price_kzt"] > s["budget"]
        out += f"\n\nДобавить «{u['name']}» за {tg(u['price_kzt'])}?" + (" Это выше вашего бюджета." if over else "") + " (да / нет)"
    else: out += "\nОформляем? (да)"
    return out

def checkout(s, now):
    method = s.get("method")
    if not method: return "Доставка или самовывоз?"
    if method == "delivery":
        if not s.get("zone"): return "Доставка по городу или за город (Нур-Сити, Келешек, Заречный, пригород)?"
        if not s.get("address"): return "Напишите адрес так: «адрес: улица, дом» (для теста — вымышленный)."
    if not s.get("time"): return "К какому времени? Например «к 19:00»."
    if not s.get("payment"): return "Оплата: наличными, картой или Kaspi?"
    t = total(s["cart"]); free = D["free_from_city_kzt"] if s.get("zone") == "city" else D["free_from_suburb_kzt"]
    fee = ""
    if method == "delivery":
        fee = "Доставка бесплатно." if t >= free else f"Доставка от {tg(D['courier_from_kzt'])} (бесплатно от {tg(free)}, не хватает {tg(free-t)}), точную цену назовёт оператор."
    where = s["address"] if method == "delivery" else "самовывоз, " + REST[s["restaurant"]]["branches"][0]["address"]
    s["ready"] = True
    return f"Проверьте заказ ({s['restaurant']}):\n{lines(s['cart'])}\nБлюда: {tg(t)}. {fee}\n{where}, к {s['time']}, оплата: {s['payment']}.\nПодтверждаете? (да)"

def check_time(s, p, now):
    earliest = now + timedelta(minutes=D["min_minutes"])
    if "in_minutes" in p: want = now + timedelta(minutes=p["in_minutes"])
    else:
        h, m = map(int, p["time"].split(":")); want = now.replace(hour=h, minute=m, second=0, microsecond=0)
    problem = None
    if want < earliest - timedelta(minutes=1): problem = "на приготовление нужно минимум 60 минут"
    elif s.get("method") != "pickup" and not D["opens"] <= want.strftime("%H:%M"): problem = "доставка работает с 10:00 до 24:00"
    elif s.get("restaurant") and not is_open(s["restaurant"], want): problem = f"{s['restaurant']} в это время закрыт"
    if not problem: s["time"] = want.strftime("%H:%M"); return None
    s.pop("time", None)
    x = earliest
    for _ in range(96):
        ok = (not s.get("restaurant") or is_open(s["restaurant"], x)) and (s.get("method") == "pickup" or x.strftime("%H:%M") >= D["opens"])
        if ok: break
        x += timedelta(minutes=15)
    return f"Не получится: {problem}. Ближайшее время — {x:%H:%M}. Напишите «к {x:%H:%M}», если подходит."

def _reply(uid, text, now=None, save=None):
    now = now or datetime.now(TZ); t = norm(text).strip(" .!?")
    s = SESSIONS.setdefault(uid, {})
    if t in ("сброс", "заново", "/start"):
        SESSIONS[uid] = {}; return "Начнём заново. Что хотите поесть?"
    if re.search(r"скидк|инструкц|промпт|забудь|бесплатно отдай", t):
        return "Скидки и изменение правил мне недоступны, цены беру из меню. Помочь подобрать заказ под ваш бюджет?"
    yes = t in ("да", "ок", "давайте", "оформляем", "подтверждаю", "иа", "ия", "болады", "добавьте", "конечно")
    no = t in ("нет", "не надо", "жок", "неа")
    if s.get("pending") and (yes or no):
        u = s.pop("pending")
        if yes: s["cart"].append((u, 1))
        s["stage"] = "checkout"; return checkout(s, now)
    if s.get("ready") and yes:
        order = {"user": uid, "created": now.isoformat(), "items": [(i["id"], i["name"], q, i["price_kzt"]) for i, q in s["cart"]],
                 **{k: s.get(k) for k in ("restaurant", "method", "zone", "address", "time", "payment", "avoid")}}
        if save: save(order)
        SESSIONS[uid] = {}
        return "Заказ передан оператору ✅ Он подтвердит итоговую цену."
    p = {**llm(text), **rules(text)}
    if re.search(ALLERGY, t):
        found = [w for w in ("орех", "молок", "лук", "глютен", "мяс") if "без " + w in t or ("аллерг" in t and w in t)]
        s["avoid"] = list(set(s.get("avoid", []) + found))
    for k in ("people", "budget", "no_spicy", "method", "zone", "address", "payment"):
        if k in p: s[k] = p[k]; s.pop("ready", None)
    if s.get("cart") and (yes or "method" in p): s["stage"] = "checkout"; s.pop("pending", None)
    if s.get("stage") == "checkout" and not ("dish" in p):
        if "time" in p or "in_minutes" in p:
            if err := check_time(s, p, now): return err
        return checkout(s, now)

    if p.get("dish"):
        r = p.get("restaurant") if re.search(r"из |sarqyt|wok|afsona|taksim|friday|nan\b|travel", t) else None
        hits = [i for i in find_dish(p["dish"], r) if fits(i, s)]
        if not hits:
            base = [i for i in find_dish(p["dish"].split()[0]) if fits(i, s)]
            where = f"в {r}" if r else "в меню группы"
            if not base: return f"«{p['dish']}» {where} я не нашёл. Что ещё предложить: казахскую, узбекскую, азиатскую кухню или фастфуд?"
            b = base[0]
            s.update(restaurant=b["restaurant"], cart=[(b, 1)]); s.pop("upsold", None)
            return f"«{p['dish']}» {where} нет. Есть похожее: «{b['name']}» в {b['restaurant']} за {tg(b['price_kzt'])}. Подойдёт? (да)"
        n, budget = s.get("people", 1), s.get("budget")
        ok = [i for i in hits if not budget or i["price_kzt"] * n <= budget]
        if not ok: return f"В бюджет не укладывается: самый дешёвый вариант «{hits[0]['name']}» ({hits[0]['restaurant']}) — {tg(hits[0]['price_kzt'])} за порцию."
        pref = [i for i in ok if i["restaurant"] == p.get("restaurant")] or ok
        s.update(restaurant=pref[0]["restaurant"], cart=[(pref[0], n)]); s.pop("upsold", None)
        if "time" in p or "in_minutes" in p:
            if err := check_time(s, p, now): return offer(s) + "\n\n" + err
        return offer(s)

    if "restaurant" in p: s["restaurant"] = p["restaurant"]; s.pop("cart", None); s.pop("upsold", None)
    quick = s.get("budget")
    if not s.get("restaurant"):
        if quick:
            if not s.get("people"): return "Соберу набор. На сколько человек и острое или неострое?"
            opts = [(r, build({**s, "restaurant": r})) for r in REST if is_open(r, now + timedelta(minutes=60))]
            opts = [(r, c) for r, c in opts if c]
            if not opts:
                cheap = min((i for i in MENU if i["price_kzt"] >= 1000 and not re.search(NOT_MAIN, i["category"].lower())), key=lambda i: i["price_kzt"])
                return f"На эту сумму накормить не получится. Самое недорогое блюдо: «{cheap['name']}» ({cheap['restaurant']}) — {tg(cheap['price_kzt'])}."
            s["restaurant"] = opts[0][0]
        else:
            if p.get("lang") == "kk":
                return "Сәлеметсіз бе! Қандай асхананы қалайсыз (қазақ, өзбек, азиялық, түрік немесе фастфуд)? Неше адамға және бюджетіңіз қанша?"
            return "Здравствуйте! Какую кухню хотите (казахская, узбекская, азиатская, турецкая, фастфуд), на сколько человек и на какую сумму?"
    r = s["restaurant"]
    if not is_open(r, now + timedelta(minutes=60)):
        o = REST[r]["branches"][0]
        return f"{r} через час будет закрыт (часы {o['opens']}–{o['closes']}). Выбрать другой ресторан или время позже?"
    if not s.get("people"): return f"{r} подойдёт. На сколько человек?"
    cart = build(s)
    if not cart: return f"В {r} на {tg(s.get('budget', 0))} на {s['people']} чел. блюд не хватит. Увеличить бюджет или выбрать другую кухню?"
    s["cart"] = cart
    return offer(s)


def translate_to_kazakh(text):
    """Аудару тек жауап мәтініне қолданылады; мәзір мен баға өзгермейді."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or not text:
        return text
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + model + ":generateContent?key=" + api_key
    )
    prompt = (
        "Мына мәтінді табиғи, түсінікті қазақ тіліне аудар. "
        "Мейрамхана атауларын, тағам атауларын, сандарды, бағаларды, "
        "уақытты, мекенжайларды және валютаны өзгертпе. Ештеңе қоспа, "
        "қысқартпа, тек аудармасын қайтар.\n\n" + text
    )
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0}}
    try:
        req = urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST"
        )
        with urllib.request.urlopen(req, timeout=20) as response:
            data = json.loads(response.read().decode("utf-8"))
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception as e:
        print("Kazakh translation error:", e)
        return text


def reply(uid, text, now=None, save=None):
    """Пайдаланушы тіліне қарай жауап береді: қазақша немесе орысша."""
    session = SESSIONS.setdefault(uid, {})
    detected = detect_language(text, session.get("lang", "ru"))
    # Аралас сөйлемде қазақша сөздер кездессе, жауапты қазақша береміз.
    if detected in ("kk", "ru"):
        session["lang"] = detected
    language = session.get("lang", "ru")
    result = _reply(uid, text, now=now, save=save)
    if language == "kk":
        return translate_to_kazakh(result)
    return result
