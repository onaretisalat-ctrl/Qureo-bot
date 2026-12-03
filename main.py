import json, time, threading, requests, urllib.request, sys, os
from flask import Flask

# ⚠️ تأكد إن ده التوكن الجديد بتاعك ⚠️
TOKEN = "9244871992:AAF4G8ptM5lppPT-DE-r9MU7EJ9qC3YvgLQ"
CHANNEL_ID = "@mado_qureo_77"
CHANNEL_LINK = "https://t.me/mado_qureo_77"
API_URL = f"https://api.telegram.org/bot{TOKEN}/"
TIMEOUT = 20
u_data, s_users = {}, set()
MAX_ACCOUNTS = 5

def safe_json(r):
    try: return r.json()
    except: return None

class QureoClient:
    BASE = "https://me-tp.qureo.education/api/study"
    LOGIN = "https://me-portal.qureo.education/oauth2/password-login"
    USERINFO = "https://me-portal.qureo.education/oauth2/userinfo"
    TP_HOME = "https://me-tp.qureo.education/"
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36", "Content-Type": "application/json", "origin": "https://me-portal.qureo.education", "referer": "https://me-portal.qureo.education/login"})
        self.courses = []
    def login(self, student_id, password):
        r = self.session.post(self.LOGIN, data=json.dumps({"student_id": student_id, "password": password}), allow_redirects=False, timeout=TIMEOUT)
        if r.status_code not in (200, 302): raise RuntimeError(f"Login failed (HTTP {r.status_code})")
        u = safe_json(self.session.get(self.USERINFO, timeout=TIMEOUT)) or {}
        if not u.get("id"): raise RuntimeError("بيانات الدخول غير صحيحة")
        raw = u.get("available_courses") or []
        self.courses = [c for c in raw if "trial" not in (c.get("course_code") or "").lower() and "trial" not in (c.get("content_id") or "").lower()]
        return u
    def find_course(self, keyword):
        kw = keyword.lower()
        for c in self.courses:
            text = f"{c.get('course_code', '')} {c.get('content_id', '')}".lower()
            if kw == "javascript" and ("javascript" in text or ("java" in text and "python" not in text)): return c
        return None
    def _select_course(self, content_id):
        self.session.headers.update({"referer": self.TP_HOME})
        self.session.cookies.set("student_selected_content_id", content_id, domain="me-tp.qureo.education")
        self.session.get(f"{self.TP_HOME}?content_id={content_id}", allow_redirects=False, timeout=TIMEOUT)
        self.session.get(f"{self.BASE}/students/me", allow_redirects=True, timeout=TIMEOUT)
    def _get_section_id(self, content_id):
        data = safe_json(self.session.get(f"{self.BASE}/courses/{content_id}", timeout=TIMEOUT)) or {}
        basic = data.get("basic_section")
        if isinstance(basic, dict) and basic.get("id"): return basic["id"]
        sections = data.get("sections")
        if isinstance(sections, list) and sections and isinstance(sections[0], dict) and sections[0].get("id"): return sections[0]["id"]
        return 5 if content_id == "javascript_ar" else None
    def _get_test_result(self, cid, is_review):
        path = "review/result" if is_review else "test/result"
        data = safe_json(self.session.get(f"{self.BASE}/students/chapters/{cid}/{path}", timeout=TIMEOUT))
        if isinstance(data, dict) and "result" in data: return data["result"]
        return data or {}
    def _extract_answers(self, result):
        answers = {}
        for c in result.get("choice_results", []):
            correct = next((ch["choice"]["id"] for ch in c.get("choices", []) if ch.get("correct")), None)
            if correct: answers[c["question_id"]] = ("choice", correct)
        for d in result.get("description_results", []):
            if d.get("model_answer"): answers[d["question_id"]] = ("desc", d["model_answer"])
        return answers
    def _solve_try_talk(self, talk, lang):
        tt, b = talk.get("type", "try"), talk.get("body") or {}
        codes = b.get("codes", [])
        if not codes: return
        code = next((c for c in codes if c.get("editable")), codes[0])
        ed, l = b.get("editor_type", "code"), code.get("lang") or lang
        url = f"{self.BASE}/students/lecture-talks/{talk['id']}"
        if ed == "demo": self.session.put(url, json={"value": {f"{tt}_demo": {"lang": l, "answer": code.get("code") or ""}}}, timeout=TIMEOUT)
        elif ed in ("part", "line"):
            ph = code.get("placeholders") or []
            if ph:
                partial = [{"name": p.get("name", ""), "code": p.get("model_answer", "")} for p in ph]
                r = self.session.put(url, json={"value": {f"{tt}_partial": {"lang": l, "answers": partial}}}, timeout=TIMEOUT)
                if r.status_code != 200:
                    values = [p.get("model_answer", "") for p in ph]
                    self.session.put(url, json={"value": {tt: {"lang": l, "answer": json.dumps({"parts": values})}}}, timeout=TIMEOUT)
        else:
            ans = code.get("model_answer") or ""
            if ans: self.session.put(url, json={"value": {tt: {"lang": l, "answer": ans}}}, timeout=TIMEOUT)
    def _solve_talk(self, talk, lang):
        tt, b = talk.get("type"), talk.get("body") or {}
        url = f"{self.BASE}/students/lecture-talks/{talk['id']}"
        if tt in ("choice_question", "choice_survey"):
            ch = b.get("choices", [])
            if ch: self.session.put(url, json={"value": {tt: {"value": ch[0]["value"]}}}, timeout=TIMEOUT)
        elif tt == "puzzle":
            m = b.get("model_answer") or [c.get("id", "") for c in (b.get("cards") or []) if c.get("id")]
            if m: self.session.put(url, json={"value": {"puzzle": {"answer": m}}}, timeout=TIMEOUT)
        elif tt in ("try", "try_large"): self._solve_try_talk(talk, lang)
    def _solve_lectures(self, lecs, lang):
        for lec in lecs:
            lid = lec["id"]
            self.session.put(f"{self.BASE}/students/lectures/{lid}", timeout=TIMEOUT)
            d = safe_json(self.session.get(f"{self.BASE}/lectures/{lid}", timeout=TIMEOUT)) or {}
            for t in d.get("talks", []): self._solve_talk(t, lang)
            self.session.put(f"{self.BASE}/students/lectures/{lid}/complete", timeout=TIMEOUT)
            time.sleep(0.05)
    def _answer_question(self, qid, typ, val, rev):
        path = "review-questions" if rev else "test-questions"
        if typ == "choice": self.session.put(f"{self.BASE}/students/{path}/{qid}/answer/choice", json={"choice_id": val}, timeout=TIMEOUT)
        else: self.session.put(f"{self.BASE}/students/{path}/{qid}/answer/description", json={"answer_code": val}, timeout=TIMEOUT)
    def _fill_dummy(self, qs, rev, lang):
        for q in qs:
            if not isinstance(q, dict) or "question" not in q: continue
            qid = q["question"]["id"]
            if q.get("choices"): self._answer_question(qid, "choice", q["choices"][0]["id"], rev)
            elif q.get("descriptions") is not None:
                descs = q.get("descriptions") or []
                ed = next((d for d in descs if isinstance(d, dict) and d.get("editable")), descs[0] if descs else {})
                l = (ed.get("lang") if isinstance(ed, dict) else None) or lang
                self._answer_question(qid, "desc", "print()" if "python" in l.lower() else "console.log();", rev)
    def _submit_answers(self, qs, ans, rev):
        for q in qs:
            if not isinstance(q, dict) or "question" not in q: continue
            qid = q["question"]["id"]
            if qid in ans: self._answer_question(qid, ans[qid][0], ans[qid][1], rev)
    def _solve_chapter(self, cid, rev, lang):
        ch = safe_json(self.session.get(f"{self.BASE}/chapters/{cid}", timeout=TIMEOUT)) or {}
        if not ch: return
        lecs = sorted(ch.get("lectures", []), key=lambda x: x["seq"])
        total = (ch.get("chapter") or {}).get("question_count", 0)
        st = safe_json(self.session.get(f"{self.BASE}/students/chapters/{cid}/test", timeout=TIMEOUT)) or {}
        res = self._get_test_result(cid, rev)
        cor = res.get("correct_count", 0) or 0
        if not st.get("work_in_process") and st.get("visible_result") and cor >= total: return
        self._solve_lectures(lecs, lang)
        if total == 0 or cor >= total: return
        self.session.put(f"{self.BASE}/students/chapters/{cid}/test", timeout=TIMEOUT)
        time.sleep(0.3)
        qs = safe_json(self.session.get(f"{self.BASE}/chapters/{cid}/test", timeout=TIMEOUT))
        if not isinstance(qs, list) or not qs: return
        ans = self._extract_answers(res)
        if len(ans) < len(qs):
            self._fill_dummy(qs, rev, lang)
            time.sleep(1.2)
            res = self._get_test_result(cid, rev)
            cor = res.get("correct_count", 0) or 0
            ans = self._extract_answers(res)
            if cor >= total: return
            self.session.put(f"{self.BASE}/students/chapters/{cid}/test", timeout=TIMEOUT)
            time.sleep(0.5)
            qs = safe_json(self.session.get(f"{self.BASE}/chapters/{cid}/test", timeout=TIMEOUT))
            if not isinstance(qs, list) or not qs: return
        self._submit_answers(qs, ans, rev)
        time.sleep(1.2)
        res = self._get_test_result(cid, rev)
        cor = res.get("correct_count", 0) or 0
        if 0 < cor < total:
            ans = self._extract_answers(res)
            if len(ans) >= total:
                self.session.put(f"{self.BASE}/students/chapters/{cid}/test", timeout=TIMEOUT)
                time.sleep(0.5)
                qs = safe_json(self.session.get(f"{self.BASE}/chapters/{cid}/test", timeout=TIMEOUT))
                if isinstance(qs, list) and qs:
                    self._submit_answers(qs, ans, rev)
                    time.sleep(1.2)
    def run_course(self, course, acc_key, mx, upd):
        self._select_course(course["content_id"])
        sid = self._get_section_id(course["content_id"])
        if not sid: return upd(0, 0, "❌ لم يتم العثور على القسم.", False)
        chs = (safe_json(self.session.get(f"{self.BASE}/sections/{sid}", timeout=TIMEOUT)) or {}).get("chapters", [])
        if not chs: return upd(0, 0, "❌ لا توجد فصول.", False)
        chs.sort(key=lambda c: c.get("seq", 0))
        chapters = chs[:mx]
        tot = len(chapters)
        upd(1, tot, "بدء الحل...", True)
        for i, ch in enumerate(chapters):
            if acc_key in s_users:
                upd(i, tot, "🛑 تم الإيقاف بناءً على طلبك.", False)
                s_users.discard(acc_key)
                return
            try:
                upd(i + 1, tot, f"جاري حل الفصل {i+1}...", True)
                self._solve_chapter(ch["id"], ch.get("test_type", "review") == "review", "javascript")
                nxt = i + 2
                if nxt > tot: upd(tot + 1, tot, "✅ تم إنهاء جميع الفصول!", False)
                else: upd(nxt, tot, f"جاري الانتقال للفصل {nxt}...", True)
            except Exception as e:
                upd(i + 1, tot, f"⚠️ خطأ: {str(e)[:30]}", True)
            time.sleep(0.1)

def api_call(m, d=None):
    try:
        req = urllib.request.Request(API_URL+m, data=json.dumps(d).encode() if d else None, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r: return json.loads(r.read().decode())
    except: return {}

def is_sub(uid): return api_call("getChatMember", {"chat_id": CHANNEL_ID, "user_id": uid}).get("result", {}).get("status", "") in ["member", "administrator", "creator"]

def gen_ui(cur, tot, txt):
    ui = ""
    for i in range(1, tot+1): ui += f"{i}. ✅\n" if i < cur else (f"{i}. ⏳\n" if i == cur else f"{i}. 🔒\n")
    return ui + f"\n📌 **الحالة:** {txt}"

def reply_start_kb(): return {"keyboard": [[{"text": "🚀 بدء البوت"}]], "resize_keyboard": True, "is_persistent": True}
def kb_join(): return {"inline_keyboard": [[{"text": "📢 اشترك", "url": CHANNEL_LINK}], [{"text": "✅ تحقق", "callback_data": "check"}]]}
def kb_grade(): return {"inline_keyboard": [[{"text": "أولى ثانوي", "callback_data": "g1"}]]}
def kb_track(): return {"inline_keyboard": [[{"text": "عام", "callback_data": "t1"}], [{"text": "أزهر", "callback_data": "t2"}], [{"text": "فني", "callback_data": "t3"}]]}
def kb_sub(): return {"inline_keyboard": [[{"text": "JavaScript", "callback_data": "s1"}]]}
def kb_ch(): return {"inline_keyboard": [[{"text": "17 فصل", "callback_data": "c17"}], [{"text": "42 فصل", "callback_data": "c42"}]]}

def parse_accounts(text):
    accs = []
    for line in text.strip().split("\n"):
        parts = line.strip().split()
        if len(parts) >= 2:
            accs.append({"sid": parts[0], "pw": parts[1]})
    return accs

def solve_one_account(uid, cid, sid, pw, mx, acc_num, total_accs):
    cl = QureoClient()
    acc_key = f"{uid}_{sid}"
    mid = None
    try:
        r = api_call("sendMessage", {"chat_id": cid, "text": f"⚙️ **حساب {acc_num}/{total_accs}: {sid}**\n\n⏳ جاري الاتصال بالمنصة...", "parse_mode": "Markdown"})
        mid = r.get("result", {}).get("message_id")
        cl.login(sid, pw)
        c = cl.find_course("javascript")
        if not c:
            if mid: api_call("editMessageText", {"chat_id": cid, "message_id": mid, "text": f"❌ **حساب {acc_num} ({sid})**\n\nلا يوجد كورس جافاسكريبت في هذا الحساب."})
            return
        def upd(cur, tot, txt, st):
            k = {"inline_keyboard": [[{"text": "🛑 إيقاف هذا الحساب", "callback_data": f"stop_{uid}_{sid}"}]]} if st else {"inline_keyboard": []}
            header = f"⚙️ **حساب {acc_num}/{total_accs}: {sid}**\n\n"
            if mid: api_call("editMessageText", {"chat_id": cid, "message_id": mid, "text": header + gen_ui(cur, tot, txt), "parse_mode": "Markdown", "reply_markup": k})
            time.sleep(1.2)
        cl.run_course(c, acc_key, mx, upd)
    except Exception as e:
        if mid: api_call("editMessageText", {"chat_id": cid, "message_id": mid, "text": f"❌ **حساب {acc_num} ({sid})**\n\nخطأ: {e}"})
    finally:
        s_users.discard(acc_key)

def bot_loop():
    off = 0
    print("🚀 يعمل...")
    while True:
        try:
            for u in api_call("getUpdates", {"offset": off, "timeout": 10}).get("result", []):
                off = u["update_id"] + 1
                if "callback_query" in u:
                    cq, cid, mid, d = u["callback_query"], u["callback_query"]["message"]["chat"]["id"], u["callback_query"]["message"]["message_id"], u["callback_query"].get("data", "")
                    uid = cq["from"]["id"]
                    if d == "check":
                        if is_sub(uid):
                            api_call("answerCallbackQuery", {"callback_query_id": cq["id"], "text": "✅"})
                            api_call("editMessageText", {"chat_id": cid, "message_id": mid, "text": "اختر الصف:", "reply_markup": kb_grade()})
                        else: api_call("answerCallbackQuery", {"callback_query_id": cq["id"], "text": "❌ اشترك!", "show_alert": True})
                    elif d == "g1": api_call("editMessageText", {"chat_id": cid, "message_id": mid, "text": "اختر النوع:", "reply_markup": kb_track()})
                    elif d in ["t1", "t2", "t3"]: api_call("editMessageText", {"chat_id": cid, "message_id": mid, "text": "اختر المادة:", "reply_markup": kb_sub()})
                    elif d == "s1":
                        u_data[uid] = {"step": "ASK_CH"}
                        api_call("editMessageText", {"chat_id": cid, "message_id": mid, "text": "📊 اختر عدد الفصول:", "reply_markup": kb_ch()})
                    elif d in ["c17", "c42"]:
                        if uid in u_data:
                            u_data[uid]["mx"] = 17 if d == "c17" else 42
                            u_data[uid]["step"] = "ASK_ACCOUNTS"
                            api_call("answerCallbackQuery", {"callback_query_id": cq["id"], "text": "✅"})
                            api_call("editMessageText", {
                                "chat_id": cid, "message_id": mid,
                                "text": f"📝 **ابعت بيانات الحسابات (بحد أقصى {MAX_ACCOUNTS}):**\n\nكل حساب في سطر منفصل بالشكل:\n`ID PASSWORD`\n\nمثال:\n`474560536 pass1`\n`123456789 pass2`",
                                "parse_mode": "Markdown"
                            })
                    elif d.startswith("stop_"):
                        parts = d.split("_", 2)
                        if len(parts) == 3:
                            s_users.add(f"{parts[1]}_{parts[2]}")
                            api_call("answerCallbackQuery", {"callback_query_id": cq["id"], "text": "⏳ جاري إيقاف هذا الحساب..."})
                elif "message" in u:
                    m = u["message"]
                    if "text" not in m: continue
                    uid, cid, txt = m["from"]["id"], m["chat"]["id"], m["text"].strip()
                    if txt in ["/start", "🚀 بدء البوت"]:
                        u_data.pop(uid, None)
                        wel = "أهلا بك في بوت حل منصه كوريو كامله اولي ثانوي 🚀\n\nاضغط للبدء:"
                        if is_sub(uid): api_call("sendMessage", {"chat_id": cid, "text": wel, "reply_markup": kb_grade()})
                        else: api_call("sendMessage", {"chat_id": cid, "text": "⚠️ اشترك أولاً:", "reply_markup": kb_join()})
                        api_call("sendMessage", {"chat_id": cid, "text": "يمكنك دائماً استخدام الزر بالأسفل 👇", "reply_markup": reply_start_kb()})
                    elif u_data.get(uid, {}).get("step") == "ASK_ACCOUNTS":
                        accounts = parse_accounts(txt)
                        if len(accounts) == 0:
                            api_call("sendMessage", {"chat_id": cid, "text": "❌ الصيغة غلط. ابعت كل حساب في سطر:\n`ID PASSWORD`", "parse_mode": "Markdown"})
                        elif len(accounts) > MAX_ACCOUNTS:
                            api_call("sendMessage", {"chat_id": cid, "text": f"❌ الحد الأقصى {MAX_ACCOUNTS} حسابات. إنت بعت {len(accounts)}. قسمهم على دفعات."})
                        else:
                            mx = u_data[uid].get("mx", 42)
                            u_data.pop(uid, None)
                            api_call("sendMessage", {"chat_id": cid, "text": f"🚀 جاري حل **{len(accounts)}** حساب في نفس الوقت...\n\nكل حساب له رسالة تقدم خاصة به.", "parse_mode": "Markdown"})
                            for i, acc in enumerate(accounts, 1):
                                threading.Thread(target=solve_one_account, args=(uid, cid, acc["sid"], acc["pw"], mx, i, len(accounts)), daemon=True).start()
        except Exception as e:
            print("خطأ:", e)
        time.sleep(1)

# ================= إعدادات السيرفر لـ Render =================
app = Flask(__name__)

@app.route('/')
def health_check():
    return "Bot is running!", 200

if __name__ == "__main__":
    threading.Thread(target=bot_loop, daemon=True).start()
    port = int(os.environ.get("PORT", 10000))
    app.run(host='0.0.0.0', port=port)
